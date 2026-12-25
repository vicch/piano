from __future__ import annotations

import hashlib
import io
import json
import ssl
import subprocess
import urllib.error
from pathlib import Path

import mido
import music21
import pytest

from audio2ly import beat_checkpoint as beat_cache
from audio2ly.clean import clean_midi
from audio2ly.cli import build_parser, main
from audio2ly.midi import analyze_midi, collect_meta
from audio2ly.models import AudioPaths, youtube_video_id
from audio2ly.pipeline import run_pipeline
from audio2ly.transcribe import (
    MuscriptorAuthError,
    MuscriptorError,
    build_transcribe_command,
    run_transcribe,
)
from midi2ly.structure import StructureResult
from music2ly.config import Config, _default_muscriptor_torch_backend


TPB = 480
TEMPO_120 = 500000


def _write_midi(
    path: Path,
    tracks: list[dict],
    *,
    ticks_per_beat: int = TPB,
    tempo_events: list[tuple[int, int]] | None = None,
    time_signature: tuple[int, int] | None = (4, 4),
    key_signature: str | None = None,
) -> Path:
    midi = mido.MidiFile(type=1, ticks_per_beat=ticks_per_beat)
    meta = mido.MidiTrack()
    meta_events: list[tuple[int, int, mido.MetaMessage]] = []
    for tick, tempo in tempo_events if tempo_events is not None else [(0, TEMPO_120)]:
        meta_events.append((tick, 0, mido.MetaMessage("set_tempo", tempo=tempo)))
    if time_signature is not None:
        meta_events.append(
            (
                0,
                1,
                mido.MetaMessage(
                    "time_signature",
                    numerator=time_signature[0],
                    denominator=time_signature[1],
                ),
            )
        )
    if key_signature is not None:
        meta_events.append((0, 2, mido.MetaMessage("key_signature", key=key_signature)))
    last_tick = 0
    for tick, _order, msg in sorted(meta_events, key=lambda item: (item[0], item[1])):
        meta.append(msg.copy(time=tick - last_tick))
        last_tick = tick
    midi.tracks.append(meta)

    for spec in tracks:
        track = mido.MidiTrack()
        if spec.get("name"):
            track.append(mido.MetaMessage("track_name", name=spec["name"], time=0))
        program = spec.get("program")
        if program is not None:
            track.append(mido.Message("program_change", program=program, channel=0, time=0))
        events: list[tuple[int, int, mido.Message]] = []
        for start, duration, pitch, velocity in spec.get("notes", []):
            events.append(
                (
                    start,
                    2,
                    mido.Message("note_on", note=pitch, velocity=velocity, channel=0),
                )
            )
            events.append(
                (
                    start + duration,
                    1,
                    mido.Message("note_off", note=pitch, velocity=0, channel=0),
                )
            )
        last_tick = 0
        for tick, _order, msg in sorted(events, key=lambda item: (item[0], item[1])):
            track.append(msg.copy(time=tick - last_tick))
            last_tick = tick
        midi.tracks.append(track)
    path.parent.mkdir(parents=True, exist_ok=True)
    midi.save(str(path))
    return path


def _read_notes(path: Path) -> list[tuple[int, int, int]]:
    midi = mido.MidiFile(str(path))
    notes: list[tuple[int, int, int]] = []
    for track in midi.tracks:
        tick = 0
        open_notes: dict[tuple[int, int], list[int]] = {}
        for msg in track:
            tick += msg.time
            if msg.is_meta:
                continue
            if msg.type == "note_on" and msg.velocity > 0:
                open_notes.setdefault((msg.channel, msg.note), []).append(tick)
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                stack = open_notes.get((msg.channel, msg.note))
                if stack:
                    start = stack.pop(0)
                    notes.append((msg.note, start, tick))
    return sorted(notes)


# ---------------------------------------------------------------------------
# CLI parsing
# ---------------------------------------------------------------------------


def test_cli_parser_defaults():
    parser = build_parser()
    args = parser.parse_args(["Foo Bar"])
    assert args.target == "Foo Bar"
    assert args.title is None
    assert args.select is None
    assert args.model is None
    assert args.chunk_seconds == 20.0
    assert args.steps == {"all"}
    assert args.resume is False
    assert args.bpm is None
    assert args.beats_per_bar is None
    assert args.first_downbeat is None
    assert args.quantize is None
    assert args.grid is None
    assert args.merge_gap_ms == 30.0
    assert args.min_note_ms == 30.0


def test_cli_parser_custom_options():
    parser = build_parser()
    args = parser.parse_args([
        "https://www.youtube.com/watch?v=abc",
        "--title", "Custom Title",
        "--model", "medium",
        "--chunk-seconds", "15",
        "--bpm", "86.5",
        "--beats-per-bar", "3",
        "--first-downbeat", "0.25",
        "--no-quantize",
        "--grid", "4",
        "--merge-gap-ms", "40",
        "--min-note-ms", "20",
        "--steps", "transcribe,structure",
        "--resume",
    ])
    assert args.title == "Custom Title"
    assert args.model == "medium"
    assert args.chunk_seconds == 15.0
    assert args.bpm == 86.5
    assert args.beats_per_bar == 3
    assert args.first_downbeat == 0.25
    assert args.quantize is False
    assert args.grid == 4
    assert args.merge_gap_ms == 40.0
    assert args.min_note_ms == 20.0
    assert args.steps == {"transcribe", "structure"}
    assert args.resume is True


def test_cli_parser_quantize_true_and_rejects_unknown_steps():
    parser = build_parser()
    args = parser.parse_args(["Foo", "--quantize"])
    assert args.quantize is True
    with pytest.raises(SystemExit):
        parser.parse_args(["Foo", "--steps", "transcribe,musicxml"])


# ---------------------------------------------------------------------------
# Config and MuScriptor command construction
# ---------------------------------------------------------------------------


def test_muscriptor_torch_backend_platform_defaults(monkeypatch):
    monkeypatch.setattr("music2ly.config.sys.platform", "win32")
    assert _default_muscriptor_torch_backend() == "cu128"
    monkeypatch.setattr("music2ly.config.sys.platform", "linux")
    assert _default_muscriptor_torch_backend() is None
    monkeypatch.setattr("music2ly.config.sys.platform", "darwin")
    assert _default_muscriptor_torch_backend() is None


def test_config_load_muscriptor_env_overrides(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in (
        "MUSCRIPTOR_MODEL",
        "MUSCRIPTOR_TORCH_BACKEND",
        "MUSCRIPTOR_BIN",
        "MUSCRIPTOR_INSTRUMENTS",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("music2ly.config.sys.platform", "win32")

    defaults = Config.load()
    assert defaults.muscriptor_model == "large"
    assert defaults.muscriptor_torch_backend == "cu128"
    assert defaults.muscriptor_bin is None
    assert defaults.muscriptor_instruments == "acoustic_piano"

    monkeypatch.setenv("MUSCRIPTOR_MODEL", "medium")
    monkeypatch.setenv("MUSCRIPTOR_TORCH_BACKEND", "cu126")
    monkeypatch.setenv("MUSCRIPTOR_BIN", "C:/tools/muscriptor.exe")
    monkeypatch.setenv("MUSCRIPTOR_INSTRUMENTS", "acoustic_piano,electric_piano")
    overridden = Config.load()
    assert overridden.muscriptor_model == "medium"
    assert overridden.muscriptor_torch_backend == "cu126"
    assert overridden.muscriptor_bin == "C:/tools/muscriptor.exe"
    assert overridden.muscriptor_instruments == "acoustic_piano,electric_piano"

    # Explicit argument wins over env for model; empty env disables torch backend.
    monkeypatch.setenv("MUSCRIPTOR_TORCH_BACKEND", "")
    explicit = Config.load(muscriptor_model="small")
    assert explicit.muscriptor_model == "small"
    assert explicit.muscriptor_torch_backend is None


def test_build_transcribe_command_windows_defaults(tmp_path):
    config = Config(muscriptor_torch_backend="cu128")
    audio = tmp_path / "input.mp3"
    out = tmp_path / "transcribed.mid"
    command = build_transcribe_command(audio, out, config)
    assert command == [
        "uvx",
        "--torch-backend=cu128",
        "muscriptor",
        "transcribe",
        str(audio),
        "--model",
        "large",
        "-o",
        str(out),
        "--instruments",
        "acoustic_piano",
    ]


def test_build_transcribe_command_non_windows_and_no_instruments(tmp_path):
    config = Config(
        muscriptor_torch_backend=None,
        muscriptor_instruments=None,
        muscriptor_model="medium",
    )
    audio = tmp_path / "input.wav"
    out = tmp_path / "out.mid"
    command = build_transcribe_command(audio, out, config)
    assert command == [
        "uvx",
        "muscriptor",
        "transcribe",
        str(audio),
        "--model",
        "medium",
        "-o",
        str(out),
    ]
    assert "--torch-backend" not in " ".join(command)


def test_build_transcribe_command_local_bin_override_and_passthrough_flags(tmp_path):
    config = Config(
        muscriptor_bin="C:/local/muscriptor.exe",
        muscriptor_torch_backend="cu128",
        muscriptor_model="large",
        muscriptor_instruments="acoustic_piano",
    )
    audio = tmp_path / "input.flac"
    out = tmp_path / "out.mid"

    default_command = build_transcribe_command(audio, out, config)
    assert default_command[:2] == ["C:/local/muscriptor.exe", "muscriptor"]
    assert "--bpm" not in default_command
    assert "--beats-per-bar" not in default_command
    assert "--first-downbeat" not in default_command
    assert "--quantize" not in default_command
    assert "--no-quantize" not in default_command
    assert "--grid" not in default_command

    flagged = build_transcribe_command(
        audio,
        out,
        config,
        bpm=86.5,
        beats_per_bar=3,
        first_downbeat=0.25,
        quantize=True,
        grid=4,
    )
    assert flagged[flagged.index("--bpm") + 1] == "86.5"
    assert flagged[flagged.index("--beats-per-bar") + 1] == "3"
    assert flagged[flagged.index("--first-downbeat") + 1] == "0.25"
    assert "--quantize" in flagged
    assert "--no-quantize" not in flagged
    assert flagged[flagged.index("--grid") + 1] == "4"

    no_quant = build_transcribe_command(audio, out, config, quantize=False)
    assert "--no-quantize" in no_quant
    assert "--quantize" not in no_quant


# ---------------------------------------------------------------------------
# MuScriptor subprocess handling
# ---------------------------------------------------------------------------


class _FakeProcess:
    def __init__(self, output: str, returncode: int):
        self.stdout = io.StringIO(output)
        self.returncode = returncode
        self.killed = False

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.killed = True


def test_run_transcribe_success_streams_output(tmp_path, monkeypatch, capsys):
    out = tmp_path / "transcribed.mid"
    captured: dict = {}

    def fake_popen(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        out.write_bytes(b"MIDI-DATA")
        return _FakeProcess("Loading model…\nSaved MIDI to out.mid\n", 0)

    monkeypatch.setattr("audio2ly.transcribe.subprocess.Popen", fake_popen)
    command = ["uvx", "muscriptor", "transcribe", "a.mp3", "-o", str(out)]
    run_transcribe(command, out, model="large")

    assert captured["command"] == command
    assert captured["kwargs"]["stderr"] == subprocess.STDOUT
    assert captured["kwargs"]["env"]["PYTHONIOENCODING"] == "utf-8"
    err = capsys.readouterr().err
    assert "Loading model" in err
    assert "Saved MIDI" in err


def test_run_transcribe_failure_surfaces_command_and_output(tmp_path, monkeypatch):
    out = tmp_path / "transcribed.mid"
    monkeypatch.setattr(
        "audio2ly.transcribe.subprocess.Popen",
        lambda command, **kwargs: _FakeProcess(
            "Loading model…\nRuntimeError: CUDA out of memory\n", 1
        ),
    )
    command = ["uvx", "muscriptor", "transcribe", "a.mp3", "-o", str(out)]
    with pytest.raises(MuscriptorError) as excinfo:
        run_transcribe(command, out, model="large")
    assert not isinstance(excinfo.value, MuscriptorAuthError)
    message = str(excinfo.value)
    assert "exit 1" in message
    assert "a.mp3" in message
    assert "CUDA out of memory" in message
    assert "uvx hf auth login" not in message


def test_run_transcribe_auth_failure_includes_remedy(tmp_path, monkeypatch):
    out = tmp_path / "transcribed.mid"
    output = (
        "Error: cannot download 'MuScriptor/muscriptor-large' from HuggingFace: "
        "the MuScriptor model weights are gated and require a (free) HuggingFace "
        "account.\n  1. Accept the model license at "
        "https://huggingface.co/MuScriptor/muscriptor-large\n"
        "  2. Authenticate on this machine, either: run: uvx hf auth login\n"
    )
    monkeypatch.setattr(
        "audio2ly.transcribe.subprocess.Popen",
        lambda command, **kwargs: _FakeProcess(output, 1),
    )
    command = ["uvx", "muscriptor", "transcribe", "a.mp3", "-o", str(out)]
    with pytest.raises(MuscriptorAuthError) as excinfo:
        run_transcribe(command, out, model="large")
    message = str(excinfo.value)
    assert "https://huggingface.co/MuScriptor/muscriptor-large" in message
    assert "uvx hf auth login" in message
    assert "a.mp3" in message
    assert not out.exists()


def test_run_transcribe_success_without_output_raises(tmp_path, monkeypatch):
    out = tmp_path / "transcribed.mid"
    monkeypatch.setattr(
        "audio2ly.transcribe.subprocess.Popen",
        lambda command, **kwargs: _FakeProcess("Saved MIDI\n", 0),
    )
    with pytest.raises(MuscriptorError, match="wrote no MIDI"):
        run_transcribe(["uvx", "muscriptor"], out, model="large")


# ---------------------------------------------------------------------------
# MIDI analysis and cleaning
# ---------------------------------------------------------------------------


def test_analyze_midi_reads_tempo_meter_tracks_and_duration(tmp_path):
    midi_path = _write_midi(
        tmp_path / "raw.mid",
        [
            {"name": "acoustic piano", "program": 0, "notes": [(0, 480, 60, 100), (480, 480, 64, 100)]},
            {"name": "acoustic guitar", "program": 24, "notes": [(240, 240, 43, 100)]},
        ],
        tempo_events=[(0, TEMPO_120), (480, 1_000_000)],
        time_signature=(3, 4),
        key_signature="G",
    )
    info = analyze_midi(midi_path)
    assert info["detected_tempo_bpm"] == 120.0
    assert info["detected_time_signature"] == "3/4"
    assert [e["bpm"] for e in info["tempo_events"]] == [120.0, 60.0]
    assert info["key_signatures"] == [{"tick": 0, "key": "G"}]
    assert info["tracks"][1] == {
        "index": 1,
        "name": "acoustic piano",
        "program": 0,
        "note_count": 2,
    }
    assert info["tracks"][2]["name"] == "acoustic guitar"
    assert info["tracks"][2]["note_count"] == 1
    assert info["total_notes"] == 3
    # 480 ticks at 120 bpm = 0.5 s, then 480 ticks at 60 bpm = 1.0 s.
    assert info["duration_seconds"] == 1.5


def test_clean_selects_piano_and_drops_other_tracks(tmp_path):
    raw = _write_midi(
        tmp_path / "raw.mid",
        [
            {"name": "acoustic piano", "program": 0, "notes": [(0, 240, 60, 100), (240, 240, 64, 100)]},
            {"name": "acoustic guitar", "program": 24, "notes": [(0, 240, 43, 100), (120, 240, 47, 100)]},
        ],
    )
    cleaned = tmp_path / "cleaned.mid"
    stats = clean_midi(raw, cleaned)

    assert stats["raw_notes"] == 4
    assert stats["selected_notes"] == 2
    assert stats["clean_notes"] == 2
    assert [t["name"] for t in stats["selected_tracks"]] == ["acoustic piano"]
    assert stats["dropped_tracks"] == [
        {"index": 2, "name": "acoustic guitar", "program": 24, "note_count": 2}
    ]
    assert stats["piano_track_fallback"] is False
    assert [n[0] for n in _read_notes(cleaned)] == [60, 64]
    midi = mido.MidiFile(str(cleaned))
    piano_track = midi.tracks[1]
    assert piano_track[0].type == "track_name" and piano_track[0].name == "Piano"
    assert any(m.type == "program_change" and m.program == 0 for m in piano_track)


def test_clean_merges_shredded_overlapping_and_close_notes(tmp_path):
    raw = _write_midi(
        tmp_path / "raw.mid",
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [
                    # pitch 60: 10-tick gap (~10.4 ms at 120 bpm) -> merge
                    (0, 480, 60, 100),
                    (490, 480, 60, 100),
                    # pitch 64: 200 ms gap -> legitimate repeat, must NOT merge
                    (0, 480, 64, 100),
                    (672, 480, 64, 100),
                    # pitch 67: overlapping same pitch -> merge
                    (0, 400, 67, 100),
                    (200, 400, 67, 100),
                ],
            }
        ],
    )
    cleaned = tmp_path / "cleaned.mid"
    stats = clean_midi(raw, cleaned, merge_gap_ms=30.0, min_note_ms=30.0)

    assert stats["merges"] == 2
    assert stats["clean_notes"] == 4
    notes = _read_notes(cleaned)
    by_pitch: dict[int, list[tuple[int, int]]] = {}
    for pitch, start, end in notes:
        by_pitch.setdefault(pitch, []).append((start, end))
    assert by_pitch[60] == [(0, 970)]
    assert by_pitch[64] == [(0, 480), (672, 1152)]
    assert by_pitch[67] == [(0, 600)]

    # A larger threshold merges the repeated pitch 64 too.
    cleaned_wide = tmp_path / "cleaned_wide.mid"
    wide = clean_midi(raw, cleaned_wide, merge_gap_ms=300.0, min_note_ms=30.0)
    assert wide["merges"] == 3
    assert wide["clean_notes"] == 3


def test_clean_drops_short_notes_without_velocity_filtering(tmp_path):
    raw = _write_midi(
        tmp_path / "raw.mid",
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [
                    # 10 ticks ~= 10.4 ms -> dropped
                    (0, 10, 60, 100),
                    # 50 ms -> kept even though velocity is minimal
                    (0, 48, 64, 1),
                ],
            }
        ],
    )
    cleaned = tmp_path / "cleaned.mid"
    stats = clean_midi(raw, cleaned, min_note_ms=30.0)
    assert stats["dropped_short_notes"] == 1
    assert stats["clean_notes"] == 1
    assert _read_notes(cleaned) == [(64, 0, 48)]


def test_clean_falls_back_to_all_tracks_when_no_piano_identifiable(tmp_path):
    raw = _write_midi(
        tmp_path / "raw.mid",
        [
            {"name": "string ensemble", "program": 48, "notes": [(0, 240, 60, 100)]},
            {"name": "flute", "program": 73, "notes": [(0, 240, 67, 100)]},
        ],
    )
    cleaned = tmp_path / "cleaned.mid"
    stats = clean_midi(raw, cleaned)
    assert stats["piano_track_fallback"] is True
    assert "No track identifiable as piano" in stats["piano_track_fallback_reason"]
    assert stats["dropped_tracks"] == []
    assert stats["selected_notes"] == 2
    assert stats["clean_notes"] == 2
    assert sorted(n[0] for n in _read_notes(cleaned)) == [60, 67]


def test_clean_preserves_tempo_map_time_and_key_signature(tmp_path):
    raw = _write_midi(
        tmp_path / "raw.mid",
        [
            {"name": "acoustic piano", "program": 0, "notes": [(0, 240, 60, 100)]},
        ],
        tempo_events=[(0, TEMPO_120), (480, 750000)],
        time_signature=(6, 8),
        key_signature="D",
    )
    cleaned = tmp_path / "cleaned.mid"
    clean_midi(raw, cleaned)

    meta = collect_meta(mido.MidiFile(str(cleaned)))
    assert meta["tempo_events"] == [(0, TEMPO_120), (480, 750000)]
    assert meta["time_signature_events"] == [
        {"tick": 0, "numerator": 6, "denominator": 8}
    ]
    assert meta["key_signature_events"] == [{"tick": 0, "key": "D"}]
    info = analyze_midi(cleaned)
    assert info["detected_tempo_bpm"] == 120.0
    assert info["detected_time_signature"] == "6/8"


def test_clean_reports_pedal_absence(tmp_path):
    raw = _write_midi(
        tmp_path / "raw.mid",
        [{"name": "acoustic piano", "program": 0, "notes": [(0, 240, 60, 100)]}],
    )
    stats = clean_midi(raw, tmp_path / "cleaned.mid")
    assert stats["pedal"]["present_in_raw"] is False
    assert stats["pedal"]["added"] is False
    assert "no pedal" in stats["pedal"]["note"].lower()


# ---------------------------------------------------------------------------
# Pipeline: audio end-to-end with mocked externals
# ---------------------------------------------------------------------------


def _mock_structure_factory(calls: list[str] | None = None):
    def mock_midi_to_musicxml(
        midi_path, musicxml_path, *, mscore_bin=None, timeout=120.0, midi_ops_file=None
    ):
        if calls is not None:
            calls.append(Path(midi_path).name)
        p1 = music21.stream.Part(id="P1")
        p2 = music21.stream.Part(id="P2")
        for i in range(1, 3):
            m1 = music21.stream.Measure(number=i)
            m2 = music21.stream.Measure(number=i)
            if i == 1:
                m1.append(music21.meter.TimeSignature("4/4"))
                m2.append(music21.meter.TimeSignature("4/4"))
            m1.append(music21.note.Note("C5", type="whole"))
            m2.append(music21.note.Note("C3", type="whole"))
            p1.append(m1)
            p2.append(m2)
        score = music21.stream.Score()
        score.append(p1)
        score.append(p2)
        musicxml_path.parent.mkdir(parents=True, exist_ok=True)
        score.write("musicxml", fp=str(musicxml_path))
        return StructureResult(
            musicxml_path=musicxml_path,
            measure_count=2,
            treble=p1,
            bass=p2,
        )

    return mock_midi_to_musicxml


def _mock_translate(chunks, config, lilypond_chunks_dir, output_path, **kwargs):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        f"% Title: {kwargs.get('title')}\n\\score {{ }}\n", encoding="utf-8"
    )
    return output_path


def _write_fake_raw(path: Path) -> None:
    _write_midi(
        path,
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [
                    # 10-tick gap -> one merge
                    (0, 480, 60, 100),
                    (490, 480, 60, 100),
                    (960, 480, 64, 100),
                ],
            },
            {
                "name": "acoustic guitar",
                "program": 24,
                "notes": [(0, 480, 43, 100)],
            },
        ],
        time_signature=(3, 4),
    )


def test_pipeline_audio_end_to_end_mocked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "My Song"
    piece_dir.mkdir(parents=True)
    audio = piece_dir / "My Song.mp3"
    audio.write_bytes(b"fake-mp3-bytes")

    transcribe_calls: list[dict] = []
    events: list[str] = []

    def fake_run_transcribe(command, output_path, *, model, timeout=3600.0):
        events.append("transcribe")
        transcribe_calls.append({"command": command, "model": model})
        _write_fake_raw(output_path)

    structure_calls: list[str] = []
    monkeypatch.setattr(
        "audio2ly.pipeline.ensure_beat_this_checkpoint",
        lambda: events.append("beat_checkpoint"),
    )
    monkeypatch.setattr("audio2ly.pipeline.run_transcribe", fake_run_transcribe)
    monkeypatch.setattr("audio2ly.pipeline._probe_audio_duration", lambda path: 12.5)
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory(structure_calls)
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate)

    paths, title = AudioPaths.from_target("My Song")
    config = Config.load()
    run_pipeline(paths, config, title=title)

    work_dir = piece_dir / "My Song"
    assert transcribe_calls and transcribe_calls[0]["model"] == "large"
    assert events == ["beat_checkpoint", "transcribe"]
    assert "transcribe" in transcribe_calls[0]["command"]
    assert "--instruments" in transcribe_calls[0]["command"]
    assert audio.exists() and audio.read_bytes() == b"fake-mp3-bytes"
    assert sorted(p.name for p in piece_dir.iterdir()) == ["My Song", "My Song.mp3"]
    for name in (
        "transcribed.mid",
        "cleaned.mid",
        "transcription.json",
        "structured.musicxml",
        "chunks/chunk_001.musicxml",
        "My Song.ly",
    ):
        assert (work_dir / name).exists(), name
    assert structure_calls == ["cleaned.mid"]
    assert "% Title: My Song" in (work_dir / "My Song.ly").read_text(encoding="utf-8")

    report = json.loads((work_dir / "transcription.json").read_text(encoding="utf-8"))
    assert report["model"] == "large"
    assert report["command"] == transcribe_calls[0]["command"]
    assert report["audio"]["path"] == str(audio.resolve())
    assert report["audio"]["duration_seconds"] == 12.5
    assert report["audio"]["duration_source"] == "ffprobe"
    assert report["midi"]["detected_time_signature"] == "3/4"
    assert report["midi"]["detected_tempo_bpm"] == 120.0
    raw_tracks = {t["name"]: t["note_count"] for t in report["midi"]["tracks"]}
    assert raw_tracks["acoustic piano"] == 3
    assert raw_tracks["acoustic guitar"] == 1
    cleaning = report["cleaning"]
    assert cleaning["raw_notes"] == 4
    assert cleaning["selected_notes"] == 3
    assert cleaning["merges"] == 1
    assert cleaning["dropped_short_notes"] == 0
    assert cleaning["clean_notes"] == 2
    assert cleaning["dropped_tracks"][0]["name"] == "acoustic guitar"


def test_pipeline_midi_passthrough_skips_transcription(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Piece"
    piece_dir.mkdir(parents=True)
    midi_file = piece_dir / "Piece.mid"
    midi_file.write_bytes(b"fake-midi")

    def fail_transcribe(*args, **kwargs):
        raise AssertionError("transcription must not run for MIDI passthrough")

    monkeypatch.setattr(
        "audio2ly.pipeline.ensure_beat_this_checkpoint",
        lambda: (_ for _ in ()).throw(
            AssertionError("beat checkpoint must not be prepared for MIDI passthrough")
        ),
    )
    monkeypatch.setattr("audio2ly.pipeline.run_transcribe", fail_transcribe)
    structure_calls: list[str] = []
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory(structure_calls)
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate)

    paths, title = AudioPaths.from_target(midi_file)
    assert paths.is_passthrough is True
    config = Config.load()
    run_pipeline(paths, config, title=title)

    work_dir = piece_dir / "Piece"
    assert structure_calls == ["Piece.mid"]
    assert (work_dir / "Piece.ly").exists()
    assert not (work_dir / "transcribed.mid").exists()
    assert not (work_dir / "cleaned.mid").exists()
    assert not (work_dir / "transcription.json").exists()


def test_pipeline_steps_and_resume(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Steps"
    piece_dir.mkdir(parents=True)
    (piece_dir / "Steps.mp3").write_bytes(b"fake-audio")

    transcribe_calls = 0
    beat_calls = 0

    def fake_run_transcribe(command, output_path, *, model, timeout=3600.0):
        nonlocal transcribe_calls
        transcribe_calls += 1
        _write_fake_raw(output_path)

    def fake_ensure_beat():
        nonlocal beat_calls
        beat_calls += 1

    structure_calls: list[str] = []
    translate_calls: list[str] = []

    def tracking_translate(chunks, config, lilypond_chunks_dir, output_path, **kwargs):
        translate_calls.append(output_path.name)
        return _mock_translate(chunks, config, lilypond_chunks_dir, output_path, **kwargs)

    monkeypatch.setattr("audio2ly.pipeline.ensure_beat_this_checkpoint", fake_ensure_beat)
    monkeypatch.setattr("audio2ly.pipeline.run_transcribe", fake_run_transcribe)
    monkeypatch.setattr("audio2ly.pipeline._probe_audio_duration", lambda path: 1.0)
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory(structure_calls)
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", tracking_translate)

    config = Config.load()
    work_dir = piece_dir / "Steps"

    # Only the transcribe step (includes cleaning) runs.
    paths, title = AudioPaths.from_target("Steps")
    run_pipeline(paths, config, title=title, steps={"transcribe"})
    assert transcribe_calls == 1
    assert (work_dir / "transcribed.mid").exists()
    assert (work_dir / "cleaned.mid").exists()
    assert (work_dir / "transcription.json").exists()
    assert structure_calls == [] and translate_calls == []
    assert not (work_dir / "structured.musicxml").exists()

    # Structure without cleaned.mid fails cleanly before touching MuseScore.
    (work_dir / "cleaned.mid").unlink()
    paths, title = AudioPaths.from_target("Steps")
    with pytest.raises(FileNotFoundError, match="Cleaned MIDI not found"):
        run_pipeline(paths, config, title=title, steps={"structure"})
    assert transcribe_calls == 1

    # Run the remaining steps from the existing transcribed MIDI (resume).
    paths, title = AudioPaths.from_target("Steps")
    run_pipeline(
        paths, config, title=title, steps={"transcribe", "structure"}, resume=True
    )
    assert transcribe_calls == 1
    assert structure_calls == ["cleaned.mid"]
    assert translate_calls == []
    assert not (work_dir / "Steps.ly").exists()

    paths, title = AudioPaths.from_target("Steps")
    run_pipeline(paths, config, title=title, steps={"lilypond"})
    assert translate_calls == ["Steps.ly"]
    assert (work_dir / "Steps.ly").exists()

    # Full resume skips every step whose artifacts already exist.
    paths, title = AudioPaths.from_target("Steps")
    run_pipeline(paths, config, title=title, resume=True)
    assert transcribe_calls == 1
    assert beat_calls == 1
    assert structure_calls == ["cleaned.mid"]
    assert translate_calls == ["Steps.ly"]

    # Resume with a missing cleaned.mid re-cleans without re-transcribing.
    (work_dir / "cleaned.mid").unlink()
    # Remove downstream artifacts so structure can rebuild them.
    (work_dir / "structured.musicxml").unlink()
    paths, title = AudioPaths.from_target("Steps")
    run_pipeline(paths, config, title=title, resume=True)
    assert transcribe_calls == 1
    assert beat_calls == 1
    assert (work_dir / "cleaned.mid").exists()


def test_cli_main_passes_through_options_and_reports_auth_error(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Cli"
    piece_dir.mkdir(parents=True)
    (piece_dir / "Cli.mp3").write_bytes(b"fake-audio")

    commands: list[list[str]] = []

    def fake_run_transcribe(command, output_path, *, model, timeout=3600.0):
        commands.append(command)
        _write_fake_raw(output_path)

    monkeypatch.setattr("audio2ly.pipeline.ensure_beat_this_checkpoint", lambda: None)
    monkeypatch.setattr("audio2ly.pipeline.run_transcribe", fake_run_transcribe)
    monkeypatch.setattr("audio2ly.pipeline._probe_audio_duration", lambda path: None)
    monkeypatch.setattr("midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory())
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate)

    exit_code = main([
        "Cli",
        "--steps",
        "transcribe",
        "--model",
        "medium",
        "--bpm",
        "86.5",
        "--beats-per-bar",
        "3",
        "--first-downbeat",
        "0.25",
        "--quantize",
        "--grid",
        "4",
        "--merge-gap-ms",
        "40",
        "--min-note-ms",
        "20",
    ])
    assert exit_code == 0
    command = commands[0]
    assert command[command.index("--model") + 1] == "medium"
    assert command[command.index("--bpm") + 1] == "86.5"
    assert command[command.index("--beats-per-bar") + 1] == "3"
    assert command[command.index("--first-downbeat") + 1] == "0.25"
    assert "--quantize" in command
    assert command[command.index("--grid") + 1] == "4"
    assert "--instruments" in command
    report = json.loads(
        (piece_dir / "Cli" / "transcription.json").read_text(encoding="utf-8")
    )
    assert report["model"] == "medium"
    assert report["cleaning"]["merge_gap_ms"] == 40.0
    assert report["cleaning"]["min_note_ms"] == 20.0
    assert report["audio"]["duration_source"] == "midi_note_span"

    capsys.readouterr()
    monkeypatch.setattr(
        "audio2ly.pipeline.run_transcribe",
        lambda command, output_path, *, model, timeout=3600.0: (_ for _ in ()).throw(
            MuscriptorAuthError(
                "muscriptor failed (exit 1).\n\n"
                "This looks like Hugging Face gating or missing authentication.\n"
                "  1. Accept the model license on the model page: "
                "https://huggingface.co/MuScriptor/muscriptor-medium\n"
                "  2. Authenticate once on this machine: uvx hf auth login"
            )
        ),
    )
    out_dir = tmp_path / "sheet" / "Cli2"
    out_dir.mkdir()
    (out_dir / "Cli2.mp3").write_bytes(b"fake-audio")
    exit_code = main(["Cli2", "--steps", "transcribe"])
    err = capsys.readouterr().err
    assert exit_code == 1
    assert "Error:" in err
    assert "uvx hf auth login" in err
    assert not (out_dir / "Cli2" / "transcribed.mid").exists()


# ---------------------------------------------------------------------------
# URL input handling
# ---------------------------------------------------------------------------


def test_youtube_video_id_parsing():
    assert youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://youtu.be/abc123XYZ_-") == "abc123XYZ_-"
    assert youtube_video_id("https://www.youtube.com/shorts/xyz987") == "xyz987"
    assert youtube_video_id("https://www.youtube.com/embed/emb456") == "emb456"
    assert youtube_video_id("https://example.com/audio") == ""


def test_audio_paths_url_target_uses_title_or_video_id(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sheet").mkdir()

    paths, title = AudioPaths.from_target(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )
    assert title == "dQw4w9WgXcQ"
    assert paths.piece_dir == (tmp_path / "sheet" / "dQw4w9WgXcQ").resolve()
    assert paths.work_dir == paths.piece_dir / "dQw4w9WgXcQ"
    assert paths.source_url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert paths.source_audio is None and paths.source_midi is None

    paths, title = AudioPaths.from_target(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ", title="白桦林"
    )
    assert title == "白桦林"
    assert paths.piece_dir == (tmp_path / "sheet" / "白桦林").resolve()
    assert paths.work_dir == paths.piece_dir / "白桦林"


def test_download_command_and_missing_ytdlp(monkeypatch, tmp_path):
    from audio2ly import download

    monkeypatch.setattr(download.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(download.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match=r"uv sync --extra audio"):
        download.resolve_ytdlp_command()

    monkeypatch.setattr(download.importlib.util, "find_spec", lambda name: object())
    command = download.build_download_command(
        "https://youtu.be/abc123", tmp_path / "work", "My Song"
    )
    assert command[0] == download.sys.executable
    assert command[1:3] == ["-m", "yt_dlp"]
    assert "-f" in command and "bestaudio/best" in command
    assert "-x" in command and "--audio-format" in command and "mp3" in command
    out = command[command.index("-o") + 1]
    assert out == str(tmp_path / "work" / "My Song.%(ext)s")
    assert command[-1] == "https://youtu.be/abc123"


def test_pipeline_url_download_goes_to_work_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sheet").mkdir()

    downloaded_calls: list[tuple[str, Path, str]] = []

    def fake_download(url, work_dir, basename, *, timeout=600.0):
        downloaded_calls.append((url, work_dir, basename))
        work_dir.mkdir(parents=True, exist_ok=True)
        audio = work_dir / f"{basename}.mp3"
        audio.write_bytes(b"downloaded-audio")
        return audio

    def fake_run_transcribe(command, output_path, *, model, timeout=3600.0):
        _write_fake_raw(output_path)

    monkeypatch.setattr("audio2ly.pipeline.ensure_beat_this_checkpoint", lambda: None)
    monkeypatch.setattr("audio2ly.pipeline.download_audio", fake_download)
    monkeypatch.setattr("audio2ly.pipeline.run_transcribe", fake_run_transcribe)
    monkeypatch.setattr("audio2ly.pipeline._probe_audio_duration", lambda path: 3.0)

    url = "https://www.youtube.com/watch?v=vid123"
    paths, title = AudioPaths.from_target(url, title="URL Song")
    config = Config.load()
    run_pipeline(paths, config, title=title, steps={"transcribe"})

    piece_dir = tmp_path / "sheet" / "URL Song"
    work_dir = piece_dir / "URL Song"
    assert downloaded_calls == [(url, work_dir, "URL Song")]
    assert sorted(p.name for p in piece_dir.iterdir()) == ["URL Song"]
    assert (work_dir / "URL Song.mp3").exists()
    assert (work_dir / "transcribed.mid").exists()
    assert (work_dir / "cleaned.mid").exists()
    report = json.loads((work_dir / "transcription.json").read_text(encoding="utf-8"))
    assert report["audio"]["path"] == str((work_dir / "URL Song.mp3").resolve())


# ---------------------------------------------------------------------------
# beat_this checkpoint prefetch (MuScriptor tempo detection workaround)
# ---------------------------------------------------------------------------


class _FakeHttpResponse:
    def __init__(self, data: bytes):
        self._buffer = io.BytesIO(data)

    def read(self, size: int = -1) -> bytes:
        return self._buffer.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture
def beat_cache_env(tmp_path, monkeypatch):
    data = b"tiny-beat-this-checkpoint"
    monkeypatch.setattr(beat_cache, "BEAT_THIS_CHECKPOINT_SIZE", len(data))
    monkeypatch.setattr(
        beat_cache,
        "BEAT_THIS_CHECKPOINT_SHA256",
        hashlib.sha256(data).hexdigest(),
    )
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch-home"))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    return data


def test_beat_checkpoint_path_resolution(tmp_path, monkeypatch):
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert beat_cache.torch_hub_checkpoints_dir() == (
        tmp_path / "torch" / "hub" / "checkpoints"
    )
    monkeypatch.delenv("TORCH_HOME")
    assert beat_cache.torch_hub_checkpoints_dir() == (
        tmp_path / "xdg" / "torch" / "hub" / "checkpoints"
    )
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert beat_cache.torch_hub_checkpoints_dir() == (
        Path.home() / ".cache" / "torch" / "hub" / "checkpoints"
    )


def test_beat_checkpoint_uses_valid_cache_without_network(
    beat_cache_env, monkeypatch, capsys
):
    destination = beat_cache.beat_this_checkpoint_path()
    destination.parent.mkdir(parents=True)
    destination.write_bytes(beat_cache_env)

    def fail_urlopen(*args, **kwargs):
        raise AssertionError("network must not be used when cache is valid")

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fail_urlopen)
    assert beat_cache.ensure_beat_this_checkpoint() == destination
    assert capsys.readouterr().err == ""


def test_beat_checkpoint_downloads_and_verifies(beat_cache_env, monkeypatch):
    calls: list[dict] = []

    def fake_urlopen(url, *, timeout=None, context=None):
        calls.append({"url": url, "timeout": timeout, "context": context})
        return _FakeHttpResponse(beat_cache_env)

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fake_urlopen)
    destination = beat_cache.ensure_beat_this_checkpoint()
    assert destination == beat_cache.beat_this_checkpoint_path()
    assert destination.read_bytes() == beat_cache_env
    assert calls == [
        {
            "url": beat_cache.BEAT_THIS_CHECKPOINT_URL,
            "timeout": beat_cache.DEFAULT_TIMEOUT_SECONDS,
            "context": None,
        }
    ]
    assert list(destination.parent.glob("*.part")) == []


def test_beat_checkpoint_retries_without_verification_on_expired_cert(
    beat_cache_env, monkeypatch, capsys
):
    calls: list[dict] = []

    def fake_urlopen(url, *, timeout=None, context=None):
        calls.append({"url": url, "timeout": timeout, "context": context})
        if context is None:
            raise urllib.error.URLError(
                ssl.SSLCertVerificationError(
                    1, "certificate verify failed: certificate has expired"
                )
            )
        return _FakeHttpResponse(beat_cache_env)

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fake_urlopen)
    destination = beat_cache.ensure_beat_this_checkpoint()
    assert destination.read_bytes() == beat_cache_env
    assert len(calls) == 2
    assert calls[0]["context"] is None
    context = calls[1]["context"]
    assert context is not None
    assert context.verify_mode == ssl.CERT_NONE
    assert context.check_hostname is False
    err = capsys.readouterr().err
    assert "expired certificate" in err
    assert "SHA-256" in err


def test_beat_checkpoint_does_not_retry_on_other_network_errors(
    beat_cache_env, monkeypatch
):
    calls: list[dict] = []

    def fake_urlopen(url, *, timeout=None, context=None):
        calls.append({"url": url, "timeout": timeout, "context": context})
        raise urllib.error.URLError("Name or service not known")

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(beat_cache.BeatCheckpointError) as excinfo:
        beat_cache.ensure_beat_this_checkpoint()
    assert len(calls) == 1
    assert "Name or service not known" in str(excinfo.value)
    assert beat_cache.BEAT_THIS_CHECKPOINT_URL in str(excinfo.value)
    assert not beat_cache.beat_this_checkpoint_path().exists()


def test_beat_checkpoint_rejects_hash_mismatch_and_cleans_temp(
    beat_cache_env, monkeypatch
):
    monkeypatch.setattr(
        beat_cache.urllib.request,
        "urlopen",
        lambda url, *, timeout=None, context=None: _FakeHttpResponse(b"wrong-bytes"),
    )
    destination = beat_cache.beat_this_checkpoint_path()
    with pytest.raises(beat_cache.BeatCheckpointError, match="failed verification"):
        beat_cache.ensure_beat_this_checkpoint()
    assert not destination.exists()
    if destination.parent.exists():
        assert list(destination.parent.glob("*.part")) == []


def test_beat_checkpoint_redownloads_corrupt_cache(beat_cache_env, monkeypatch):
    destination = beat_cache.beat_this_checkpoint_path()
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"X" * len(beat_cache_env))  # same size, wrong hash
    monkeypatch.setattr(
        beat_cache.urllib.request,
        "urlopen",
        lambda url, *, timeout=None, context=None: _FakeHttpResponse(beat_cache_env),
    )
    assert beat_cache.ensure_beat_this_checkpoint() == destination
    assert destination.read_bytes() == beat_cache_env

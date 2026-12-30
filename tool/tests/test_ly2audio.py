from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path

import mido
import numpy as np
import pytest

from ly2audio.cli import build_parser, main
from ly2audio.lilypond import read_lilypond, tokenize, unfold_repeats
from ly2audio.models import find_files
from ly2audio.paths import PiecePaths, resolve_target
from ly2audio.performance import Profile, perform
from ly2audio.pipeline import run_pipeline
from ly2audio.score import build_score
from pianocore.config import Config

MINUET = r'''
\version "2.24.3"
#(define title      "Minuet in G")
#(define source     "A First Book of Classical Music")

\score {
  \new PianoStaff <<
    \chords { s4 | a2.:m | }
    \new Staff {
      \language "english" \clef treble \key g \major \time 3/4
      \tempo "Andantino"
      \partial 4 b'8.[ c''16] |
      \repeat volta 2 {
        d''8.[ cs''16] d''2 | b'4 a'!8[ g'8] r4 |
      } \alternative {
        { d'4 r4 b'8.[ c''16] | }
        { \partial 2 g'4 r4 | \bar "|." }
      }
    }
    \new Dynamics { s4\mp }
    \new Staff {
      \clef bass \key g \major \time 3/4
      r4 |
      \repeat volta 2 { g,4 b,4 d4 | g4 f!4 e4~ | }
      \alternative { { d4 d'4 r4 | } { g,4( g8) r8 | } }
    }
  >>
  \layout {}
  \midi {}
}
'''


def _write(tmp_path, text, name="song.ly"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_tokenizer_skips_comments_strings_and_scheme():
    tokens = tokenize('%{ a %} c4-"x" % c')
    assert tokens == [("word", "c4"), ("punct", "-"), ("str", '"x"')]


def test_scanner_reads_structure(tmp_path):
    ly = read_lilypond(_write(tmp_path, MINUET))
    assert ly.title == "Minuet in G"
    assert ly.staves == 2
    bars = ly.bars
    assert [float(b.length) for b in bars] == [1, 3, 3, 3, 2]
    assert [b.tag for b in bars] == [
        ("plain", 0, 0),
        ("body", 1, 0),
        ("body", 1, 0),
        ("alt", 1, 1),
        ("alt", 1, 2),
    ]
    assert float(ly.total_beats) == 12
    assert unfold_repeats(bars) == [
        (0, 0),
        (1, 0),
        (2, 0),
        (3, 0),
        (1, 1),
        (2, 1),
        (4, 1),
    ]
    treble = [e for e in ly.events if e.staff == 0]
    assert [(float(e.onset), e.pitches, float(e.dur)) for e in treble[:3]] == [
        (0, (71,), 0.75),
        (0.75, (72,), 0.25),
        (1, (74,), 0.75),
    ]
    assert any(e.tie for e in ly.events if e.staff == 1)
    slur = [e for e in ly.events if e.staff == 1 and e.slur]
    assert {e.pitches for e in slur} == {(43,), (55,)}
    assert ly.dynamics == [(Fraction(0), "mark", 62)]
    assert ly.tempo_marks == [(Fraction(0), None, '"Andantino"')]


def test_scanner_handles_variables_tuplets_grace_and_hairpins(tmp_path):
    text = r'''
Riff = { c8 g'8 c'8 }
\score { \new PianoStaff <<
  \new Dynamics { s1\p s2\< s2\! }
  \new Staff { \time 4/4 Riff \times 2/3 { c8 d e } \grace d16 e4 r2 | }
>> }
'''
    ly = read_lilypond(_write(tmp_path, text))
    assert [float(b.length) for b in ly.bars] == [4]
    onsets = sorted(float(e.onset) for e in ly.events if e.staff == 0)
    assert onsets[:3] == [0, 0.5, 1]
    assert float(ly.events[-1].onset) == 3.5


def _minuet_midi(tmp_path):
    """MIDI export of the MINUET fixture: pickup, body, first and second ending."""
    ly_path = _write(tmp_path, MINUET)
    mid = mido.MidiFile(ticks_per_beat=384)
    for notes in (
        [
            (0, 71, 288),
            (288, 72, 96),
            (384, 74, 288),
            (672, 73, 96),
            (768, 74, 1152),
            (2688, 62, 1152),
            (3840, 67, 768),
        ],
        [(384, 43, 1152), (1536, 55, 768), (2304, 52, 1152), (3840, 43, 768)],
    ):
        track = mido.MidiTrack()
        pending = []
        for start, pitch, length in notes:
            pending.append(
                (start, 0, mido.Message("note_on", note=pitch, velocity=90))
            )
            pending.append(
                (start + length, 1, mido.Message("note_off", note=pitch, velocity=0))
            )
        previous = 0
        for tick, _, msg in sorted(pending, key=lambda item: (item[0], item[1])):
            track.append(msg.copy(time=tick - previous))
            previous = tick
        mid.tracks.append(track)
    midi_path = tmp_path / "song.mid"
    mid.save(str(midi_path))
    return ly_path, midi_path


def test_build_score_aligns_midi_with_lilypond(tmp_path):
    from ly2audio.midi import read_midi

    ly_path, midi_path = _minuet_midi(tmp_path)
    score = build_score(read_midi(midi_path), read_lilypond(ly_path))
    assert score.warnings == []
    assert len(score.sequence) == 7
    assert score.base_bpm == 92
    assert [n.hand for n in score.notes if n.pitch == 71] == [0]
    assert {n.hand for n in score.notes if n.pitch == 43} == {1}
    events, duration = perform(score, Profile())
    assert duration > 5
    assert perform(score, Profile())[0] == events
    assert perform(score, Profile(seed=7))[0] != events


def test_perform_unfolds_repeats(tmp_path):
    from ly2audio.midi import read_midi

    ly_path, midi_path = _minuet_midi(tmp_path)
    score = build_score(read_midi(midi_path), read_lilypond(ly_path))
    events, _ = perform(score, Profile())
    assert sorted(e.midi for e in events).count(74) == 4
    assert sorted(e.midi for e in events).count(62) == 1
    assert sorted(e.midi for e in events).count(67) == 1
    velocities = [e.velocity for e in events if e.midi == 74]
    assert velocities[1] < velocities[0]


def test_resolve_target_directory_and_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Minuet in G"
    piece.mkdir(parents=True)
    (piece / "Minuet in G (Book).mid").write_text("")
    (piece / "Minuet in G (Book).ly").write_text("")
    (piece / "notes.txt").write_text("")

    assert [p.name for p in find_files(piece, {".mid", ".midi"})] == [
        "Minuet in G (Book).mid"
    ]
    paths = resolve_target("sheet/Minuet in G")
    assert isinstance(paths, PiecePaths)
    assert paths.piece_dir == piece.resolve()
    assert paths.title == "Minuet in G (Book)"
    assert paths.ly_path.name == "Minuet in G (Book).ly"
    assert paths.work_dir == (piece / "Minuet in G (Book)").resolve()
    assert paths.mp3_path == paths.work_dir / "Minuet in G (Book).mp3"
    assert paths.report_path == paths.work_dir / "ly2audio.report.json"
    assert paths.artifacts.keys() == {"perform", "render", "encode"}
    assert resolve_target("Minuet in G").ly_path == paths.ly_path
    assert resolve_target("Minuet in G", title="Dance").mp3_path.name == "Dance.mp3"
    assert resolve_target(piece / "Minuet in G (Book).mid").title == "Minuet in G (Book)"
    assert (
        resolve_target(piece / "Minuet in G (Book).ly").midi_path.name
        == "Minuet in G (Book).mid"
    )


def test_resolve_target_selects_multiple_inputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "sample"
    piece.mkdir(parents=True)
    (piece / "v1.mid").write_text("")
    (piece / "v1.ly").write_text("")
    (piece / "v2.mid").write_text("")
    (piece / "v2.ly").write_text("")

    with pytest.raises(ValueError, match="Multiple targets found"):
        resolve_target("sample")
    chosen = resolve_target("sample", select="v2")
    assert chosen.midi_path.name == "v2.mid"
    assert chosen.ly_path.name == "v2.ly"
    assert chosen.work_dir.name == "v2"
    assert not (piece / "v2").exists()


def test_resolve_target_errors(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        resolve_target("Nowhere")
    empty = tmp_path / "sheet" / "Empty"
    empty.mkdir(parents=True)
    with pytest.raises(ValueError, match="No MIDI file"):
        resolve_target("Empty")
    (empty / "a.mid").write_text("")
    (empty / "b.mid").write_text("")
    with pytest.raises(ValueError, match="Multiple targets found"):
        resolve_target("Empty")


def test_cli_parser_defaults_and_removed_options(capsys):
    parser = build_parser()
    args = parser.parse_args(["Foo Bar"])
    assert args.target == "Foo Bar"
    assert args.title is None
    assert args.select is None
    assert args.seed is None
    assert args.tempo is None
    assert args.env_file is None
    assert not hasattr(args, "steps")
    assert not hasattr(args, "resume")
    for removed in (["--steps", "render"], ["--resume"]):
        with pytest.raises(SystemExit):
            parser.parse_args(["Foo", *removed])


def test_pipeline_writes_outputs_report_and_ascii_logs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Minuet in G"
    piece.mkdir(parents=True)
    ly_path, midi_path = _minuet_midi(piece)

    class FakeSampler:
        sr = 8000
        notes_prepared = []

        def __init__(self, samples_dir, ffmpeg_bin):
            self.samples_dir = samples_dir
            self.ffmpeg_bin = ffmpeg_bin

        def prepare(self, pitches):
            FakeSampler.notes_prepared = sorted(pitches)

    def fake_render(events, sampler, *, duration, seed=1847, **kwargs):
        return np.zeros((100, 2), dtype=np.float32)

    def fake_encode(wav_path, mp3_path, ffmpeg_bin="ffmpeg", **kwargs):
        mp3_path.write_bytes(b"mp3-bytes")

    monkeypatch.setattr("ly2audio.pipeline.PianoSampler", FakeSampler)
    monkeypatch.setattr("ly2audio.pipeline.render", fake_render)
    monkeypatch.setattr("ly2audio.pipeline.encode_mp3", fake_encode)
    monkeypatch.setattr(
        "ly2audio.pipeline.command_version", lambda *a, **k: "ffmpeg version test"
    )

    paths = resolve_target(piece / "song.mid", title="Minuet")
    logs: list[str] = []
    run_pipeline(paths, Config.load(seed=99), tempo=100.0, log=logs.append)

    assert paths.mp3_path.exists() and paths.mp3_path.read_bytes() == b"mp3-bytes"
    assert paths.wav_path.exists()
    assert paths.expressive_midi.exists()
    assert all(ord(ch) < 128 for message in logs for ch in message)
    report = json.loads(paths.report_path.read_text(encoding="utf-8"))
    assert report["stage"] == "ly2audio"
    assert report["status"] == "ok"
    assert report["parameters"]["seed"] == 99
    assert report["parameters"]["tempo"] == 100.0
    assert report["parameters"]["title"] == "Minuet"
    assert report["parameters"]["title_source"] == "derived"
    assert report["parameters"]["select"] is None
    names = {item["name"] for item in report["available_parameters"]}
    assert {"--seed", "--tempo"} <= names
    assert all("default" in item and "description" in item for item in report["available_parameters"])
    input_roles = {item["role"]: item for item in report["inputs"]}
    assert input_roles["midi"]["path"] == str(midi_path.resolve())
    assert input_roles["lilypond"]["path"] == str(ly_path.resolve())
    assert input_roles["midi"]["sha256"] == hashlib.sha256(
        midi_path.read_bytes()
    ).hexdigest()
    output_paths = {item["path"] for item in report["outputs"]}
    assert str(paths.mp3_path.resolve()) in output_paths
    assert str(paths.wav_path.resolve()) in output_paths
    assert str(paths.expressive_midi.resolve()) in output_paths
    assert report["statistics"]["note_events"] > 0
    assert report["statistics"]["duration_seconds"] > 5
    assert report["external_tools"]["ffmpeg"]["version"] == "ffmpeg version test"
    assert report["timestamp"].endswith("Z")


def test_pipeline_failed_rerun_preserves_previous_outputs_and_report(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "FailSong"
    piece.mkdir(parents=True)
    _ly_path, midi_path = _minuet_midi(piece)
    paths = resolve_target(midi_path, title="FailSong")
    paths.work_dir.mkdir(parents=True)
    paths.expressive_midi.write_bytes(b"previous-expressive")
    paths.wav_path.write_bytes(b"previous-wav")
    paths.mp3_path.write_bytes(b"previous-mp3")
    paths.report_path.write_bytes(b"previous-report")

    class FakeSampler:
        sr = 8000

        def __init__(self, samples_dir, ffmpeg_bin):
            pass

        def prepare(self, pitches):
            pass

    def boom(*args, **kwargs):
        raise RuntimeError("render failed")

    monkeypatch.setattr("ly2audio.pipeline.PianoSampler", FakeSampler)
    monkeypatch.setattr("ly2audio.pipeline.render", boom)

    with pytest.raises(RuntimeError, match="render failed"):
        run_pipeline(paths, Config.load(), log=lambda message: None)
    assert paths.expressive_midi.read_bytes() == b"previous-expressive"
    assert paths.wav_path.read_bytes() == b"previous-wav"
    assert paths.mp3_path.read_bytes() == b"previous-mp3"
    assert paths.report_path.read_bytes() == b"previous-report"
    assert list(paths.work_dir.glob("*.tmp*")) == []
    failed = json.loads(paths.failed_report_path.read_text(encoding="utf-8"))
    assert failed["status"] == "failed"
    assert "render failed" in failed["error"]
    assert failed["parameters"]["seed"] == 1847
    failed_outputs = {Path(item["path"]): item for item in failed["outputs"]}
    assert failed_outputs[paths.mp3_path]["sha256"] == hashlib.sha256(b"previous-mp3").hexdigest()
    assert failed_outputs[paths.wav_path]["sha256"] == hashlib.sha256(b"previous-wav").hexdigest()

    # A successful rerun replaces all artifacts and removes the stale failed report.
    def fake_render(events, sampler, *, duration, seed=1847, **kwargs):
        return np.zeros((100, 2), dtype=np.float32)

    def fake_encode(wav_path, mp3_path, ffmpeg_bin="ffmpeg", **kwargs):
        mp3_path.write_bytes(b"new-mp3")

    monkeypatch.setattr("ly2audio.pipeline.render", fake_render)
    monkeypatch.setattr("ly2audio.pipeline.encode_mp3", fake_encode)
    monkeypatch.setattr("ly2audio.pipeline.command_version", lambda *a, **k: None)
    run_pipeline(paths, Config.load(), log=lambda message: None)
    assert paths.mp3_path.read_bytes() == b"new-mp3"
    assert not paths.failed_report_path.exists()
    report = json.loads(paths.report_path.read_text(encoding="utf-8"))
    assert report["status"] == "ok"

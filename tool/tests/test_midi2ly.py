from __future__ import annotations

import hashlib
import json
from pathlib import Path

import music21
import pytest

from midi2ly.cli import build_parser, main
from midi2ly.clean import clean_midi
from midi2ly.models import MidiPaths, find_input_midi_files
from midi2ly.pipeline import cleaning_decision, run_pipeline
from midi2ly.structure import StructureResult, _mscore_command, resolve_midi_ops_file
from pianocore.midi_analysis import analyze_midi, collect_meta
from pianocore.config import Config

from midi_helpers import TEMPO_120, read_control_changes, read_notes, read_pitchwheels, write_midi


def _create_sample_parts(note_t: str, note_b: str, measure_count: int = 4):
    p1 = music21.stream.Part(id="P1")
    p2 = music21.stream.Part(id="P2")
    for i in range(1, measure_count + 1):
        m1 = music21.stream.Measure(number=i)
        m2 = music21.stream.Measure(number=i)
        if i == 1:
            m1.append(music21.clef.TrebleClef())
            m1.append(music21.meter.TimeSignature("4/4"))
            m2.append(music21.clef.BassClef())
            m2.append(music21.meter.TimeSignature("4/4"))
        m1.append(music21.note.Note(note_t, type="whole"))
        m2.append(music21.note.Note(note_b, type="whole"))
        p1.append(m1)
        p2.append(m2)
    return p1, p2


def _mock_structure_factory(
    calls: list | None = None,
    ops_files: list | None = None,
    fail: bool = False,
):
    def mock_midi_to_musicxml(
        midi_path, musicxml_path, *, mscore_bin=None, timeout=120.0, midi_ops_file=None
    ):
        if fail:
            raise RuntimeError("MuseScore exploded")
        if calls is not None:
            calls.append(Path(midi_path).name)
        if ops_files is not None:
            ops_files.append(midi_ops_file)
        p1, p2 = _create_sample_parts("C5", "C3", measure_count=4)
        score = music21.stream.Score()
        score.append(p1)
        score.append(p2)
        musicxml_path.parent.mkdir(parents=True, exist_ok=True)
        score.write("musicxml", fp=str(musicxml_path))
        return StructureResult(
            musicxml_path=musicxml_path,
            measure_count=4,
            treble=p1,
            bass=p2,
        )

    return mock_midi_to_musicxml


def _mock_translate_all_chunks(chunks, config, lilypond_chunks_dir, output_path, **kwargs):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        f'% Title: {kwargs.get("title")}\n\\score {{ }}\n', encoding="utf-8"
    )
    return output_path


def _basic_midi(path: Path) -> Path:
    write_midi(
        path,
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [(0, 480, 60, 100), (490, 480, 60, 100), (960, 480, 64, 100)],
            }
        ],
        time_signature=(3, 4),
    )
    return path


# ---------------------------------------------------------------------------
# CLI parsing
# ---------------------------------------------------------------------------


def test_cli_parser_defaults():
    parser = build_parser()
    args = parser.parse_args(["Foo Bar"])
    assert args.target == "Foo Bar"
    assert args.title is None
    assert args.select is None
    assert args.chunk_seconds == 20.0
    assert args.clean is None
    assert args.merge_gap_ms == 30.0
    assert args.min_note_ms == 30.0
    assert args.midi_ops is None
    assert args.midi_measures_2x_less is True
    assert args.env_file is None
    assert not hasattr(args, "steps")
    assert not hasattr(args, "resume")


def test_cli_parser_custom_options():
    parser = build_parser()
    args = parser.parse_args(
        [
            "path/to/dir",
            "--title",
            "Custom Title",
            "--chunk-seconds",
            "15",
            "--clean",
            "--merge-gap-ms",
            "40",
            "--min-note-ms",
            "20",
            "--midi-ops",
            "ops.xml",
            "--no-midi-measures-2x-less",
            "--env-file",
            "my.env",
        ]
    )
    assert args.target == "path/to/dir"
    assert args.title == "Custom Title"
    assert args.chunk_seconds == 15.0
    assert args.clean is True
    assert args.merge_gap_ms == 40.0
    assert args.min_note_ms == 20.0
    assert args.midi_ops == Path("ops.xml")
    assert args.midi_measures_2x_less is False
    assert args.env_file == Path("my.env")


def test_cli_parser_no_clean_and_rejects_removed_options():
    parser = build_parser()
    assert parser.parse_args(["Foo", "--no-clean"]).clean is False
    for removed in (["--steps", "musicxml"], ["--resume"]):
        with pytest.raises(SystemExit):
            parser.parse_args(["Foo", *removed])


# ---------------------------------------------------------------------------
# Cleaning
# ---------------------------------------------------------------------------


def test_clean_selects_piano_and_drops_other_tracks(tmp_path):
    raw = write_midi(
        tmp_path / "raw.mid",
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [(0, 240, 60, 100), (240, 240, 64, 100)],
            },
            {
                "name": "acoustic guitar",
                "program": 24,
                "notes": [(0, 240, 43, 100), (120, 240, 47, 100)],
            },
        ],
    )
    cleaned = tmp_path / "cleaned.mid"
    stats = clean_midi(raw, cleaned)

    assert stats["raw_notes"] == 4
    assert stats["selected_notes"] == 2
    assert stats["clean_notes"] == 2
    assert [t["name"] for t in stats["selected_tracks"]] == ["acoustic piano"]
    assert stats["dropped_tracks"] == [
        {
            "index": 2,
            "name": "acoustic guitar",
            "program": 24,
            "note_count": 2,
            "unclosed_notes_closed": 0,
            "preserved_controllers": 0,
        }
    ]
    assert stats["piano_track_fallback"] is False
    assert [n[0] for n in read_notes(cleaned)] == [60, 64]
    midi = __import__("mido").MidiFile(str(cleaned))
    piano_track = midi.tracks[1]
    assert piano_track[0].type == "track_name" and piano_track[0].name == "Piano"
    assert any(m.type == "program_change" and m.program == 0 for m in piano_track)


def test_clean_merges_shredded_overlapping_and_close_notes(tmp_path):
    raw = write_midi(
        tmp_path / "raw.mid",
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [
                    (0, 480, 60, 100),
                    (490, 480, 60, 100),
                    (0, 480, 64, 100),
                    (672, 480, 64, 100),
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
    notes = read_notes(cleaned)
    by_pitch: dict[int, list[tuple[int, int]]] = {}
    for pitch, start, end in notes:
        by_pitch.setdefault(pitch, []).append((start, end))
    assert by_pitch[60] == [(0, 970)]
    assert by_pitch[64] == [(0, 480), (672, 1152)]
    assert by_pitch[67] == [(0, 600)]

    cleaned_wide = tmp_path / "cleaned_wide.mid"
    wide = clean_midi(raw, cleaned_wide, merge_gap_ms=300.0, min_note_ms=30.0)
    assert wide["merges"] == 3
    assert wide["clean_notes"] == 3


def test_clean_drops_short_notes_without_velocity_filtering(tmp_path):
    raw = write_midi(
        tmp_path / "raw.mid",
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [(0, 10, 60, 100), (0, 48, 64, 1)],
            }
        ],
    )
    cleaned = tmp_path / "cleaned.mid"
    stats = clean_midi(raw, cleaned, min_note_ms=30.0)
    assert stats["dropped_short_notes"] == 1
    assert stats["clean_notes"] == 1
    assert read_notes(cleaned) == [(64, 0, 48)]


def test_clean_falls_back_to_all_tracks_when_no_piano_identifiable(tmp_path):
    raw = write_midi(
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
    assert sorted(n[0] for n in read_notes(cleaned)) == [60, 67]


def test_clean_preserves_tempo_map_time_and_key_signature(tmp_path):
    raw = write_midi(
        tmp_path / "raw.mid",
        [{"name": "acoustic piano", "program": 0, "notes": [(0, 240, 60, 100)]}],
        tempo_events=[(0, TEMPO_120), (480, 750000)],
        time_signature=(6, 8),
        key_signature="D",
    )
    cleaned = tmp_path / "cleaned.mid"
    clean_midi(raw, cleaned)

    meta = collect_meta(__import__("mido").MidiFile(str(cleaned)))
    assert meta["tempo_events"] == [(0, TEMPO_120), (480, 750000)]
    assert meta["time_signature_events"] == [
        {"tick": 0, "numerator": 6, "denominator": 8}
    ]
    assert meta["key_signature_events"] == [{"tick": 0, "key": "D"}]
    info = analyze_midi(cleaned)
    assert info["detected_tempo_bpm"] == 120.0
    assert info["detected_time_signature"] == "6/8"


def test_clean_reports_pedal_absence(tmp_path):
    raw = write_midi(
        tmp_path / "raw.mid",
        [{"name": "acoustic piano", "program": 0, "notes": [(0, 240, 60, 100)]}],
    )
    stats = clean_midi(raw, tmp_path / "cleaned.mid")
    assert stats["pedal"]["present_in_raw"] is False
    assert stats["pedal"]["preserved"] is False
    assert stats["pedal"]["added"] is False
    assert "no pedal" in stats["pedal"]["note"].lower()
    assert stats["preserved_controllers"]["preserved_total"] == 0


def test_clean_preserves_pedal_and_performance_controllers(tmp_path):
    raw = write_midi(
        tmp_path / "raw.mid",
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [(0, 240, 60, 100), (480, 240, 64, 100)],
                "controls": [(0, 64, 127), (400, 64, 0), (500, 7, 100)],
                "pitchwheel": [(100, 1024), (600, 0)],
            },
            {
                "name": "acoustic guitar",
                "program": 24,
                "notes": [(0, 240, 43, 100)],
                "controls": [(0, 11, 90)],
            },
        ],
        time_signature=(4, 4),
    )
    cleaned = tmp_path / "cleaned.mid"
    stats = clean_midi(raw, cleaned)

    assert stats["pedal"]["present_in_raw"] is True
    assert stats["pedal"]["preserved"] is True
    assert stats["pedal"]["event_count"] == 2
    assert stats["pedal"]["added"] is False
    assert "Preserved 2" in stats["pedal"]["note"]
    preserved = stats["preserved_controllers"]
    assert preserved["preserved_total"] == 5
    by_control = {item["control"]: item for item in preserved["control_changes"]}
    assert by_control[64]["name"] == "sustain_pedal"
    assert by_control[64]["count"] == 2
    assert by_control[7]["count"] == 1
    assert preserved["pitchwheel_events"] == 2

    assert read_control_changes(cleaned) == [
        (64, 127, 0, 0),
        (64, 0, 400, 0),
        (7, 100, 500, 0),
    ]
    assert read_pitchwheels(cleaned) == [(1024, 100), (0, 600)]
    # Controllers from the dropped guitar track are not preserved.
    assert all(control != 11 for control, _v, _t, _c in read_control_changes(cleaned))


def test_clean_closes_unclosed_notes_at_track_end(tmp_path):
    raw = write_midi(
        tmp_path / "raw.mid",
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [
                    (0, 960, 64, 100),
                    (0, None, 60, 100),  # note_on with no note_off
                    (480, None, 67, 100),  # another unclosed note
                ],
            }
        ],
    )
    cleaned = tmp_path / "cleaned.mid"
    stats = clean_midi(raw, cleaned)
    assert stats["unclosed_notes_closed"] == 2
    assert stats["selected_tracks"][0]["unclosed_notes_closed"] == 2
    notes = read_notes(cleaned)
    # Both unclosed notes are closed at the track end (tick 960).
    assert (60, 0, 960) in notes
    assert (67, 480, 960) in notes
    assert (64, 0, 960) in notes


# ---------------------------------------------------------------------------
# Cleaning decision (auto-detection and flag overrides)
# ---------------------------------------------------------------------------


def _write_audio2midi_report(
    report_path: Path,
    midi_path: Path,
    *,
    status: str = "ok",
    recorded_hash: str | None = None,
    output_name: str = "transcribed.mid",
):
    digest = recorded_hash or hashlib.sha256(midi_path.read_bytes()).hexdigest()
    payload = {
        "stage": "audio2midi",
        "status": status,
        "outputs": [
            {
                "path": f"C:/somewhere/{output_name}",
                "sha256": digest,
                "size": midi_path.stat().st_size,
            }
        ],
    }
    report_path.write_text(json.dumps(payload), encoding="utf-8")


def test_cleaning_decision_auto_and_flags(tmp_path):
    midi = tmp_path / "transcribed.mid"
    midi.write_bytes(b"original")
    report = tmp_path / "audio2midi.report.json"

    ran, reason, has_report = cleaning_decision(midi, None)
    assert ran is False
    assert reason == "auto: no audio2midi report next to input"
    assert has_report is False

    _write_audio2midi_report(report, midi)
    ran, reason, has_report = cleaning_decision(midi, None)
    assert ran is True
    assert reason == "auto: audio2midi report matches input hash"
    assert has_report is True
    assert cleaning_decision(midi, None)[0] is True

    # status "success" is also accepted.
    _write_audio2midi_report(report, midi, status="success")
    assert cleaning_decision(midi, None) == (
        True,
        "auto: audio2midi report matches input hash",
        True,
    )

    # Manually edited MIDI beside the report -> hash differs -> OFF.
    midi.write_bytes(b"edited")
    ran, reason, has_report = cleaning_decision(midi, None)
    assert ran is False
    assert reason == (
        "auto: sibling report found but input hash differs "
        "(manually edited or different file)"
    )
    assert has_report is True

    # Failed-run status -> OFF.
    _write_audio2midi_report(report, midi, status="failed")
    ran, reason, _ = cleaning_decision(midi, None)
    assert ran is False
    assert reason == "auto: sibling report is a failed run"

    # Missing status counts as failed/not successful.
    report.write_text(json.dumps({"outputs": []}), encoding="utf-8")
    assert cleaning_decision(midi, None)[1] == "auto: sibling report is a failed run"

    # Explicit flags override every auto case.
    ran, reason, _ = cleaning_decision(midi, False)
    assert ran is False and reason == "flag: --no-clean"
    ran, reason, _ = cleaning_decision(midi, True)
    assert ran is True and reason == "flag: --clean"

    _write_audio2midi_report(report, midi)
    ran, reason, _ = cleaning_decision(midi, False)
    assert ran is False and reason == "flag: --no-clean"
    ran, reason, _ = cleaning_decision(midi, True)
    assert ran is True and reason == "flag: --clean"

    report.unlink()
    ran, reason, _ = cleaning_decision(midi, True)
    assert ran is True and reason == "flag: --clean"


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def _prepare_piece(tmp_path: Path, name: str, *, midi_name: str | None = None) -> tuple[Path, Path]:
    piece_dir = tmp_path / "sheet" / name
    piece_dir.mkdir(parents=True)
    work_dir = piece_dir / name
    work_dir.mkdir(parents=True)
    midi_name = midi_name or f"{name}.mid"
    _basic_midi(piece_dir / midi_name)
    return piece_dir, work_dir


def test_run_pipeline_manual_midi_cleaning_off_by_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir, work_dir = _prepare_piece(tmp_path, "Moonlight")

    structure_calls: list[str] = []
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory(structure_calls)
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)
    monkeypatch.setattr(
        "midi2ly.pipeline.resolve_mscore_binary", lambda override: Path("mscore")
    )
    monkeypatch.setattr(
        "midi2ly.pipeline.command_version", lambda *a, **k: "MuseScore4 4.7.4"
    )

    paths, title = MidiPaths.from_target("Moonlight")
    config = Config.load(chunk_seconds=20.0)
    run_pipeline(paths, config, title=title)

    assert structure_calls == ["Moonlight.mid"]
    assert (work_dir / "structured.musicxml").exists()
    assert (work_dir / "chunks" / "chunk_001.musicxml").exists()
    assert (work_dir / "Moonlight.ly").exists()
    assert "% Title: Moonlight" in (work_dir / "Moonlight.ly").read_text(encoding="utf-8")
    assert not (work_dir / "cleaned.mid").exists()

    report = json.loads((work_dir / "midi2ly.report.json").read_text(encoding="utf-8"))
    assert report["stage"] == "midi2ly"
    assert report["status"] == "ok"
    assert report["parameters"]["clean"] is False
    assert report["parameters"]["clean_flag"] is None
    assert report["parameters"]["select"] is None
    assert report["parameters"]["title_source"] == "derived"
    assert report["parameters"]["merge_gap_ms"] == 30.0
    assert report["parameters"]["min_note_ms"] == 30.0
    assert report["parameters"]["chunk_seconds"] == 20.0
    assert report["parameters"]["midi_measures_2x_less"] is True
    cleaning = report["statistics"]["cleaning"]
    assert cleaning["ran"] is False
    assert cleaning["reason"] == "auto: no audio2midi report next to input"
    assert cleaning["stats"] is None
    names = {item["name"] for item in report["available_parameters"]}
    assert {"--clean/--no-clean", "--merge-gap-ms", "--min-note-ms", "--chunk-seconds"} <= names
    assert all("description" in item and "default" in item for item in report["available_parameters"])
    source = piece_dir / "Moonlight.mid"
    assert report["inputs"][0]["path"] == str(source.resolve())
    assert report["inputs"][0]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    output_paths = {entry["path"] for entry in report["outputs"]}
    assert str((work_dir / "Moonlight.ly").resolve()) in output_paths
    assert str((work_dir / "structured.musicxml").resolve()) in output_paths
    assert str((work_dir / "chunks" / "chunk_001.musicxml").resolve()) in output_paths
    assert all("sha256" in entry and "size" in entry for entry in report["outputs"])
    assert report["external_tools"]["musescore"]["version"] == "MuseScore4 4.7.4"


def test_run_pipeline_auto_enables_cleaning_and_reuses_target_dir(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "AutoSong"
    target_dir = piece_dir / "AutoSong (YouTube -x)"
    target_dir.mkdir(parents=True)
    source_midi = _basic_midi(target_dir / "transcribed.mid")
    _write_audio2midi_report(target_dir / "audio2midi.report.json", source_midi)

    structure_calls: list[str] = []
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory(structure_calls)
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)
    monkeypatch.setattr(
        "midi2ly.pipeline.resolve_mscore_binary", lambda override: Path("mscore")
    )
    monkeypatch.setattr("midi2ly.pipeline.command_version", lambda *a, **k: None)

    paths, title = MidiPaths.from_target(source_midi)
    assert paths.work_dir == target_dir.resolve()
    assert paths.piece_dir == piece_dir.resolve()
    assert title == "AutoSong (YouTube -x)"
    config = Config.load()
    run_pipeline(paths, config, title=title)

    work_dir = target_dir
    assert not (target_dir / "transcribed").exists()
    assert len(structure_calls) == 1
    assert structure_calls[0].startswith(".cleaned.")
    assert structure_calls[0].endswith(".tmp.mid")
    assert (work_dir / "cleaned.mid").exists()
    assert (work_dir / "AutoSong (YouTube -x).ly").exists()
    report = json.loads((work_dir / "midi2ly.report.json").read_text(encoding="utf-8"))
    assert report["parameters"]["clean"] is True
    assert report["parameters"]["title"] == "AutoSong (YouTube -x)"
    assert report["parameters"]["title_source"] == "derived"
    assert report["parameters"]["select"] is None
    cleaning = report["statistics"]["cleaning"]
    assert cleaning["ran"] is True
    assert cleaning["reason"] == "auto: audio2midi report matches input hash"
    assert cleaning["stats"]["raw_notes"] == 3
    assert cleaning["stats"]["merges"] == 1
    assert cleaning["stats"]["clean_notes"] == 2
    cleaned_path = str((work_dir / "cleaned.mid").resolve())
    assert cleaned_path in {entry["path"] for entry in report["outputs"]}


def test_run_pipeline_clean_flag_overrides_auto_detection(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Override"
    piece_dir.mkdir(parents=True)
    source_midi = _basic_midi(piece_dir / "Override.mid")
    _write_audio2midi_report(piece_dir / "audio2midi.report.json", source_midi)

    structure_calls: list[str] = []
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory(structure_calls)
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)
    monkeypatch.setattr(
        "midi2ly.pipeline.resolve_mscore_binary", lambda override: Path("mscore")
    )
    monkeypatch.setattr("midi2ly.pipeline.command_version", lambda *a, **k: None)

    paths, title = MidiPaths.from_target(source_midi)
    work_dir = piece_dir
    run_pipeline(paths, Config.load(), title=title, clean=False, merge_gap_ms=45.0)
    assert structure_calls == ["Override.mid"]
    assert not (work_dir / "cleaned.mid").exists()
    report = json.loads((work_dir / "midi2ly.report.json").read_text(encoding="utf-8"))
    assert report["parameters"]["clean"] is False
    assert report["parameters"]["clean_flag"] is False
    assert report["parameters"]["merge_gap_ms"] == 45.0
    cleaning = report["statistics"]["cleaning"]
    assert cleaning["ran"] is False
    assert cleaning["reason"] == "flag: --no-clean"

    # Rerun with --clean forced on and a changed merge gap.
    structure_calls.clear()
    paths, title = MidiPaths.from_target(source_midi)
    run_pipeline(paths, Config.load(), title=title, clean=True, merge_gap_ms=500.0)
    assert len(structure_calls) == 1
    assert structure_calls[0].startswith(".cleaned.")
    assert structure_calls[0].endswith(".tmp.mid")
    assert (work_dir / "cleaned.mid").exists()
    report = json.loads((work_dir / "midi2ly.report.json").read_text(encoding="utf-8"))
    assert report["parameters"]["clean"] is True
    assert report["parameters"]["clean_flag"] is True
    assert report["parameters"]["merge_gap_ms"] == 500.0
    assert report["statistics"]["cleaning"]["ran"] is True
    assert report["statistics"]["cleaning"]["reason"] == "flag: --clean"
    assert report["statistics"]["cleaning"]["stats"]["merge_gap_ms"] == 500.0
    assert report["statistics"]["cleaning"]["stats"]["merges"] == 1


def _snapshot(work_dir: Path) -> dict[str, bytes]:
    snapshot: dict[str, bytes] = {}
    for path in sorted(work_dir.rglob("*")):
        if path.is_file():
            snapshot[str(path.relative_to(work_dir))] = path.read_bytes()
    return snapshot


def test_run_pipeline_failed_rerun_preserves_outputs_and_chunk_dirs(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    piece_dir, work_dir = _prepare_piece(tmp_path, "Boom")

    monkeypatch.setattr("midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory())
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)
    monkeypatch.setattr(
        "midi2ly.pipeline.resolve_mscore_binary", lambda override: Path("mscore")
    )
    monkeypatch.setattr("midi2ly.pipeline.command_version", lambda *a, **k: None)

    paths, title = MidiPaths.from_target("Boom")
    run_pipeline(paths, Config.load(), title=title)
    # Distinct known directory contents to prove the directory swap replaces them.
    (work_dir / "chunks" / "marker.txt").write_text("old-chunks", encoding="utf-8")
    (work_dir / "lilypond_chunks" / "marker.txt").write_text(
        "old-ly-chunks", encoding="utf-8"
    )
    before = _snapshot(work_dir)

    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory(fail=True)
    )
    with pytest.raises(RuntimeError, match="MuseScore exploded"):
        run_pipeline(paths, Config.load(), title=title)
    after = _snapshot(work_dir)
    after.pop("midi2ly.failed.report.json", None)
    assert after == before
    assert list(work_dir.glob("*.tmp*")) == []
    assert list(work_dir.glob(".*.tmp*")) == []
    failed = json.loads(
        (work_dir / "midi2ly.failed.report.json").read_text(encoding="utf-8")
    )
    assert failed["status"] == "failed"
    assert "MuseScore exploded" in failed["error"]
    assert failed["parameters"]["merge_gap_ms"] == 30.0
    failed_outputs = {Path(item["path"]): item for item in failed["outputs"]}
    assert (work_dir / "Boom.ly") in failed_outputs
    assert failed_outputs[work_dir / "Boom.ly"]["sha256"] == hashlib.sha256(
        (work_dir / "Boom.ly").read_bytes()
    ).hexdigest()
    assert (work_dir / "chunks" / "marker.txt") in failed_outputs

    # A successful rerun swaps the chunk dirs (removing the marker files) and
    # removes the stale failed report.
    monkeypatch.setattr("midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory())
    run_pipeline(paths, Config.load(), title=title)
    assert not (work_dir / "chunks" / "marker.txt").exists()
    assert not (work_dir / "lilypond_chunks" / "marker.txt").exists()
    assert not (work_dir / "midi2ly.failed.report.json").exists()
    report = json.loads((work_dir / "midi2ly.report.json").read_text(encoding="utf-8"))
    assert report["status"] == "ok"


def test_run_pipeline_reads_external_midi_in_place(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    midi_file = _basic_midi(tmp_path / "downloads" / "My Song.mid")

    monkeypatch.setattr("midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory())
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)
    monkeypatch.setattr(
        "midi2ly.pipeline.resolve_mscore_binary", lambda override: Path("mscore")
    )
    monkeypatch.setattr("midi2ly.pipeline.command_version", lambda *a, **k: None)

    original = midi_file.read_bytes()
    paths, title = MidiPaths.from_target(midi_file)
    run_pipeline(paths, Config.load(), title=title)

    work_dir = (tmp_path / "downloads" / "My Song").resolve()
    assert midi_file.read_bytes() == original
    assert not (work_dir / "My Song.mid").exists()
    assert (work_dir / "structured.musicxml").exists()
    assert (work_dir / "My Song.ly").exists()


def test_run_pipeline_no_midi_raises(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    work_dir = tmp_path / "sheet" / "Empty"
    work_dir.mkdir(parents=True)

    paths, title = MidiPaths.from_target("Empty")
    with pytest.raises(FileNotFoundError, match="No MIDI file found"):
        run_pipeline(paths, Config.load(), title=title)


def test_main_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir, work_dir = _prepare_piece(tmp_path, "CliSong")

    monkeypatch.setattr("midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory())
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)
    monkeypatch.setattr(
        "midi2ly.pipeline.resolve_mscore_binary", lambda override: Path("mscore")
    )
    monkeypatch.setattr("midi2ly.pipeline.command_version", lambda *a, **k: None)

    exit_code = main(["CliSong"])
    assert exit_code == 0
    assert (work_dir / "CliSong.ly").exists()
    assert (work_dir / "midi2ly.report.json").exists()
    assert not (work_dir / "cleaned.mid").exists()


def test_run_pipeline_refuses_output_overwriting_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Conflict"
    work_dir = piece_dir / "target"
    work_dir.mkdir(parents=True)
    source = _basic_midi(work_dir / "cleaned.mid")
    paths = MidiPaths(
        piece_dir=piece_dir,
        work_dir=work_dir,
        source_midi=source,
        musicxml_path=work_dir / "structured.musicxml",
        chunks_dir=work_dir / "chunks",
        lilypond_chunks_dir=work_dir / "lilypond_chunks",
        output_path=work_dir / "Conflict.ly",
        target_key="target",
    )
    with pytest.raises(ValueError, match="Refusing to overwrite input"):
        run_pipeline(paths, Config.load(), title="Conflict", clean=True)
    assert source.exists()


# ---------------------------------------------------------------------------
# Structure helpers
# ---------------------------------------------------------------------------


def test_resolve_midi_ops_file_generated_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr("midi2ly.structure._MIDI_OPS_DIR", tmp_path / "ops")
    ops = resolve_midi_ops_file()
    assert ops is not None and ops.exists()
    text = ops.read_text(encoding="utf-8")
    assert "<MeasureCount2xLess>true</MeasureCount2xLess>" in text

    assert resolve_midi_ops_file(measures_2x_less=False) is None


def test_resolve_midi_ops_file_explicit_wins(tmp_path):
    ops_file = tmp_path / "custom.xml"
    ops_file.write_text("<MidiOptions></MidiOptions>", encoding="utf-8")
    assert resolve_midi_ops_file(ops_file, measures_2x_less=False) == ops_file

    with pytest.raises(FileNotFoundError):
        resolve_midi_ops_file(tmp_path / "missing.xml")


def test_mscore_command_includes_ops_flag(tmp_path):
    midi = tmp_path / "in.mid"
    out = tmp_path / "out.musicxml"
    ops = tmp_path / "ops.xml"

    without = _mscore_command(Path("mscore"), out, midi, None)
    assert without == ["mscore", "-o", str(out), str(midi)]

    with_ops = _mscore_command(Path("mscore"), out, midi, ops)
    assert with_ops == ["mscore", "-M", str(ops), "-o", str(out), str(midi)]


def test_run_pipeline_passes_midi_ops_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir, work_dir = _prepare_piece(tmp_path, "OpsSong")

    ops_files: list = []
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml",
        _mock_structure_factory(ops_files=ops_files),
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)
    monkeypatch.setattr(
        "midi2ly.pipeline.resolve_mscore_binary", lambda override: Path("mscore")
    )
    monkeypatch.setattr("midi2ly.pipeline.command_version", lambda *a, **k: None)

    paths, title = MidiPaths.from_target("OpsSong")
    config = Config.load(chunk_seconds=20.0)
    run_pipeline(paths, config, title=title)

    assert len(ops_files) == 1
    assert ops_files[0] is not None
    assert Path(ops_files[0]).exists()

    ops_files.clear()
    config_off = Config.load(chunk_seconds=20.0, midi_measures_2x_less=False)
    (work_dir / "structured.musicxml").unlink()
    run_pipeline(paths, config_off, title=title)
    assert ops_files == [None]


def test_find_input_midi_files_skips_derived_midi(tmp_path):
    work_dir = tmp_path / "My Song"
    work_dir.mkdir()
    (work_dir / "transcription.mid").write_text("input")
    (work_dir / "My Song.mid").write_text("lilypond export")

    assert find_input_midi_files(work_dir) == [work_dir / "transcription.mid"]

    (work_dir / "transcription.mid").unlink()
    assert find_input_midi_files(work_dir) == [work_dir / "My Song.mid"]


def test_config_load_midi_ops_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MSCORE_MIDI_OPS", "custom_ops.xml")
    config = Config.load()
    assert config.midi_ops_file == Path("custom_ops.xml")
    assert config.midi_measures_2x_less is True

    monkeypatch.setenv("MSCORE_MIDI_OPS", "")
    config = Config.load(midi_measures_2x_less=False)
    assert config.midi_ops_file is None
    assert config.midi_measures_2x_less is False

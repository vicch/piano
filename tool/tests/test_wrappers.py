from __future__ import annotations

import sys
from pathlib import Path

import pytest

import pianocore.orchestrate as orchestrate
from pianocore.models import slugify_title
from pianocore.report import write_report
from pianocore.fs import file_record
from pianocore.tools import format_command
from audio2ly.cli import main as audio2ly_main
from audio2ly.cli import build_parser as audio2ly_parser
from sheet2ly.cli import main as sheet2ly_main
from sheet2ly.cli import build_parser as sheet2ly_parser


def _stage_from_argv(argv: list[str]) -> str:
    assert argv[0] == sys.executable
    assert argv[1] == "-m"
    return argv[2]


def _arg_value(argv: list[str], flag: str):
    if flag not in argv:
        return None
    index = argv.index(flag)
    return argv[index + 1] if index + 1 < len(argv) else None


def _report_outputs(work_dir: Path, paths: list[Path]) -> list[dict]:
    records = []
    for path in paths:
        if path.is_file():
            records.append(file_record(path))
    return records


def _install_fake_stages(
    monkeypatch,
    *,
    work_dir: Path,
    calls: list[list[str]],
    fail_stage: str | None = None,
    fail_code: int = 3,
    warnings_by_stage: dict[str, list[str]] | None = None,
) -> None:
    warnings_by_stage = warnings_by_stage or {}

    def fake_run(argv):
        stage = _stage_from_argv(argv)
        calls.append(list(argv))
        if fail_stage == stage:
            write_report(
                work_dir / f"{stage}.failed.report.json",
                {
                    "stage": stage,
                    "status": "failed",
                    "error": f"{stage} exploded",
                    "inputs": [],
                    "outputs": _report_outputs(
                        work_dir,
                        [
                            work_dir / "transcribed.mid",
                            work_dir / "structured.musicxml",
                            work_dir / "recognized.musicxml",
                            work_dir / "recognized.mid",
                        ],
                    ),
                    "statistics": {},
                    "warnings": warnings_by_stage.get(stage, []),
                    "external_tools": {},
                },
            )
            return orchestrate.subprocess.CompletedProcess(argv, fail_code)

        target = Path(argv[3])
        title = _arg_value(argv, "--title") or (
            target.stem if target.is_file() else target.name
        )
        inputs = []
        if target.is_file():
            role = {
                "audio2midi": "audio",
                "midi2xml": "midi",
                "sheet2xml": "image",
                "xml2ly": "musicxml",
            }.get(stage)
            inputs.append(file_record(target, role=role))
        if stage == "audio2midi":
            out = work_dir / "transcribed.mid"
            out.write_bytes(b"raw-midi")
            outputs = [out]
            statistics = {
                "audio_duration_seconds": 1.5,
                "detected_tempo_bpm": 120,
                "detected_time_signature": "4/4",
                "total_notes": 4,
                "tracks": [{"name": "Piano", "note_count": 4}],
            }
            external_tools = {"muscriptor": {"version": "0.4.0"}}
        elif stage == "midi2xml":
            out = work_dir / "structured.musicxml"
            out.write_text("<score-partwise/>", encoding="utf-8")
            outputs = [out]
            statistics = {
                "cleaning": {
                    "ran": True,
                    "stats": {
                        "raw_notes": 4,
                        "clean_notes": 3,
                        "merges": 1,
                        "dropped_short_notes": 1,
                    },
                },
                "measures": 2,
            }
            external_tools = {"musescore": {"version": "4.7"}}
        elif stage == "sheet2xml":
            page1 = work_dir / "recognized_001.musicxml"
            merged = work_dir / "recognized.musicxml"
            page1.write_text("<score-partwise/>", encoding="utf-8")
            merged.write_text("<score-partwise/>", encoding="utf-8")
            outputs = [page1, merged]
            prep = "--prep" in argv
            derive_midi = "--midi" in argv
            if prep:
                prepped = work_dir / "prepped_001.png"
                prepped.write_bytes(b"prepped-png")
                outputs.append(prepped)
            if derive_midi:
                midi_out = work_dir / "recognized.mid"
                midi_out.write_bytes(b"derived-midi")
                outputs.append(midi_out)
            statistics = {
                "pages": 1,
                "merged_measures": 2,
                "merged_note_count": 4,
                "merged_rest_count": 0,
                "prep": {"enabled": prep, "max_skew": 3.0},
                "derived_midi": {
                    "requested": derive_midi,
                    "produced": derive_midi,
                    "rh_notes": 3 if derive_midi else None,
                    "lh_notes": 2 if derive_midi else None,
                    "total_notes": 5 if derive_midi else None,
                    "ties_merged": 1 if derive_midi else None,
                },
            }
            external_tools = {"homr": {"version": "1.0.0"}}
        elif stage == "xml2ly":
            out = work_dir / f"{slugify_title(title)}.ly"
            out.write_text("% ly\n", encoding="utf-8")
            chunk = work_dir / "chunks" / "chunk_001.musicxml"
            chunk.parent.mkdir(parents=True, exist_ok=True)
            chunk.write_text("<score-partwise/>", encoding="utf-8")
            outputs = [out, chunk]
            statistics = {"measures": 2, "chunks": 1}
            external_tools = {"music21": {"version": "9.1"}}
        else:  # pragma: no cover - defensive
            raise AssertionError(f"unexpected stage {stage}")
        write_report(
            work_dir / f"{stage}.report.json",
            {
                "stage": stage,
                "status": "ok",
                "inputs": inputs,
                "outputs": _report_outputs(work_dir, outputs),
                "statistics": statistics,
                "warnings": warnings_by_stage.get(stage, []),
                "external_tools": external_tools,
                "parameters": {},
                "available_parameters": [],
            },
        )
        return orchestrate.subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(orchestrate.subprocess, "run", fake_run)


def _write_audio(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"audio")
    return path


def _write_image(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"image")
    return path


# ---------------------------------------------------------------------------
# Parsers/help
# ---------------------------------------------------------------------------


def test_wrapper_help_grouped_with_defaults_and_epilog():
    sheet_help = sheet2ly_parser().format_help()
    assert "target options:" in sheet_help
    assert "sheet2xml options:" in sheet_help
    assert "xml2ly options:" in sheet_help
    assert "environment and config:" in sheet_help
    assert "default:" in sheet_help
    assert "run the atomic stage directly" in sheet_help
    assert "--sheet-prep" in sheet_help
    assert "--sheet-midi" in sheet_help
    assert "--xml-chunk-seconds" in sheet_help

    audio_help = audio2ly_parser().format_help()
    assert "target options:" in audio_help
    assert "audio2midi options:" in audio_help
    assert "midi2xml options:" in audio_help
    assert "xml2ly options:" in audio_help
    assert "environment and config:" in audio_help
    assert "default:" in audio_help
    assert "run the atomic stage directly" in audio_help
    assert "--midi-clean" in audio_help and "--midi-no-clean" in audio_help
    assert "--midi-merge-gap-ms" in audio_help
    for removed in ("--steps", "--resume", "--force", "--dry-run"):
        assert removed not in audio_help


def test_wrapper_parser_defaults_and_boolean_flags():
    args = sheet2ly_parser().parse_args(["Song"])
    assert args.sheet_prep is False
    assert args.sheet_max_skew == 3.0
    assert args.sheet_midi is False
    assert args.xml_chunk_seconds == 20.0
    assert args.title is None and args.select is None and args.env_file is None
    assert not hasattr(args, "steps")
    assert not hasattr(args, "resume")

    args = audio2ly_parser().parse_args(["Song", "--midi-clean"])
    assert args.midi_clean is True
    args = audio2ly_parser().parse_args(["Song", "--midi-no-clean"])
    assert args.midi_clean is False
    args = audio2ly_parser().parse_args(["Song"])
    assert args.midi_clean is None
    assert args.midi_merge_gap_ms == 30.0
    assert args.audio_model is None and args.audio_instruments is None


# ---------------------------------------------------------------------------
# sheet2ly
# ---------------------------------------------------------------------------


def test_sheet2ly_runs_stages_in_order_and_writes_manifest(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Song"
    piece.mkdir(parents=True)
    image = _write_image(piece / "Song.png")
    work_dir = piece / "Song"
    calls: list[list[str]] = []
    _install_fake_stages(
        monkeypatch,
        work_dir=work_dir,
        calls=calls,
        warnings_by_stage={
            "sheet2xml": ["beat-sum: page 1, measure 2, staff 1: 4/16 divisions"]
        },
    )
    exit_code = sheet2ly_main(
        [
            str(image),
            "--sheet-prep",
            "--sheet-max-skew",
            "2.5",
            "--sheet-midi",
            "--xml-chunk-seconds",
            "12.5",
        ]
    )
    assert exit_code == 0
    assert [_stage_from_argv(argv) for argv in calls] == ["sheet2xml", "xml2ly"]

    stdout = capsys.readouterr().out
    assert "=== sheet2ly manifest ===" in stdout
    assert "[1/2] sheet2xml" in stdout
    assert "[2/2] xml2ly" in stdout
    assert "FINAL OUTPUT" in stdout
    assert "recognized_001.musicxml" in stdout
    assert "recognized.mid" in stdout
    assert "sheet2xml.report.json" in stdout
    assert "MusicXML: open in MuseScore" in stdout
    assert "MIDI: play/import" in stdout
    assert "FINAL OUTPUT: compile with lilypond" in stdout
    assert "warnings: 1 (full list in" in stdout
    assert all(ord(ch) < 128 for ch in stdout)

    report = orchestrate._read_json(work_dir / "sheet2ly.report.json")
    assert report is not None
    assert report["stage"] == "sheet2ly"
    assert report["status"] == "ok"
    assert report["target"] == str(image)
    assert report["title"] == "Song"
    assert report["title_source"] == "derived"
    assert report["work_dir"] == str(work_dir.resolve())
    assert report["parameters"]["sheet_prep"] is True
    assert report["parameters"]["sheet_max_skew"] == 2.5
    assert report["parameters"]["sheet_midi"] is True
    assert report["parameters"]["xml_chunk_seconds"] == 12.5
    names = {item["name"] for item in report["available_parameters"]}
    assert {"--sheet-prep", "--sheet-max-skew", "--sheet-midi", "--xml-chunk-seconds"} <= names
    assert report["warnings"] == [
        "beat-sum: page 1, measure 2, staff 1: 4/16 divisions"
    ]
    assert report["statistics"]["validator_warning_count"] == 1
    assert report["statistics"]["completed_stages"] == 2
    assert "failed_stage" not in report
    assert report["final_output"]["path"].endswith("Song.ly")
    assert report["final_output"]["short_sha256"]
    assert report["external_tools"]["sheet2xml"]["homr"]["version"] == "1.0.0"
    assert report["external_tools"]["xml2ly"]["music21"]["version"] == "9.1"

    manifest = report["manifest"]
    assert report["stages"] == manifest
    assert [entry["stage"] for entry in manifest] == ["sheet2xml", "xml2ly"]
    assert [entry["status"] for entry in manifest] == ["ok", "ok"]
    first = manifest[0]
    assert first["argv"] == calls[0]
    assert first["argv_line"] == format_command(calls[0])
    assert first["runtime_seconds"] >= 0
    assert first["inputs"][0]["path"] == str(image.resolve())
    assert first["inputs"][0]["short_sha256"]
    assert first["report_path"] == str((work_dir / "sheet2xml.report.json").resolve())
    assert first["report_exists"] is True
    assert first["report_file"]["path"] == first["report_path"]
    artifact_names = {Path(a["path"]).name for a in first["artifacts"]}
    assert {
        "recognized_001.musicxml",
        "recognized.musicxml",
        "prepped_001.png",
        "recognized.mid",
    } <= artifact_names
    for artifact in first["artifacts"]:
        assert isinstance(artifact["size"], int)
        assert len(artifact["sha256"]) == 64
        assert len(artifact["short_sha256"]) == 12
        assert artifact["hint"]
    assert first["statistics"]["pages"] == 1
    assert first["statistics"]["measures"] == 2
    assert first["statistics"]["notes"] == 4
    assert first["statistics"]["prep"] is True
    assert first["statistics"]["derived_midi_notes"] == 5
    assert first["statistics"]["warnings"] == 1
    assert first["warnings"] == [
        "beat-sum: page 1, measure 2, staff 1: 4/16 divisions"
    ]
    assert first["warning_count"] == 1
    second = manifest[1]
    assert second["statistics"]["measures"] == 2
    assert second["statistics"]["chunks"] == 1
    assert any(a["final"] for a in second["artifacts"])
    final_artifact = next(a for a in second["artifacts"] if a["final"])
    assert final_artifact["hint"].startswith("FINAL OUTPUT")
    assert report["final_output"]["path"] == final_artifact["path"]


def test_sheet2ly_forwards_parameters_in_argv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Song"
    piece.mkdir(parents=True)
    image = _write_image(piece / "Song.png")
    env_file = tmp_path / "custom.env"
    env_file.write_text("", encoding="utf-8")
    work_dir = piece / "Song"
    calls: list[list[str]] = []
    _install_fake_stages(monkeypatch, work_dir=work_dir, calls=calls)

    exit_code = sheet2ly_main(
        [
            str(image),
            "--title",
            "Custom Title",
            "--sheet-prep",
            "--sheet-max-skew",
            "2.5",
            "--sheet-midi",
            "--xml-chunk-seconds",
            "12.5",
            "--env-file",
            str(env_file),
        ]
    )
    assert exit_code == 0
    assert calls[0] == [
        sys.executable,
        "-m",
        "sheet2xml",
        str(image.resolve()),
        "--title",
        "Custom Title",
        "--env-file",
        str(env_file.resolve()),
        "--prep",
        "--max-skew",
        "2.5",
        "--midi",
    ]
    assert calls[1] == [
        sys.executable,
        "-m",
        "xml2ly",
        str((work_dir / "recognized.musicxml").resolve()),
        "--title",
        "Custom Title",
        "--env-file",
        str(env_file.resolve()),
        "--chunk-seconds",
        "12.5",
    ]
    report = orchestrate._read_json(work_dir / "sheet2ly.report.json")
    assert report["title"] == "Custom Title"
    assert report["title_source"] == "flag"
    assert report["parameters"]["sheet_prep"] is True
    assert report["parameters"]["sheet_midi"] is True
    assert report["parameters"]["xml_chunk_seconds"] == 12.5


def test_sheet2ly_forwards_select_for_multi_image_page_set(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Sets"
    piece.mkdir(parents=True)
    _write_image(piece / "A 1.png")
    _write_image(piece / "A 2.png")
    _write_image(piece / "B.png")
    calls: list[list[str]] = []
    _install_fake_stages(monkeypatch, work_dir=piece / "A", calls=calls)
    exit_code = sheet2ly_main([str(piece), "--select", "A"])
    assert exit_code == 0
    assert "sheet2xml" == _stage_from_argv(calls[0])
    assert str(piece.resolve()) in calls[0]
    assert "--select" in calls[0]
    assert calls[0][calls[0].index("--select") + 1]
    assert calls[1][3] == str((piece / "A" / "recognized.musicxml").resolve())


def test_sheet2ly_failure_stops_chain_and_marks_not_run(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Broken"
    piece.mkdir(parents=True)
    image = _write_image(piece / "Broken.png")
    work_dir = piece / "Broken"
    calls: list[list[str]] = []
    _install_fake_stages(
        monkeypatch,
        work_dir=work_dir,
        calls=calls,
        fail_stage="sheet2xml",
        fail_code=7,
    )
    exit_code = sheet2ly_main([str(image)])
    assert exit_code == 7
    assert [_stage_from_argv(argv) for argv in calls] == ["sheet2xml"]
    report = orchestrate._read_json(work_dir / "sheet2ly.failed.report.json")
    assert report is not None
    assert report["status"] == "failed"
    assert report["failed_stage"] == "sheet2xml"
    assert report["reproduce_command"] == format_command(calls[0])
    assert report["failed_report_path"] == str(
        (work_dir / "sheet2xml.failed.report.json").resolve()
    )
    assert [e["status"] for e in report["manifest"]] == ["failed", "not_run"]
    not_run = report["manifest"][1]
    assert not_run["stage"] == "xml2ly"
    assert not_run["argv"][0] == sys.executable
    assert report["final_output"] is None
    assert not (work_dir / "sheet2ly.report.json").exists()
    stdout = capsys.readouterr().out
    assert "FAILED STAGE: sheet2xml" in stdout
    assert "Exit code: 7" in stdout
    assert "sheet2xml.failed.report.json" in stdout
    assert "Reproduce: " + format_command(calls[0]) in stdout
    assert "[2/2] xml2ly" in stdout and "NOT RUN" in stdout
    assert "FINAL OUTPUT: not produced" in stdout


# ---------------------------------------------------------------------------
# audio2ly
# ---------------------------------------------------------------------------


def test_audio2ly_runs_all_three_stages_and_forwards_parameters(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Tune"
    piece.mkdir(parents=True)
    audio = _write_audio(piece / "Tune.mp3")
    env_file = tmp_path / "custom.env"
    env_file.write_text("", encoding="utf-8")
    work_dir = piece / "Tune"
    calls: list[list[str]] = []
    _install_fake_stages(monkeypatch, work_dir=work_dir, calls=calls)
    exit_code = audio2ly_main(
        [
            str(audio),
            "--title",
            "Tune Title",
            "--audio-model",
            "small",
            "--audio-instruments",
            "acoustic_piano",
            "--midi-no-clean",
            "--midi-merge-gap-ms",
            "45",
            "--xml-chunk-seconds",
            "15",
            "--env-file",
            str(env_file),
        ]
    )
    assert exit_code == 0
    assert [_stage_from_argv(argv) for argv in calls] == [
        "audio2midi",
        "midi2xml",
        "xml2ly",
    ]
    assert calls[0] == [
        sys.executable,
        "-m",
        "audio2midi",
        str(audio.resolve()),
        "--title",
        "Tune Title",
        "--env-file",
        str(env_file.resolve()),
        "--model",
        "small",
        "--instruments",
        "acoustic_piano",
    ]
    assert calls[1] == [
        sys.executable,
        "-m",
        "midi2xml",
        str((work_dir / "transcribed.mid").resolve()),
        "--title",
        "Tune Title",
        "--env-file",
        str(env_file.resolve()),
        "--no-clean",
        "--merge-gap-ms",
        "45",
    ]
    assert calls[2] == [
        sys.executable,
        "-m",
        "xml2ly",
        str((work_dir / "structured.musicxml").resolve()),
        "--title",
        "Tune Title",
        "--env-file",
        str(env_file.resolve()),
        "--chunk-seconds",
        "15",
    ]

    report = orchestrate._read_json(work_dir / "audio2ly.report.json")
    assert report["status"] == "ok"
    assert report["stage"] == "audio2ly"
    assert report["title"] == "Tune Title"
    assert report["parameters"]["audio_model"] == "small"
    assert report["parameters"]["audio_instruments"] == "acoustic_piano"
    assert report["parameters"]["midi_clean"] is False
    assert report["parameters"]["midi_merge_gap_ms"] == 45.0
    assert report["parameters"]["xml_chunk_seconds"] == 15.0
    manifest = report["manifest"]
    assert [entry["stage"] for entry in manifest] == [
        "audio2midi",
        "midi2xml",
        "xml2ly",
    ]
    assert manifest[0]["statistics"]["notes"] == 4
    assert manifest[0]["statistics"]["tracks"] == 1
    assert manifest[0]["statistics"]["tempo_bpm"] == 120
    assert manifest[1]["statistics"]["clean_ran"] is True
    assert manifest[1]["statistics"]["cleaning_merges"] == 1
    assert manifest[1]["statistics"]["cleaning_drops"] == 1
    assert manifest[1]["statistics"]["measures"] == 2
    assert manifest[2]["statistics"]["chunks"] == 1
    assert report["statistics"]["completed_stages"] == 3
    assert report["final_output"]["path"].endswith("Tune Title.ly")
    assert "=== audio2ly manifest ===" in capsys.readouterr().out


def test_audio2ly_failure_preserves_previous_wrapper_report_and_marks_partial_manifest(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Tune"
    piece.mkdir(parents=True)
    audio = _write_audio(piece / "Tune.mp3")
    work_dir = piece / "Tune"
    calls: list[list[str]] = []
    _install_fake_stages(monkeypatch, work_dir=work_dir, calls=calls)
    assert audio2ly_main([str(audio)]) == 0
    previous_report = (work_dir / "audio2ly.report.json").read_bytes()
    previous_outputs = {
        path.name: path.read_bytes()
        for path in work_dir.iterdir()
        if path.is_file() and path.name.endswith(".report.json") is False
    }

    calls.clear()
    _install_fake_stages(
        monkeypatch,
        work_dir=work_dir,
        calls=calls,
        fail_stage="midi2xml",
        fail_code=5,
    )
    exit_code = audio2ly_main([str(audio)])
    assert exit_code == 5
    assert [_stage_from_argv(argv) for argv in calls] == [
        "audio2midi",
        "midi2xml",
    ]
    assert (work_dir / "audio2ly.report.json").read_bytes() == previous_report
    failed = orchestrate._read_json(work_dir / "audio2ly.failed.report.json")
    assert failed is not None
    assert failed["status"] == "failed"
    assert failed["failed_stage"] == "midi2xml"
    assert failed["reproduce_command"] == format_command(calls[1])
    assert failed["failed_report_path"] == str(
        (work_dir / "midi2xml.failed.report.json").resolve()
    )
    assert [e["status"] for e in failed["manifest"]] == [
        "ok",
        "failed",
        "not_run",
    ]
    assert failed["manifest"][2]["stage"] == "xml2ly"
    assert failed["final_output"] is None
    assert failed["statistics"]["validator_warning_count"] == 0
    for name, content in previous_outputs.items():
        assert (work_dir / name).read_bytes() == content

    stdout = capsys.readouterr().out
    assert "FAILED STAGE: midi2xml" in stdout
    assert "Exit code: 5" in stdout
    assert "midi2xml.failed.report.json" in stdout
    assert "Reproduce: " + format_command(calls[1]) in stdout
    assert "[3/3] xml2ly" in stdout and "NOT RUN" in stdout
    assert "=== audio2ly failed manifest" not in stdout


def test_audio2ly_url_target_and_select_resolution(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # URL target resolves under sheet/<title>/<target>
    calls: list[list[str]] = []
    url = "https://www.youtube.com/watch?v=abc123"
    # Pre-resolve expected work dir via AudioPaths
    from audio2midi.models import AudioPaths

    paths, title = AudioPaths.from_target(url, title="Url Song")
    _install_fake_stages(monkeypatch, work_dir=paths.work_dir, calls=calls)
    exit_code = audio2ly_main([url, "--title", "Url Song"])
    assert exit_code == 0
    assert calls[0][3] == url
    assert calls[1][3] == str((paths.work_dir / "transcribed.mid").resolve())

    # Piece directory selection resolves once and passes explicit audio file.
    piece = tmp_path / "sheet" / "Picked"
    piece.mkdir(parents=True)
    audio_b = _write_audio(piece / "B.mp3")
    _write_audio(piece / "A.mp3")
    from audio2midi.models import AudioPaths as AP2

    picked_paths, picked_title = AP2.from_target(str(piece), select="B")
    calls.clear()
    _install_fake_stages(monkeypatch, work_dir=picked_paths.work_dir, calls=calls)
    exit_code = audio2ly_main([str(piece), "--select", "B"])
    assert exit_code == 0
    assert picked_title == "B"
    assert calls[0][3] == str(audio_b.resolve())
    assert calls[1][3] == str((picked_paths.work_dir / "transcribed.mid").resolve())


def test_wrapper_missing_env_file_errors(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Song"
    piece.mkdir(parents=True)
    audio = _write_audio(piece / "Song.mp3")
    exit_code = audio2ly_main([str(audio), "--env-file", str(tmp_path / "missing.env")])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Env file not found" in captured.err

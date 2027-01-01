from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import music21
import pytest

from midi2xml.models import Midi2XmlPaths
from midi2xml.pipeline import run_pipeline as run_midi2xml
from midi2xml.structure import StructureResult
from xml2ly.cli import build_parser, main
from xml2ly.models import Xml2LyPaths, find_input_musicxml_files
from xml2ly.pipeline import detect_input_source_type, run_pipeline
from pianocore.config import Config

from midi_helpers import write_midi

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE_XML = FIXTURES / "split_equivalence.musicxml"
FIXTURE_GOLDEN = FIXTURES / "split_equivalence.golden.ly"


def _sample_musicxml_bytes() -> bytes:
    return FIXTURE_XML.read_bytes()


def _copy_fixture_xml(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURE_XML, path)
    return path


def _write_musicxml(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _single_staff_musicxml() -> str:
    return """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0"><part-list>
<score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
<part id="P1">
  <measure number="1"><attributes><divisions>4</divisions><key><fifths>0</fifths></key>
    <time><beats>4</beats><beat-type>4</beat-type></time>
    <clef><sign>G</sign><line>2</line></clef></attributes>
    <note><pitch><step>C</step><octave>5</octave></pitch><duration>16</duration><type>whole</type></note>
  </measure>
</part></score-partwise>"""


def _three_staff_musicxml() -> str:
    parts = []
    clefs = {"P1": ("G", 2, 5), "P2": ("F", 4, 3), "P3": ("G", 2, 4)}
    for pid, (sign, line, octave) in clefs.items():
        parts.append(
            f'<part id="{pid}">'
            f'<measure number="1"><attributes><divisions>4</divisions>'
            f'<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>'
            f"<clef><sign>{sign}</sign><line>{line}</line></clef></attributes>"
            f"<note><pitch><step>C</step><octave>{octave}</octave></pitch>"
            f"<duration>16</duration><type>whole</type></note></measure></part>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<score-partwise version="4.0"><part-list>'
        '<score-part id="P1"><part-name>Treble</part-name></score-part>'
        '<score-part id="P2"><part-name>Bass</part-name></score-part>'
        '<score-part id="P3"><part-name>Extra</part-name></score-part>'
        "</part-list>" + "".join(parts) + "</score-partwise>"
    )


def _key_time_change_musicxml() -> str:
    def part(pid: str, clef_sign: str, clef_line: int, treble_octave: int) -> str:
        measures: list[str] = []
        for index in range(1, 11):
            attributes = ""
            if index == 1:
                attributes += (
                    "<attributes><divisions>1</divisions><key><fifths>0</fifths></key>"
                    "<time><beats>4</beats><beat-type>4</beat-type></time>"
                    f"<clef><sign>{clef_sign}</sign><line>{clef_line}</line></clef>"
                    "</attributes>"
                    "<direction><direction-type><metronome><per-minute>60</per-minute>"
                    "</metronome></direction-type>"
                    '<sound tempo="60"/></direction>'
                )
            elif index == 3:
                attributes += "<attributes><key><fifths>1</fifths></key></attributes>"
            elif index == 9:
                attributes += (
                    "<attributes><time><beats>3</beats><beat-type>4</beat-type></time>"
                    "</attributes>"
                )
            if index <= 8:
                notes = (
                    f"<note><pitch><step>C</step><octave>{treble_octave}</octave></pitch>"
                    "<duration>4</duration><type>whole</type></note>"
                )
            else:
                notes = (
                    f"<note><pitch><step>D</step><octave>{treble_octave}</octave></pitch>"
                    "<duration>1</duration><type>quarter</type></note>"
                ) * 3
            measures.append(f'<measure number="{index}">{attributes}{notes}</measure>')
        return f'<part id="{pid}">' + "".join(measures) + "</part>"

    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<score-partwise version="4.0"><part-list>'
        '<score-part id="P1"><part-name>Treble</part-name></score-part>'
        '<score-part id="P2"><part-name>Bass</part-name></score-part>'
        "</part-list>"
        + part("P1", "G", 2, 5)
        + part("P2", "F", 4, 3)
        + "</score-partwise>"
    )


def _mock_translate_all_chunks(chunks, config, lilypond_chunks_dir, output_path, **kwargs):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        f'% Title: {kwargs.get("title")}\n\\score {{ }}\n', encoding="utf-8"
    )
    return output_path


def _normalize_ly(text: str) -> str:
    return "\n".join(
        line for line in text.splitlines() if not line.startswith("\\include ")
    )


def _basic_midi(path: Path) -> Path:
    write_midi(
        path,
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [(0, 480, 60, 100)],
            }
        ],
        time_signature=(4, 4),
    )
    return path


def _write_midi2xml_report(report_path: Path, musicxml_path: Path, *, source_type: str | None = "midi-structured", status: str = "ok"):
    digest = hashlib.sha256(musicxml_path.read_bytes()).hexdigest()
    payload = {
        "stage": "midi2xml",
        "status": status,
        "outputs": [
            {
                "path": str(musicxml_path.resolve()),
                "sha256": digest,
                "size": musicxml_path.stat().st_size,
            }
        ],
    }
    if source_type is not None:
        payload["source_type"] = source_type
    report_path.write_text(json.dumps(payload), encoding="utf-8")
    return payload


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
    assert args.env_file is None
    assert not hasattr(args, "steps")
    assert not hasattr(args, "resume")
    assert not hasattr(args, "clean")
    assert not hasattr(args, "merge_gap_ms")
    assert not hasattr(args, "midi_measures_2x_less")


def test_cli_parser_custom_options():
    parser = build_parser()
    args = parser.parse_args(
        [
            "path/to/dir",
            "--title",
            "Custom Title",
            "--chunk-seconds",
            "15",
            "--env-file",
            "my.env",
        ]
    )
    assert args.target == "path/to/dir"
    assert args.title == "Custom Title"
    assert args.chunk_seconds == 15.0
    assert args.env_file == Path("my.env")


def test_cli_parser_rejects_removed_options():
    parser = build_parser()
    for removed in (
        ["--steps", "musicxml"],
        ["--resume"],
        ["--clean"],
        ["--merge-gap-ms", "30"],
        ["--min-note-ms", "30"],
        ["--midi-ops", "ops.xml"],
        ["--midi-measures-2x-less"],
    ):
        with pytest.raises(SystemExit):
            parser.parse_args(["Foo", *removed])


# ---------------------------------------------------------------------------
# Target resolution
# ---------------------------------------------------------------------------


def test_find_input_musicxml_files(tmp_path):
    d = tmp_path / "song"
    d.mkdir()
    (d / "score.musicxml").write_text("")
    (d / "other.xml").write_text("")
    (d / "compressed.mxl").write_text("")
    (d / "ignore.mid").write_text("")
    (d / "chunks").mkdir()
    (d / "chunks" / "nested.musicxml").write_text("")

    assert [f.name for f in find_input_musicxml_files(d)] == [
        "compressed.mxl",
        "other.xml",
        "score.musicxml",
    ]


def test_xml2ly_paths_from_target_dir_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Foo Bar"
    piece_dir.mkdir(parents=True)
    (piece_dir / "score.musicxml").write_text("")

    paths, title = Xml2LyPaths.from_target("Foo Bar")
    assert title == "score"
    assert paths.piece_dir == piece_dir.resolve()
    assert paths.work_dir == piece_dir.resolve() / "score"
    assert paths.source_musicxml == (piece_dir / "score.musicxml").resolve()
    assert paths.chunks_dir == paths.work_dir / "chunks"
    assert paths.lilypond_chunks_dir == paths.work_dir / "lilypond_chunks"
    assert paths.output_path == paths.work_dir / "score.ly"


def test_xml2ly_paths_with_title_override(tmp_path):
    d = tmp_path / "my_dir"
    d.mkdir()
    (d / "score.musicxml").write_text("")
    paths, title = Xml2LyPaths.from_target(d, title="Custom Title")
    assert title == "Custom Title"
    assert paths.work_dir == d.resolve() / "score"
    assert paths.output_path == paths.work_dir / "Custom Title.ly"


def test_xml2ly_paths_from_external_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    xml_file = tmp_path / "downloads" / "My Score.musicxml"
    xml_file.parent.mkdir(parents=True)
    xml_file.write_text("")

    paths, title = Xml2LyPaths.from_target(xml_file)
    assert title == "My Score"
    work_dir = (tmp_path / "downloads" / "My Score").resolve()
    assert paths.work_dir == work_dir
    assert paths.source_musicxml == xml_file.resolve()
    assert paths.output_path == work_dir / "My Score.ly"


def test_xml2ly_paths_multiple_musicxml_require_select(tmp_path):
    d = tmp_path / "song"
    d.mkdir()
    (d / "v1.musicxml").write_text("")
    (d / "v2.musicxml").write_text("")

    with pytest.raises(ValueError, match="Multiple targets found"):
        Xml2LyPaths.from_target(d)
    paths, title = Xml2LyPaths.from_target(d, select="2")
    assert title == "v2"
    assert paths.source_musicxml == (d / "v2.musicxml").resolve()
    assert paths.work_dir == d.resolve() / "v2"


def test_xml2ly_rejects_non_musicxml_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    midi = tmp_path / "song.mid"
    midi.write_bytes(b"midi")
    with pytest.raises(ValueError, match="Unsupported target file"):
        Xml2LyPaths.from_target(midi)


def test_xml2ly_explicit_file_in_target_dir_reuses_dir_and_title(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "白桦林"
    target = piece / "白桦林 (YouTube -x)"
    target.mkdir(parents=True)
    (target / "midi2xml.report.json").write_text("{}", encoding="utf-8")
    xml = _copy_fixture_xml(target / "structured.musicxml")

    paths, title = Xml2LyPaths.from_target(xml)
    assert title == "白桦林 (YouTube -x)"
    assert paths.work_dir == target.resolve()
    assert paths.piece_dir == piece.resolve()
    assert paths.source_musicxml == xml.resolve()
    assert paths.output_path == target.resolve() / "白桦林 (YouTube -x).ly"
    assert not (target / "structured").exists()

    custom_paths, custom_title = Xml2LyPaths.from_target(xml, title="Custom")
    assert custom_title == "Custom"
    assert custom_paths.work_dir == target.resolve()
    assert custom_paths.output_path == target.resolve() / "Custom.ly"


def test_explicit_file_in_target_dir_reuses_target_dir_for_midi2xml(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "白桦林"
    target = piece / "白桦林 (YouTube -x)"
    target.mkdir(parents=True)
    (target / "audio2midi.report.json").write_text("{}", encoding="utf-8")
    midi = target / "transcribed.mid"
    midi.write_bytes(b"midi")

    midi_paths, midi_title = Midi2XmlPaths.from_target(midi)
    assert midi_title == "白桦林 (YouTube -x)"
    assert midi_paths.work_dir == target.resolve()
    assert midi_paths.piece_dir == piece.resolve()
    assert midi_paths.source_midi == midi.resolve()
    assert not (target / "transcribed").exists()

    custom_paths, custom_title = Midi2XmlPaths.from_target(midi, title="Custom")
    assert custom_title == "Custom"
    assert custom_paths.work_dir == target.resolve()


# ---------------------------------------------------------------------------
# Source type detection
# ---------------------------------------------------------------------------


def test_detect_source_type_from_matching_sibling_report(tmp_path):
    xml = _copy_fixture_xml(tmp_path / "structured.musicxml")
    assert detect_input_source_type(xml) == "unknown"

    report = tmp_path / "midi2xml.report.json"
    _write_midi2xml_report(report, xml)
    assert detect_input_source_type(xml) == "midi-structured"

    _write_midi2xml_report(report, xml, source_type="omr")
    assert detect_input_source_type(xml) == "omr"

    _write_midi2xml_report(report, xml, status="failed")
    assert detect_input_source_type(xml) == "unknown"

    _write_midi2xml_report(report, xml)
    xml.write_bytes(xml.read_bytes() + b"\n")
    assert detect_input_source_type(xml) == "unknown"


def test_detect_source_type_ignores_failed_report(tmp_path):
    xml = _copy_fixture_xml(tmp_path / "structured.musicxml")
    _write_midi2xml_report(
        tmp_path / "midi2xml.failed.report.json", xml, status="failed"
    )
    assert detect_input_source_type(xml) == "unknown"


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def test_run_pipeline_musicxml_to_ly(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Song"
    piece_dir.mkdir(parents=True)
    xml = _copy_fixture_xml(piece_dir / "score.musicxml")
    work_dir = piece_dir / "score"

    paths, title = Xml2LyPaths.from_target(xml)
    assert paths.work_dir == work_dir.resolve()
    run_pipeline(paths, Config.load(chunk_seconds=20.0), title=title)

    assert (work_dir / "chunks" / "chunk_001.musicxml").exists()
    assert (work_dir / "chunks" / "chunk_002.musicxml").exists()
    assert (work_dir / "lilypond_chunks" / "chunk_001.ly").exists()
    assert (work_dir / "lilypond_chunks" / "chunk_002.ly").exists()
    assert (work_dir / "score.ly").exists()

    report_payload = json.loads((work_dir / "xml2ly.report.json").read_text(encoding="utf-8"))
    assert report_payload["stage"] == "xml2ly"
    assert report_payload["status"] == "ok"
    assert report_payload["source_type"] == "unknown"
    assert report_payload["parameters"]["title"] == "score"
    assert report_payload["parameters"]["title_source"] == "derived"
    assert report_payload["parameters"]["select"] is None
    assert report_payload["parameters"]["chunk_seconds"] == 20.0
    assert report_payload["statistics"]["measures"] == 10
    assert report_payload["statistics"]["chunks"] == 2
    assert report_payload["statistics"]["output_lilypond"] == str((work_dir / "score.ly").resolve())
    names = {item["name"] for item in report_payload["available_parameters"]}
    assert {"--title/-t", "--select", "--chunk-seconds", "--env-file"} <= names
    assert all(
        "description" in item and "default" in item
        for item in report_payload["available_parameters"]
    )
    assert report_payload["inputs"][0]["path"] == str(xml.resolve())
    assert report_payload["inputs"][0]["sha256"] == hashlib.sha256(xml.read_bytes()).hexdigest()
    output_paths = {entry["path"] for entry in report_payload["outputs"]}
    assert str((work_dir / "score.ly").resolve()) in output_paths
    assert str((work_dir / "chunks" / "chunk_001.musicxml").resolve()) in output_paths
    assert all("sha256" in entry and "size" in entry for entry in report_payload["outputs"])


def test_run_pipeline_explicit_file_in_target_dir_records_source_type(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "White Birch"
    target = piece / "White Birch (YouTube -x)"
    target.mkdir(parents=True)
    xml = _copy_fixture_xml(target / "structured.musicxml")
    _write_midi2xml_report(target / "midi2xml.report.json", xml)

    monkeypatch.setattr(
        "xml2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks
    )
    paths, title = Xml2LyPaths.from_target(xml)
    run_pipeline(paths, Config.load(), title=title)

    assert paths.work_dir == target.resolve()
    assert title == "White Birch (YouTube -x)"
    output = target / "White Birch (YouTube -x).ly"
    assert output.exists()
    assert "% Title: White Birch (YouTube -x)" in output.read_text(encoding="utf-8")
    assert (target / "chunks" / "chunk_001.musicxml").exists()
    assert (target / "lilypond_chunks").is_dir()
    report_payload = json.loads((target / "xml2ly.report.json").read_text(encoding="utf-8"))
    assert report_payload["source_type"] == "midi-structured"
    assert report_payload["parameters"]["title"] == "White Birch (YouTube -x)"
    assert report_payload["parameters"]["title_source"] == "derived"


def test_run_pipeline_failed_rerun_preserves_outputs_and_chunk_dirs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Boom"
    piece_dir.mkdir(parents=True)
    xml = _copy_fixture_xml(piece_dir / "Boom.musicxml")
    work_dir = piece_dir / "Boom"

    monkeypatch.setattr(
        "xml2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks
    )
    paths, title = Xml2LyPaths.from_target(xml)
    run_pipeline(paths, Config.load(), title=title)
    assert (work_dir / "Boom.ly").exists()
    # Distinct known directory contents to prove the directory swap replaces them.
    (work_dir / "chunks" / "marker.txt").write_text("old-chunks", encoding="utf-8")
    (work_dir / "lilypond_chunks" / "marker.txt").write_text(
        "old-ly-chunks", encoding="utf-8"
    )
    before = {
        str(path.relative_to(work_dir)): path.read_bytes()
        for path in sorted(work_dir.rglob("*"))
        if path.is_file()
    }

    def fail_translate(*args, **kwargs):
        raise RuntimeError("LilyPond exploded")

    monkeypatch.setattr("xml2ly.pipeline.translate_all_chunks", fail_translate)
    with pytest.raises(RuntimeError, match="LilyPond exploded"):
        run_pipeline(paths, Config.load(), title=title)
    after = {
        str(path.relative_to(work_dir)): path.read_bytes()
        for path in sorted(work_dir.rglob("*"))
        if path.is_file()
    }
    after.pop("xml2ly.failed.report.json", None)
    assert after == before
    assert list(work_dir.glob("*.tmp*")) == []
    assert list(work_dir.glob(".*.tmp*")) == []
    failed = json.loads(
        (work_dir / "xml2ly.failed.report.json").read_text(encoding="utf-8")
    )
    assert failed["status"] == "failed"
    assert "LilyPond exploded" in failed["error"]
    assert failed["source_type"] == "unknown"
    failed_outputs = {Path(item["path"]): item for item in failed["outputs"]}
    assert (work_dir / "Boom.ly") in failed_outputs
    assert failed_outputs[work_dir / "Boom.ly"]["sha256"] == hashlib.sha256(
        (work_dir / "Boom.ly").read_bytes()
    ).hexdigest()
    assert (work_dir / "chunks" / "marker.txt") in failed_outputs
    assert (work_dir / "lilypond_chunks" / "marker.txt") in failed_outputs

    # A successful rerun swaps the chunk dirs (removing the marker files) and
    # removes the stale failed report.
    monkeypatch.setattr(
        "xml2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks
    )
    run_pipeline(paths, Config.load(), title=title)
    assert not (work_dir / "chunks" / "marker.txt").exists()
    assert not (work_dir / "lilypond_chunks" / "marker.txt").exists()
    assert not (work_dir / "xml2ly.failed.report.json").exists()
    report_payload = json.loads((work_dir / "xml2ly.report.json").read_text(encoding="utf-8"))
    assert report_payload["status"] == "ok"


def test_run_pipeline_no_musicxml_raises(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Empty"
    piece_dir.mkdir(parents=True)

    paths, title = Xml2LyPaths.from_target("Empty")
    with pytest.raises(FileNotFoundError, match="No MusicXML file found"):
        run_pipeline(paths, Config.load(), title=title)


def test_main_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "CliSong"
    piece_dir.mkdir(parents=True)
    _copy_fixture_xml(piece_dir / "CliSong.musicxml")
    work_dir = piece_dir / "CliSong"

    monkeypatch.setattr(
        "xml2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks
    )

    exit_code = main(["CliSong"])
    assert exit_code == 0
    assert (work_dir / "CliSong.ly").exists()
    assert (work_dir / "xml2ly.report.json").exists()


def test_run_pipeline_refuses_output_overwriting_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Conflict"
    work_dir = piece_dir / "target"
    work_dir.mkdir(parents=True)
    source = _copy_fixture_xml(work_dir / "Conflict.ly")
    paths = Xml2LyPaths(
        piece_dir=piece_dir,
        work_dir=work_dir,
        source_musicxml=source,
        chunks_dir=work_dir / "chunks",
        lilypond_chunks_dir=work_dir / "lilypond_chunks",
        output_path=source,
        target_key="target",
    )
    with pytest.raises(ValueError, match="Refusing to overwrite input"):
        run_pipeline(paths, Config.load(), title="Conflict")
    assert source.exists()


def test_split_equivalence_fixture_golden(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Split Fixture"
    piece_dir.mkdir(parents=True)
    target_dir = piece_dir / "Split Fixture (MIDI)"
    target_dir.mkdir(parents=True)
    (target_dir / "audio2midi.report.json").write_text("{}", encoding="utf-8")
    midi = _basic_midi(target_dir / "transcribed.mid")

    def mock_structure(midi_path, musicxml_path, *, mscore_bin=None, timeout=120.0, midi_ops_file=None):
        musicxml_path.parent.mkdir(parents=True, exist_ok=True)
        musicxml_path.write_bytes(_sample_musicxml_bytes())
        score = music21.converter.parse(str(FIXTURE_XML))
        parts = list(score.parts)
        return StructureResult(
            musicxml_path=musicxml_path,
            measure_count=10,
            treble=parts[0],
            bass=parts[1],
            command=["mscore", "-o", str(musicxml_path), str(midi_path)],
        )

    monkeypatch.setattr("midi2xml.pipeline.midi_to_musicxml", mock_structure)
    monkeypatch.setattr(
        "midi2xml.pipeline.resolve_mscore_binary", lambda override: Path("mscore")
    )
    monkeypatch.setattr("midi2xml.pipeline.command_version", lambda *a, **k: None)

    midi_paths, title = Midi2XmlPaths.from_target(midi)
    run_midi2xml(midi_paths, Config.load(), title=title)
    structured = target_dir.resolve() / "structured.musicxml"
    assert structured.read_bytes() == FIXTURE_XML.read_bytes()
    midi_report = json.loads(
        (target_dir / "midi2xml.report.json").read_text(encoding="utf-8")
    )
    assert midi_report["source_type"] == "midi-structured"

    xml_paths, xml_title = Xml2LyPaths.from_target(structured, title="Split Fixture")
    run_pipeline(xml_paths, Config.load(), title=xml_title)
    output = target_dir.resolve() / "Split Fixture.ly"
    assert output.exists()
    assert _normalize_ly(output.read_text(encoding="utf-8")) == _normalize_ly(
        FIXTURE_GOLDEN.read_text(encoding="utf-8")
    )
    xml_report = json.loads(
        (target_dir / "xml2ly.report.json").read_text(encoding="utf-8")
    )
    assert xml_report["source_type"] == "midi-structured"
    assert xml_report["statistics"]["measures"] == 10
    assert xml_report["statistics"]["chunks"] == 2


def test_xml2ly_emits_tempo_command(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Tempo"
    piece_dir.mkdir(parents=True)
    xml = _copy_fixture_xml(piece_dir / "score.musicxml")
    paths, title = Xml2LyPaths.from_target(xml)
    run_pipeline(paths, Config.load(), title=title)
    text = (piece_dir / "score" / "score.ly").read_text(encoding="utf-8")
    assert "\\tempo 4 = 60" in text


def test_xml2ly_honors_mid_score_key_and_time_changes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Modulations"
    piece_dir.mkdir(parents=True)
    xml = _write_musicxml(
        piece_dir / "Modulations.musicxml", _key_time_change_musicxml()
    )
    paths, title = Xml2LyPaths.from_target(xml)
    run_pipeline(paths, Config.load(chunk_seconds=20.0), title=title)
    text = (piece_dir / "Modulations" / "Modulations.ly").read_text(encoding="utf-8")
    assert "\\key c \\major" in text
    assert "\\time 4/4" in text
    assert text.count("\\key c \\major") == 2
    assert text.count("\\key g \\major") == 2
    assert text.count("\\time 4/4") == 2
    assert text.count("\\time 3/4") == 2
    # The changes belong to the measure stream, not the global header.
    assert text.index("\\key g \\major") > text.index("\\time 4/4")
    assert text.index("\\time 3/4") > text.index("\\key g \\major")


def test_xml2ly_rejects_single_staff_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Single"
    piece_dir.mkdir(parents=True)
    xml = _write_musicxml(piece_dir / "Single.musicxml", _single_staff_musicxml())
    paths, title = Xml2LyPaths.from_target(xml)
    with pytest.raises(ValueError, match="Single-staff MusicXML is not supported"):
        run_pipeline(paths, Config.load(), title=title)
    assert not list((piece_dir / "Single").glob("*.ly"))
    assert (piece_dir / "Single" / "xml2ly.failed.report.json").exists()


def test_xml2ly_rejects_extra_staves(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Three"
    piece_dir.mkdir(parents=True)
    xml = _write_musicxml(piece_dir / "Three.musicxml", _three_staff_musicxml())
    paths, title = Xml2LyPaths.from_target(xml)
    with pytest.raises(ValueError, match="extra staves are not supported"):
        run_pipeline(paths, Config.load(), title=title)


def test_xml2ly_sheet_omr_source_type_and_same_template(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Water"
    target = piece / "Water (OMR)"
    target.mkdir(parents=True)
    xml = _copy_fixture_xml(target / "recognized.musicxml")
    digest = hashlib.sha256(xml.read_bytes()).hexdigest()
    report_payload = {
        "stage": "sheet2xml",
        "status": "ok",
        "source_type": "sheet-omr",
        "outputs": [
            {
                "path": str(xml.resolve()),
                "sha256": digest,
                "size": xml.stat().st_size,
            }
        ],
    }
    (target / "sheet2xml.report.json").write_text(
        json.dumps(report_payload), encoding="utf-8"
    )
    assert detect_input_source_type(xml) == "sheet-omr"
    paths, title = Xml2LyPaths.from_target(xml, title="Split Fixture")
    run_pipeline(paths, Config.load(), title=title)
    output = target / "Split Fixture.ly"
    assert output.exists()
    assert _normalize_ly(output.read_text(encoding="utf-8")) == _normalize_ly(
        FIXTURE_GOLDEN.read_text(encoding="utf-8")
    )
    xml_report = json.loads(
        (target / "xml2ly.report.json").read_text(encoding="utf-8")
    )
    assert xml_report["source_type"] == "sheet-omr"
    assert xml_report["status"] == "ok"

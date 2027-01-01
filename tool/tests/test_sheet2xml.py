from __future__ import annotations

import builtins
import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

import sheet2xml.omr as omr_module
import sheet2xml.pipeline as sheet_pipeline
import sheet2xml.raster as raster_module
from sheet2xml.cli import build_parser, main
from sheet2xml.models import (
    Sheet2XmlPaths,
    find_image_files,
    group_image_pages,
    sheet_candidates,
)
from sheet2xml.omr import (
    OMRError,
    PageRunResult,
    homr_version,
    recognize_page,
    resolve_homr_command,
)
from sheet2xml.pipeline import run_pipeline
from sheet2xml.raster import pdf_page_count, render_pdf_page
from sheet2xml.validate import MusicXMLValidator, page_xml_counts
from pianocore.config import Config


def _write_image(path: Path, data: bytes = b"fake-image-bytes") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _homr_musicxml(measure_count: int = 2, *, start_number: int = 1) -> str:
    measures: list[str] = []
    for index in range(measure_count):
        number = start_number + index
        attributes = ""
        if index == 0:
            attributes = (
                "<attributes><divisions>4</divisions><key><fifths>0</fifths></key>"
                "<time><beats>4</beats><beat-type>4</beat-type></time>"
                "<staves>2</staves><clef number=\"1\"><sign>G</sign><line>2</line></clef>"
                "<clef number=\"2\"><sign>F</sign><line>4</line></clef></attributes>"
            )
        treble = (
            "<note><pitch><step>C</step><octave>5</octave></pitch>"
            "<duration>16</duration><voice>1</voice><type>whole</type>"
            "<staff>1</staff></note>"
        )
        bass = (
            "<backup><duration>16</duration></backup>"
            "<note><pitch><step>C</step><octave>3</octave></pitch>"
            "<duration>16</duration><voice>5</voice><type>whole</type>"
            "<staff>2</staff></note>"
        )
        measures.append(
            f'<measure number="{number}">{attributes}{treble}{bass}</measure>'
        )
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
        '<score-partwise version="4.0"><work><work-title>Test</work-title></work>'
        '<part-list><score-part id="P1"><part-name>Piano</part-name></score-part>'
        "</part-list>"
        '<part id="P1">' + "".join(measures) + "</part></score-partwise>"
    )


def _two_part_musicxml(treble_measures: int, bass_measures: int) -> str:
    def part(pid: str, clef: str, count: int) -> str:
        measures = []
        for i in range(1, count + 1):
            attributes = ""
            if i == 1:
                attributes = (
                    "<attributes><divisions>4</divisions><key><fifths>0</fifths></key>"
                    "<time><beats>4</beats><beat-type>4</beat-type></time>"
                    f"<clef><sign>{clef[0]}</sign><line>{clef[1]}</line></clef>"
                    "</attributes>"
                )
            measures.append(
                f'<measure number="{i}">{attributes}'
                "<note><pitch><step>C</step><octave>5</octave></pitch>"
                "<duration>16</duration><voice>1</voice><type>whole</type></note>"
                "</measure>"
            )
        return f'<part id="{pid}">' + "".join(measures) + "</part>"

    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
        "<score-partwise version=\"4.0\"><part-list>"
        '<score-part id="P1"><part-name>Treble</part-name></score-part>'
        '<score-part id="P2"><part-name>Bass</part-name></score-part>'
        "</part-list>"
        + part("P1", "G2", treble_measures)
        + part("P2", "F4", bass_measures)
        + "</score-partwise>"
    )


def _fake_recognize_factory(
    xml_pages: list[str] | dict[int, str],
    *,
    calls: list[dict] | None = None,
):
    state = {"index": 0}

    def fake_recognize(
        source_path,
        out_musicxml,
        *,
        page_number=None,
        page_label="1",
        dpi=300.0,
        timeout=1800.0,
    ):
        call_index = state["index"]
        state["index"] += 1
        if calls is not None:
            calls.append(
                {
                    "source": Path(source_path),
                    "page_number": page_number,
                    "page_label": page_label,
                    "dpi": dpi,
                    "timeout": timeout,
                }
            )
        if isinstance(xml_pages, dict):
            key = page_number if page_number is not None else call_index + 1
            xml = xml_pages[key]
        else:
            xml = xml_pages[call_index]
        Path(out_musicxml).write_text(xml, encoding="utf-8")
        source = Path(source_path)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        return PageRunResult(
            output_path=Path(out_musicxml),
            argv=[
                "uvx",
                "--no-config",
                "--default-index",
                "https://pypi.org/simple",
                "--python",
                "3.12",
                "--from",
                "homr[cpu]",
                "homr",
                "image.png",
            ],
            cwd="C:/Temp/sheet2xml-test",
            image_name="image.png",
            image_sha256=digest,
            elapsed_seconds=1.25,
        )

    return fake_recognize


# ---------------------------------------------------------------------------
# CLI parsing
# ---------------------------------------------------------------------------


def test_cli_parser_defaults():
    parser = build_parser()
    args = parser.parse_args(["Foo Bar"])
    assert args.target == "Foo Bar"
    assert args.title is None
    assert args.select is None
    assert args.dpi == 300.0
    assert args.timeout == 1800.0
    assert args.env_file is None
    assert not hasattr(args, "steps")
    assert not hasattr(args, "resume")
    assert not hasattr(args, "clean")
    assert not hasattr(args, "chunk_seconds")
    assert not hasattr(args, "omr_backend")


def test_cli_parser_custom_options():
    parser = build_parser()
    args = parser.parse_args(
        [
            "path/to/dir",
            "--title",
            "Custom Title",
            "--select",
            "2",
            "--dpi",
            "150",
            "--timeout",
            "60",
            "--env-file",
            "my.env",
        ]
    )
    assert args.target == "path/to/dir"
    assert args.title == "Custom Title"
    assert args.select == "2"
    assert args.dpi == 150.0
    assert args.timeout == 60.0
    assert args.env_file == Path("my.env")


def test_cli_parser_rejects_removed_options():
    parser = build_parser()
    for removed in (
        ["--steps", "musicxml"],
        ["--resume"],
        ["--chunk-seconds", "20"],
        ["--clean"],
        ["--omr-backend", "oemer"],
    ):
        with pytest.raises(SystemExit):
            parser.parse_args(["Foo", *removed])


# ---------------------------------------------------------------------------
# Target resolution and page-set grouping
# ---------------------------------------------------------------------------


def test_group_image_pages_natural_sort(tmp_path):
    piece = tmp_path / "sheet" / "Etude"
    piece.mkdir(parents=True)
    for name in ("score 10.png", "score 2.png", "score 1.png", "page1.png", "page2.png"):
        _write_image(piece / name)
    images = find_image_files(piece)
    assert [p.name for p in images] == [
        "page1.png",
        "page2.png",
        "score 1.png",
        "score 2.png",
        "score 10.png",
    ]
    candidates = group_image_pages(images, piece)
    by_label = {candidate.label: candidate for candidate in candidates}
    assert set(by_label) == {"page", "score"}
    assert [p.name for p in by_label["score"].files] == [
        "score 1.png",
        "score 2.png",
        "score 10.png",
    ]
    assert by_label["score"].detail == "3 pages"
    assert [p.name for p in by_label["page"].files] == ["page1.png", "page2.png"]
    assert by_label["page"].detail == "2 pages"


def test_group_image_pages_numeric_only_uses_piece_name(tmp_path):
    piece = tmp_path / "sheet" / "Waltz"
    piece.mkdir(parents=True)
    for name in ("2.png", "1.png"):
        _write_image(piece / name)
    candidates = group_image_pages(find_image_files(piece), piece)
    assert len(candidates) == 1
    assert candidates[0].label == "Waltz"
    assert [p.name for p in candidates[0].files] == ["1.png", "2.png"]


def test_sheet_candidates_pdf_precedence(tmp_path):
    piece = tmp_path / "sheet" / "Piece"
    piece.mkdir(parents=True)
    (piece / "Piece.pdf").write_bytes(b"%PDF")
    _write_image(piece / "Piece 1.png")
    _write_image(piece / "Piece 2.png")
    candidates = sheet_candidates(piece)
    assert [c.label for c in candidates] == ["Piece"]
    assert candidates[0].files == [piece / "Piece.pdf"]
    assert candidates[0].detail == ".pdf"


def test_sheet2xml_paths_from_target_dir_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Foo Bar"
    piece.mkdir(parents=True)
    _write_image(piece / "Foo 1.png")
    _write_image(piece / "Foo 2.png")

    paths, title = Sheet2XmlPaths.from_target("Foo Bar")
    assert title == "Foo"
    assert paths.work_dir == (piece / "Foo").resolve()
    assert paths.source_kind == "image"
    assert paths.source_files == [
        (piece / "Foo 1.png").resolve(),
        (piece / "Foo 2.png").resolve(),
    ]
    assert paths.musicxml_path == paths.work_dir / "recognized.musicxml"
    assert [p.name for p in paths.page_musicxml_paths()] == [
        "recognized_001.musicxml",
        "recognized_002.musicxml",
    ]


def test_sheet2xml_paths_external_pdf_and_image(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pdf = tmp_path / "downloads" / "My Score.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"%PDF")
    paths, title = Sheet2XmlPaths.from_target(pdf)
    assert title == "My Score"
    assert paths.source_kind == "pdf"
    assert paths.work_dir == (tmp_path / "downloads" / "My Score").resolve()
    assert paths.source_pdf == pdf.resolve()

    image = tmp_path / "downloads" / "page 1.png"
    _write_image(image)
    image_paths, image_title = Sheet2XmlPaths.from_target(image)
    assert image_title == "page 1"
    assert image_paths.source_kind == "image"
    assert image_paths.work_dir == (tmp_path / "downloads" / "page 1").resolve()


def test_sheet2xml_paths_multiple_targets_require_select(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Sets"
    piece.mkdir(parents=True)
    _write_image(piece / "A 1.png")
    _write_image(piece / "A 2.png")
    _write_image(piece / "B.png")
    with pytest.raises(ValueError, match="Multiple targets found"):
        Sheet2XmlPaths.from_target("Sets")
    paths, title = Sheet2XmlPaths.from_target("Sets", select="B")
    assert title == "B"
    assert paths.source_files == [(piece / "B.png").resolve()]
    paths, title = Sheet2XmlPaths.from_target("Sets", select="1")
    assert title == "A"
    assert len(paths.source_files) == 2


def test_sheet2xml_explicit_image_in_target_dir_reuses_dir_and_title(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Piece"
    target = piece / "Piece (Scan)"
    target.mkdir(parents=True)
    (target / "sheet2xml.report.json").write_text("{}", encoding="utf-8")
    image = _write_image(target / "downloaded.png")

    paths, title = Sheet2XmlPaths.from_target(image)
    assert title == "Piece (Scan)"
    assert paths.work_dir == target.resolve()
    assert paths.piece_dir == piece.resolve()
    assert paths.source_files == [image.resolve()]
    assert not (target / "downloaded").exists()

    custom_paths, custom_title = Sheet2XmlPaths.from_target(image, title="Custom")
    assert custom_title == "Custom"
    assert custom_paths.work_dir == target.resolve()


def test_sheet2xml_rejects_non_sheet_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    midi = tmp_path / "song.mid"
    midi.write_bytes(b"midi")
    with pytest.raises(ValueError, match="Unsupported target file"):
        Sheet2XmlPaths.from_target(midi)


# ---------------------------------------------------------------------------
# OMR runner / homr argv
# ---------------------------------------------------------------------------


def _patch_uvx(monkeypatch):
    monkeypatch.setattr(
        omr_module.shutil,
        "which",
        lambda name: "C:/tools/uvx.exe" if name == "uvx" else None,
    )


def test_homr_argv_construction_and_output_detection(tmp_path, monkeypatch):
    _patch_uvx(monkeypatch)
    seen: dict = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = list(argv)
        seen["kwargs"] = dict(kwargs)
        cwd = Path(kwargs["cwd"])
        assert (cwd / "image.png").exists()
        assert (cwd / "image.png").read_bytes() == b"sheet-png"
        (cwd / "image.musicxml").write_text("<score-partwise/>", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout="ok", stderr="")

    monkeypatch.setattr(omr_module.subprocess, "run", fake_run)
    source = tmp_path / "Σ page 1.png"
    source.write_bytes(b"sheet-png")
    out = tmp_path / "out" / "recognized_001.musicxml"

    result = recognize_page(
        source,
        out,
        page_number=None,
        page_label="1",
        dpi=144.0,
        timeout=12.0,
    )

    expected_argv = [
        "uvx",
        "--no-config",
        "--default-index",
        "https://pypi.org/simple",
        "--python",
        "3.12",
        "--from",
        "homr[cpu]",
        "homr",
        "image.png",
    ]
    assert seen["argv"] == expected_argv
    assert result.argv == expected_argv
    cwd = Path(seen["kwargs"]["cwd"])
    cwd.name.startswith("sheet2xml-")
    assert str(cwd).isascii()
    assert seen["kwargs"]["timeout"] == 12.0
    assert seen["kwargs"]["cwd"] != str(source.parent)
    assert out.read_text(encoding="utf-8") == "<score-partwise/>"
    assert result.image_name == "image.png"
    assert result.image_sha256 == hashlib.sha256(b"sheet-png").hexdigest()
    assert result.cwd == seen["kwargs"]["cwd"]


def test_recognize_page_pdf_renders_page_number(tmp_path, monkeypatch):
    _patch_uvx(monkeypatch)
    rendered: list[tuple] = []

    def fake_render(pdf_path, page_number, out_png, *, dpi):
        rendered.append((Path(pdf_path), page_number, Path(out_png), dpi))
        out_png.write_bytes(b"rendered-png")
        return out_png

    def fake_run(argv, **kwargs):
        cwd = Path(kwargs["cwd"])
        (cwd / "image.musicxml").write_text("<score-partwise/>", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(omr_module, "render_pdf_page", fake_render)
    monkeypatch.setattr(omr_module.subprocess, "run", fake_run)
    pdf = tmp_path / "score.pdf"
    pdf.write_bytes(b"%PDF")
    out = tmp_path / "out" / "recognized_002.musicxml"
    result = recognize_page(
        pdf, out, page_number=2, page_label="2", dpi=300.0, timeout=1800.0
    )
    assert rendered == [(pdf.resolve(), 2, rendered[0][2], 300.0)]
    assert rendered[0][2].name == "image.png"
    assert result.image_sha256 == hashlib.sha256(b"rendered-png").hexdigest()
    assert result.argv[-1] == "image.png"


def test_recognize_page_failure_includes_stderr_tail(tmp_path, monkeypatch):
    _patch_uvx(monkeypatch)
    stderr = "EARLY_START" + ("x" * 3000) + "STDERR_TAIL_MARKER"

    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr=stderr)

    monkeypatch.setattr(omr_module.subprocess, "run", fake_run)
    source = _write_image(tmp_path / "page.png")
    out = tmp_path / "recognized_001.musicxml"
    with pytest.raises(OMRError) as excinfo:
        recognize_page(source, out, page_label="1")
    message = str(excinfo.value)
    assert "homr failed on page 1 (exit 1)" in message
    assert "Command: " in message
    assert "STDERR_TAIL_MARKER" in message
    assert "EARLY_START" not in message
    assert not out.exists()


def test_recognize_page_timeout_error(tmp_path, monkeypatch):
    _patch_uvx(monkeypatch)
    timeout_stderr = ("y" * 3000) + "TIMEOUT_TAIL_MARKER"

    def fake_run(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, 5, stderr=timeout_stderr)

    monkeypatch.setattr(omr_module.subprocess, "run", fake_run)
    source = _write_image(tmp_path / "page.png")
    with pytest.raises(OMRError) as excinfo:
        recognize_page(source, tmp_path / "out.musicxml", page_label="1", timeout=5.0)
    message = str(excinfo.value)
    assert "timed out after 5s on page 1" in message
    assert "TIMEOUT_TAIL_MARKER" in message


def test_recognize_page_missing_xml_error(tmp_path, monkeypatch):
    _patch_uvx(monkeypatch)

    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stdout=("o" * 1500) + "STDOUT_TAIL", stderr="warn")

    monkeypatch.setattr(omr_module.subprocess, "run", fake_run)
    source = _write_image(tmp_path / "page.png")
    with pytest.raises(OMRError, match="produced no MusicXML"):
        recognize_page(source, tmp_path / "out.musicxml", page_label="1")


def test_resolve_homr_command_requires_uvx(monkeypatch):
    monkeypatch.setattr(omr_module.shutil, "which", lambda name: None)
    with pytest.raises(OMRError, match="uvx"):
        resolve_homr_command()


def test_homr_version_command(monkeypatch):
    _patch_uvx(monkeypatch)
    seen: dict = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = list(argv)
        return subprocess.CompletedProcess(argv, 0, stdout="1.0.0\n", stderr="")

    monkeypatch.setattr(omr_module.subprocess, "run", fake_run)
    assert homr_version() == "1.0.0"
    assert seen["argv"][:8] == [
        "uvx",
        "--no-config",
        "--default-index",
        "https://pypi.org/simple",
        "--python",
        "3.12",
        "--from",
        "homr[cpu]",
    ]
    assert seen["argv"][8:10] == ["python", "-c"]

    def fail_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="nope")

    monkeypatch.setattr(omr_module.subprocess, "run", fail_run)
    assert homr_version() is None


# ---------------------------------------------------------------------------
# PDF rasterization
# ---------------------------------------------------------------------------


def test_pdf_rendering_with_generated_minimal_pdf(tmp_path):
    pdf = tmp_path / "minimal.pdf"
    Image.new("RGB", (120, 80), "white").save(pdf, "PDF")
    assert pdf_page_count(pdf) == 1
    out_72 = tmp_path / "page_72.png"
    render_pdf_page(pdf, 1, out_72, dpi=72)
    assert out_72.exists()
    assert Image.open(out_72).size == (120, 80)
    out_144 = tmp_path / "page_144.png"
    render_pdf_page(pdf, 1, out_144, dpi=144)
    assert Image.open(out_144).size == (240, 160)


def test_pdf_page_out_of_range(tmp_path):
    pdf = tmp_path / "minimal.pdf"
    Image.new("RGB", (50, 50), "white").save(pdf, "PDF")
    with pytest.raises(ValueError, match="out of range"):
        render_pdf_page(pdf, 2, tmp_path / "page.png", dpi=72)


def test_missing_pdf_extra_names_install_command(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "pypdfium2":
            raise ImportError("missing pypdfium2")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError, match="uv sync --extra sheet"):
        raster_module._load_pdf_stack()


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


def test_validator_beat_sum_and_broken_tie_warnings(tmp_path):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0"><part-list>
<score-part id="P1"><part-name>Treble</part-name></score-part>
<score-part id="P2"><part-name>Bass</part-name></score-part></part-list>
<part id="P1">
  <measure number="1"><attributes><divisions>4</divisions><key><fifths>0</fifths></key>
    <time><beats>4</beats><beat-type>4</beat-type></time>
    <clef><sign>G</sign><line>2</line></clef></attributes>
    <note><pitch><step>C</step><octave>5</octave></pitch><duration>16</duration><type>whole</type></note>
  </measure>
  <measure number="2">
    <note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration><type>quarter</type></note>
  </measure>
  <measure number="3">
    <note><pitch><step>E</step><octave>5</octave></pitch><duration>16</duration><type>whole</type>
      <tie type="stop"/></note>
    <note><pitch><step>F</step><octave>5</octave></pitch><duration>16</duration><type>whole</type>
      <tie type="start"/></note>
  </measure>
</part>
<part id="P2">
  <measure number="1"><attributes><divisions>4</divisions><key><fifths>0</fifths></key>
    <time><beats>4</beats><beat-type>4</beat-type></time>
    <clef><sign>F</sign><line>4</line></clef></attributes>
    <note><pitch><step>C</step><octave>3</octave></pitch><duration>16</duration><type>whole</type></note>
  </measure>
  <measure number="2"><note><pitch><step>C</step><octave>3</octave></pitch><duration>16</duration><type>whole</type></note></measure>
  <measure number="3"><note><pitch><step>C</step><octave>3</octave></pitch><duration>16</duration><type>whole</type></note></measure>
</part></score-partwise>"""
    path = tmp_path / "page.musicxml"
    path.write_text(xml, encoding="utf-8")
    validator = MusicXMLValidator()
    warnings = validator.validate_page(path, 1)
    warnings.extend(validator.finish())
    assert any(
        w.startswith("beat-sum: page 1, measure 2, staff 1") for w in warnings
    )
    assert any(
        w.startswith("broken-tie: page 1, measure 3, staff 1")
        and "tie stop without start" in w
        for w in warnings
    )
    assert any(
        w.startswith("broken-tie: page 1, measure 3, staff 1")
        and "tie start without stop" in w
        for w in warnings
    )


def test_validator_octave_outlier_and_accidental_warnings(tmp_path):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0"><part-list>
<score-part id="P1"><part-name>Treble</part-name></score-part>
<score-part id="P2"><part-name>Bass</part-name></score-part></part-list>
<part id="P1">
  <measure number="1"><attributes><divisions>4</divisions><key><fifths>0</fifths></key>
    <time><beats>4</beats><beat-type>4</beat-type></time>
    <clef><sign>G</sign><line>2</line></clef></attributes>
    <note><pitch><step>C</step><octave>2</octave></pitch><duration>16</duration><type>whole</type></note>
  </measure>
  <measure number="2">
    <note><pitch><step>D</step><alter>1</alter><octave>5</octave></pitch><duration>8</duration><type>half</type>
      <accidental>sharp</accidental></note>
    <note><pitch><step>E</step><alter>0</alter><octave>5</octave></pitch><duration>8</duration><type>half</type>
      <accidental>flat</accidental></note>
  </measure>
</part>
<part id="P2">
  <measure number="1"><attributes><divisions>4</divisions><key><fifths>0</fifths></key>
    <time><beats>4</beats><beat-type>4</beat-type></time>
    <clef><sign>F</sign><line>4</line></clef></attributes>
    <note><pitch><step>C</step><octave>3</octave></pitch><duration>16</duration><type>whole</type></note>
  </measure>
  <measure number="2"><note><pitch><step>C</step><octave>6</octave></pitch><duration>16</duration><type>whole</type></note></measure>
</part></score-partwise>"""
    path = tmp_path / "page.musicxml"
    path.write_text(xml, encoding="utf-8")
    warnings = MusicXMLValidator().validate_page(path, 1)
    assert any(
        w.startswith("octave-outlier: page 1, measure 1, staff 1") for w in warnings
    )
    assert any(
        w.startswith("octave-outlier: page 1, measure 2, staff 2") for w in warnings
    )
    assert any(
        w.startswith("accidental: page 1, measure 2, staff 1")
        and "flat with alter 0" in w
        for w in warnings
    )


def test_page_xml_counts(tmp_path):
    path = tmp_path / "page.musicxml"
    path.write_text(_homr_musicxml(3), encoding="utf-8")
    counts = page_xml_counts(path)
    assert counts["measures"] == 3
    assert counts["note_count"] == 6
    assert counts["rest_count"] == 0


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def test_run_pipeline_single_page_outputs_and_report(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Song"
    piece.mkdir(parents=True)
    image = _write_image(piece / "Song.png", b"image-bytes")
    calls: list[dict] = []
    monkeypatch.setattr(
        sheet_pipeline,
        "recognize_page",
        _fake_recognize_factory([_homr_musicxml(2)], calls=calls),
    )
    monkeypatch.setattr(sheet_pipeline, "homr_version", lambda: "1.0.0")

    paths, title = Sheet2XmlPaths.from_target("Song")
    work_dir = piece / "Song"
    run_pipeline(paths, Config.load(), title=title)

    assert calls[0]["source"] == image.resolve()
    assert calls[0]["page_number"] is None
    assert calls[0]["dpi"] == 300.0
    assert calls[0]["timeout"] == 1800.0
    page_path = work_dir / "recognized_001.musicxml"
    merged = work_dir / "recognized.musicxml"
    assert page_path.exists()
    assert merged.exists()
    assert page_path.read_bytes() == merged.read_bytes()

    report = json.loads((work_dir / "sheet2xml.report.json").read_text(encoding="utf-8"))
    assert report["stage"] == "sheet2xml"
    assert report["status"] == "ok"
    assert report["source_type"] == "sheet-omr"
    assert report["parameters"]["title"] == "Song"
    assert report["parameters"]["title_source"] == "derived"
    assert report["parameters"]["dpi"] == 300.0
    assert report["parameters"]["timeout"] == 1800.0
    assert report["parameters"]["omr_backend"] == "homr"
    assert report["statistics"]["pages"] == 1
    assert report["statistics"]["merged_measures"] == 2
    assert report["statistics"]["merged_note_count"] == 4
    assert report["statistics"]["omr_backend"] == "homr"
    assert report["statistics"]["omr_version"] == "1.0.0"
    assert report["statistics"]["confidence"]["available"] is False
    assert "confidence" in report["statistics"]["confidence"]["note"].lower()
    details = report["statistics"]["page_details"]
    assert len(details) == 1
    assert details[0]["page"] == 1
    assert details[0]["measures"] == 2
    assert details[0]["note_count"] == 4
    assert details[0]["rest_count"] == 0
    assert details[0]["output_sha256"] == hashlib.sha256(page_path.read_bytes()).hexdigest()
    assert details[0]["input_page_image_sha256"] == hashlib.sha256(b"image-bytes").hexdigest()
    assert details[0]["argv"][-1] == "image.png"
    assert "homr" in details[0]["command_line"]
    assert report["external_tools"]["homr"]["version"] == "1.0.0"
    assert report["external_tools"]["homr"]["command"] == details[0]["argv"]
    assert report["inputs"][0]["path"] == str(image.resolve())
    assert report["inputs"][0]["role"] == "image"
    assert report["warnings"] == []
    names = {item["name"] for item in report["available_parameters"]}
    assert {"--title/-t", "--select", "--dpi", "--timeout", "--env-file"} <= names
    assert all("description" in item and "default" in item for item in report["available_parameters"])
    output_paths = {entry["path"] for entry in report["outputs"]}
    assert str(page_path.resolve()) in output_paths
    assert str(merged.resolve()) in output_paths
    assert all("sha256" in entry and "size" in entry for entry in report["outputs"])


def test_run_pipeline_multi_page_merge_renumbers_measures(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Multi"
    piece.mkdir(parents=True)
    _write_image(piece / "Multi 1.png", b"p1")
    _write_image(piece / "Multi 2.png", b"p2")
    monkeypatch.setattr(
        sheet_pipeline,
        "recognize_page",
        _fake_recognize_factory([_homr_musicxml(2, start_number=1), _homr_musicxml(2, start_number=1)]),
    )
    monkeypatch.setattr(sheet_pipeline, "homr_version", lambda: "1.0.0")

    paths, title = Sheet2XmlPaths.from_target("Multi")
    work_dir = piece / "Multi"
    run_pipeline(paths, Config.load(), title=title)

    page1 = work_dir / "recognized_001.musicxml"
    page2 = work_dir / "recognized_002.musicxml"
    merged = work_dir / "recognized.musicxml"
    assert page1.exists() and page2.exists() and merged.exists()
    import xml.etree.ElementTree as ET

    root = ET.fromstring(merged.read_text(encoding="utf-8"))
    treble_measures = root.find("part").findall("measure")
    assert [m.get("number") for m in treble_measures] == ["1", "2", "3", "4"]

    report = json.loads((work_dir / "sheet2xml.report.json").read_text(encoding="utf-8"))
    assert report["statistics"]["pages"] == 2
    assert report["statistics"]["merged_measures"] == 4
    assert report["statistics"]["merged_note_count"] == 8
    assert report["status"] == "ok"
    assert len(report["statistics"]["page_details"]) == 2
    assert report["warnings"] == []


def test_run_pipeline_staff_measure_mismatch_warning(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Mismatch"
    piece.mkdir(parents=True)
    _write_image(piece / "Mismatch.png")
    monkeypatch.setattr(
        sheet_pipeline,
        "recognize_page",
        _fake_recognize_factory([_two_part_musicxml(2, 1)]),
    )
    monkeypatch.setattr(sheet_pipeline, "homr_version", lambda: "1.0.0")
    paths, title = Sheet2XmlPaths.from_target("Mismatch")
    run_pipeline(paths, Config.load(), title=title)
    report = json.loads(
        (piece / "Mismatch" / "sheet2xml.report.json").read_text(encoding="utf-8")
    )
    assert report["status"] == "ok"
    assert any(
        "staff measure count mismatch" in warning
        and "page 1" in warning
        and "staff 1" in warning
        and "staff 2" in warning
        for warning in report["warnings"]
    )


def test_run_pipeline_includes_validator_warnings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Bad"
    piece.mkdir(parents=True)
    _write_image(piece / "Bad.png")
    bad_xml = _homr_musicxml(1).replace(
        "<duration>16</duration><voice>1</voice><type>whole</type><staff>1</staff>",
        "<duration>4</duration><voice>1</voice><type>quarter</type><staff>1</staff>",
        1,
    )
    monkeypatch.setattr(sheet_pipeline, "recognize_page", _fake_recognize_factory([bad_xml]))
    monkeypatch.setattr(sheet_pipeline, "homr_version", lambda: "1.0.0")
    paths, title = Sheet2XmlPaths.from_target("Bad")
    run_pipeline(paths, Config.load(), title=title)
    report = json.loads(
        (piece / "Bad" / "sheet2xml.report.json").read_text(encoding="utf-8")
    )
    assert report["status"] == "ok"
    assert any(
        warning.startswith("beat-sum: page 1, measure 1, staff 1")
        for warning in report["warnings"]
    )


def test_run_pipeline_pdf_pages_use_page_numbers(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "PdfSong"
    piece.mkdir(parents=True)
    pdf = piece / "PdfSong.pdf"
    Image.new("RGB", (60, 40), "white").save(
        pdf,
        "PDF",
        save_all=True,
        append_images=[Image.new("RGB", (60, 40), "white")],
    )
    calls: list[dict] = []
    monkeypatch.setattr(
        sheet_pipeline,
        "recognize_page",
        _fake_recognize_factory(
            {1: _homr_musicxml(1), 2: _homr_musicxml(1)}, calls=calls
        ),
    )
    monkeypatch.setattr(sheet_pipeline, "homr_version", lambda: "1.0.0")
    paths, title = Sheet2XmlPaths.from_target("PdfSong")
    run_pipeline(paths, Config.load(), title=title, dpi=150.0)
    assert [call["page_number"] for call in calls] == [1, 2]
    assert [call["dpi"] for call in calls] == [150.0, 150.0]
    work_dir = piece / "PdfSong"
    assert (work_dir / "recognized_001.musicxml").exists()
    assert (work_dir / "recognized_002.musicxml").exists()
    report = json.loads((work_dir / "sheet2xml.report.json").read_text(encoding="utf-8"))
    assert report["parameters"]["dpi"] == 150.0
    assert report["inputs"][0]["role"] == "pdf"
    assert report["statistics"]["pages"] == 2
    assert [d["source_page"] for d in report["statistics"]["page_details"]] == [1, 2]


def _snapshot(work_dir: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(work_dir)): path.read_bytes()
        for path in sorted(work_dir.rglob("*"))
        if path.is_file()
    }


def test_run_pipeline_failed_rerun_preserves_outputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Boom"
    piece.mkdir(parents=True)
    _write_image(piece / "Boom 1.png", b"p1")
    _write_image(piece / "Boom 2.png", b"p2")
    monkeypatch.setattr(
        sheet_pipeline,
        "recognize_page",
        _fake_recognize_factory([_homr_musicxml(1), _homr_musicxml(1)]),
    )
    monkeypatch.setattr(sheet_pipeline, "homr_version", lambda: "1.0.0")
    paths, title = Sheet2XmlPaths.from_target("Boom")
    work_dir = piece / "Boom"
    run_pipeline(paths, Config.load(), title=title)
    before = _snapshot(work_dir)

    primary_calls: list[int] = []

    def failing_recognize(source_path, out_musicxml, **kwargs):
        primary_calls.append(1)
        if len(primary_calls) == 1:
            Path(out_musicxml).write_text(_homr_musicxml(1), encoding="utf-8")
            return PageRunResult(
                output_path=Path(out_musicxml),
                argv=["uvx", "homr", "image.png"],
                cwd="C:/Temp/sheet2xml-test",
                image_name="image.png",
                image_sha256="0" * 64,
                elapsed_seconds=0.1,
            )
        raise OMRError("homr failed on page 2 (exit 1).\nstderr:\nboom tail")

    monkeypatch.setattr(sheet_pipeline, "recognize_page", failing_recognize)
    with pytest.raises(OMRError, match="boom tail"):
        run_pipeline(paths, Config.load(), title=title)
    after = _snapshot(work_dir)
    after.pop("sheet2xml.failed.report.json", None)
    assert after == before
    assert list(work_dir.glob("*.tmp*")) == []
    assert list(work_dir.glob(".*.tmp*")) == []
    failed = json.loads(
        (work_dir / "sheet2xml.failed.report.json").read_text(encoding="utf-8")
    )
    assert failed["status"] == "failed"
    assert failed["source_type"] == "sheet-omr"
    assert "boom tail" in failed["error"]
    assert (work_dir / "recognized.musicxml") in {
        Path(entry["path"]) for entry in failed["outputs"]
    }

    monkeypatch.setattr(
        sheet_pipeline,
        "recognize_page",
        _fake_recognize_factory([_homr_musicxml(1), _homr_musicxml(1)]),
    )
    run_pipeline(paths, Config.load(), title=title)
    assert not (work_dir / "sheet2xml.failed.report.json").exists()
    report = json.loads(
        (work_dir / "sheet2xml.report.json").read_text(encoding="utf-8")
    )
    assert report["status"] == "ok"


def test_run_pipeline_success_removes_stale_page_outputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Stale"
    piece.mkdir(parents=True)
    image1 = _write_image(piece / "Stale 1.png", b"1")
    image2 = _write_image(piece / "Stale 2.png", b"2")
    monkeypatch.setattr(
        sheet_pipeline,
        "recognize_page",
        _fake_recognize_factory([_homr_musicxml(1), _homr_musicxml(1)]),
    )
    monkeypatch.setattr(sheet_pipeline, "homr_version", lambda: "1.0.0")
    paths, title = Sheet2XmlPaths.from_target("Stale")
    work_dir = piece / "Stale"
    run_pipeline(paths, Config.load(), title=title)
    assert (work_dir / "recognized_002.musicxml").exists()

    single_paths = Sheet2XmlPaths(
        piece_dir=piece,
        work_dir=work_dir,
        source_files=[image1],
        source_kind="image",
        target_key="Stale",
    )
    monkeypatch.setattr(
        sheet_pipeline,
        "recognize_page",
        _fake_recognize_factory([_homr_musicxml(1)]),
    )
    run_pipeline(single_paths, Config.load(), title=title)
    assert (work_dir / "recognized_001.musicxml").exists()
    assert not (work_dir / "recognized_002.musicxml").exists()
    assert image2.exists()


def test_run_pipeline_no_sheet_files_raises(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Empty"
    piece.mkdir(parents=True)
    paths, title = Sheet2XmlPaths.from_target("Empty")
    with pytest.raises(FileNotFoundError, match="No sheet images or PDF files found"):
        run_pipeline(paths, Config.load(), title=title)


def test_run_pipeline_refuses_output_overwriting_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Conflict"
    work_dir = piece / "target"
    work_dir.mkdir(parents=True)
    source = _write_image(work_dir / "recognized.musicxml")
    paths = Sheet2XmlPaths(
        piece_dir=piece,
        work_dir=work_dir,
        source_files=[source],
        source_kind="image",
        target_key="target",
    )
    with pytest.raises(ValueError, match="Refusing to overwrite input"):
        run_pipeline(paths, Config.load(), title="Conflict")


def test_main_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "CliSong"
    piece.mkdir(parents=True)
    _write_image(piece / "CliSong.png")
    monkeypatch.setattr(
        sheet_pipeline, "recognize_page", _fake_recognize_factory([_homr_musicxml(1)])
    )
    monkeypatch.setattr(sheet_pipeline, "homr_version", lambda: "1.0.0")
    exit_code = main(["CliSong"])
    assert exit_code == 0
    assert (piece / "CliSong" / "recognized.musicxml").exists()
    assert (piece / "CliSong" / "sheet2xml.report.json").exists()

from __future__ import annotations

import json
import time
from pathlib import Path

from music21 import converter

from pianocore.config import Config
from pianocore.console import log
from pianocore.fs import (
    file_record,
    outputs_records,
    refuse_output_overwriting_inputs,
    remove_file_strict,
    remove_path,
    replace_directory,
    replace_file,
    sha256_file,
    temp_output_path,
)
from pianocore.lilypond import translate_all_chunks
from pianocore.musicxml import chunk_musicxml, load_grand_staff
from pianocore.report import build_report, param_help, write_report

from xml2ly.models import MUSICXML_EXTENSIONS, Xml2LyPaths, find_input_musicxml_files

STAGE_NAME = "xml2ly"

AVAILABLE_PARAMETERS = [
    {
        "name": "--title/-t",
        "default": None,
        "description": "Song title override (default: opaque target name, e.g. target directory name).",
        "group": "target",
    },
    {
        "name": "--select",
        "default": None,
        "description": "Target name, stem, or 1-based index when a piece has multiple MusicXML inputs.",
        "group": "target",
    },
    {
        "name": "--chunk-seconds",
        "default": 20.0,
        "description": "Target duration in seconds per MusicXML chunk.",
        "group": "chunking",
    },
    {
        "name": "--env-file",
        "default": None,
        "description": "Path to a .env file (default: .env discovered from the working directory).",
        "group": "environment",
    },
]


def _load_musicxml_parts(path: Path):
    """Load treble/bass parts and measure count from a MusicXML file.

    Mirrors the midi2xml structuring parse path (music21's direct parse of
    MuseScore output yields the two split parts) and falls back to
    load_grand_staff for single multi-staff part sources that music21 does not
    split itself.
    """
    score = None
    try:
        score = converter.parse(str(path))
    except Exception:
        score = None
    if score is not None:
        parts = list(score.parts)
        if len(parts) == 2:
            treble, bass = parts[0], parts[1]
            measure_count = max(
                len(list(treble.getElementsByClass("Measure"))),
                len(list(bass.getElementsByClass("Measure"))),
            )
            return treble, bass, measure_count
        if len(parts) > 2:
            raise ValueError(
                f"MusicXML has {len(parts)} parts/staves; xml2ly supports a piano "
                "grand staff with two staves only (extra staves are not supported): "
                f"{path}"
            )
    return load_grand_staff(path)


def detect_input_source_type(musicxml_path: Path) -> str:
    """Source type from a sibling stage report whose recorded output hash matches this file."""
    try:
        digest = sha256_file(musicxml_path)
    except OSError:
        return "unknown"
    parent = musicxml_path.parent
    for report_path in sorted(parent.glob("*.report.json")):
        if report_path.name.endswith(".failed.report.json"):
            continue
        try:
            payload = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        if payload.get("status") not in {"ok", "success"}:
            continue
        outputs = payload.get("outputs")
        if not isinstance(outputs, list):
            continue
        matched = False
        for entry in outputs:
            if not isinstance(entry, dict):
                continue
            if entry.get("sha256") != digest:
                continue
            entry_path = entry.get("path")
            if isinstance(entry_path, str) and Path(entry_path).name != musicxml_path.name:
                continue
            matched = True
            break
        if not matched:
            continue
        source_type = payload.get("source_type")
        if isinstance(source_type, str) and source_type:
            return source_type
    return "unknown"


def _resolve_source_musicxml(paths: Xml2LyPaths) -> Path:
    source = paths.source_musicxml
    if source is not None and source.exists():
        return source
    files = find_input_musicxml_files(paths.piece_dir)
    if len(files) > 1:
        names = ", ".join(f.name for f in files)
        raise ValueError(
            f"Multiple MusicXML files found in {paths.piece_dir}: {names}. "
            "Select one with --select or pass the exact MusicXML file."
        )
    if not files:
        raise FileNotFoundError(
            f"No MusicXML file found in {paths.piece_dir}. "
            f"Put a MusicXML file ({', '.join(sorted(MUSICXML_EXTENSIONS))}) there, "
            "or pass its path."
        )
    paths.source_musicxml = files[0].resolve()
    return paths.source_musicxml


def _artifact_paths(paths: Xml2LyPaths) -> list[Path]:
    return [
        paths.output_path,
        paths.chunks_dir,
        paths.lilypond_chunks_dir,
    ]


def run_pipeline(
    paths: Xml2LyPaths,
    config: Config,
    *,
    title: str = "",
    select: str | int | None = None,
    title_source: str = "derived",
) -> Xml2LyPaths:
    """Run the xml2ly stage: MusicXML -> chunks -> LilyPond score."""
    started = time.perf_counter()
    song_title = title or paths.work_dir.name
    inputs: list[dict] = []
    external_tools: dict = {}
    source_type = "unknown"
    parameters: dict = {
        "title": song_title,
        "title_source": title_source,
        "select": select,
        "chunk_seconds": config.chunk_seconds,
        "env_file": str(config.env_file) if config.env_file else None,
    }

    temp_chunks_dir: Path | None = None
    temp_lilypond_chunks_dir: Path | None = None
    temp_ly: Path | None = None

    try:
        source_musicxml = _resolve_source_musicxml(paths)
        inputs.append(file_record(source_musicxml, role="musicxml"))
        source_type = detect_input_source_type(source_musicxml)

        planned_outputs = [
            paths.output_path,
            paths.chunks_dir,
            paths.lilypond_chunks_dir,
            paths.report_path,
            paths.failed_report_path,
        ]
        refuse_output_overwriting_inputs([source_musicxml], planned_outputs)

        paths.work_dir.mkdir(parents=True, exist_ok=True)

        treble, bass, measure_count = _load_musicxml_parts(source_musicxml)
        log(f"Chunking MusicXML ({measure_count} measures)...")
        temp_chunks_dir = temp_output_path(paths.chunks_dir, suffix="")
        chunks = chunk_musicxml(
            treble,
            bass,
            temp_chunks_dir,
            chunk_seconds=config.chunk_seconds,
        )
        log(f"  -> {paths.chunks_dir} ({len(chunks)} chunk(s))")

        log(f"Translating {len(chunks)} chunk(s) to LilyPond...")
        temp_lilypond_chunks_dir = temp_output_path(paths.lilypond_chunks_dir, suffix="")
        temp_lilypond_chunks_dir.mkdir(parents=True, exist_ok=True)
        temp_ly = temp_output_path(paths.output_path, suffix=".ly")
        translate_all_chunks(
            chunks,
            config,
            temp_lilypond_chunks_dir,
            temp_ly,
            title=song_title,
        )
        log(f"  -> {paths.output_path}")

        # All new artifacts are built; swap them over the previous good outputs now.
        assert temp_chunks_dir is not None
        replace_directory(temp_chunks_dir, paths.chunks_dir)
        temp_chunks_dir = None
        assert temp_lilypond_chunks_dir is not None
        replace_directory(temp_lilypond_chunks_dir, paths.lilypond_chunks_dir)
        temp_lilypond_chunks_dir = None
        assert temp_ly is not None
        replace_file(temp_ly, paths.output_path)
        temp_ly = None

        try:
            import music21

            external_tools["music21"] = {"version": music21.__version__}
        except Exception:
            external_tools["music21"] = {"version": None}

        outputs = outputs_records(
            [paths.output_path, paths.chunks_dir, paths.lilypond_chunks_dir]
        )
        statistics = {
            "measures": measure_count,
            "chunks": len(chunks),
            "output_lilypond": str(paths.output_path.resolve()),
        }
        report = build_report(
            STAGE_NAME,
            inputs=inputs,
            outputs=outputs,
            parameters=parameters,
            available_parameters=param_help(AVAILABLE_PARAMETERS),
            runtime_seconds=time.perf_counter() - started,
            external_tools=external_tools,
            statistics=statistics,
            source_type=source_type,
        )
        remove_file_strict(paths.failed_report_path)
        write_report(paths.report_path, report)
        return paths
    except BaseException as exc:
        try:
            if paths.work_dir.exists():
                report = build_report(
                    STAGE_NAME,
                    inputs=inputs,
                    outputs=outputs_records(_artifact_paths(paths)),
                    parameters=parameters,
                    available_parameters=param_help(AVAILABLE_PARAMETERS),
                    runtime_seconds=time.perf_counter() - started,
                    external_tools=external_tools,
                    statistics={},
                    status="failed",
                    error=str(exc),
                    source_type=source_type,
                )
                write_report(paths.failed_report_path, report)
        except Exception:
            pass
        raise
    finally:
        for temp in (temp_chunks_dir, temp_lilypond_chunks_dir, temp_ly):
            if temp is not None:
                remove_path(temp)

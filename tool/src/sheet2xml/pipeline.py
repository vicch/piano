from __future__ import annotations

import copy
import shutil
import time
from pathlib import Path

from music21 import stream

from pianocore.config import Config
from pianocore.console import log
from pianocore.fs import (
    file_record,
    outputs_records,
    refuse_output_overwriting_inputs,
    remove_file_strict,
    remove_path,
    replace_file,
    sha256_file,
    temp_output_path,
)
from pianocore.musicxml import load_grand_staff, merge_grand_staff_parts
from pianocore.report import build_report, param_help, write_report
from pianocore.tools import format_command

from sheet2xml.models import (
    SHEET_EXTENSIONS,
    Sheet2XmlPaths,
    sheet_candidates,
)
from sheet2xml.midi import derive_midi_from_musicxml
from sheet2xml.omr import (
    HOMR_VERIFIED_DATE,
    HOMR_VERIFIED_VERSION,
    homr_version,
    recognize_page,
)
from sheet2xml.raster import pdf_page_count, render_pdf_page
from sheet2xml.validate import MusicXMLValidator, page_xml_counts

STAGE_NAME = "sheet2xml"
SOURCE_TYPE = "sheet-omr"

AVAILABLE_PARAMETERS = [
    {
        "name": "--title/-t",
        "default": None,
        "description": "Song title override (default: opaque target name, e.g. PDF/page-set stem or reused target directory name).",
        "group": "target",
    },
    {
        "name": "--select",
        "default": None,
        "description": "Target name, stem, or 1-based index when a piece has multiple PDFs or page sets.",
        "group": "target",
    },
    {
        "name": "--dpi",
        "default": 300.0,
        "description": "PDF rasterization resolution in DPI (images are passed as-is).",
        "group": "rasterization",
    },
    {
        "name": "--prep",
        "default": False,
        "description": "Run light scan prep (deskew, illumination flatten, isolated-noise removal; needs the sheet extra).",
        "group": "prep",
    },
    {
        "name": "--max-skew",
        "default": 3.0,
        "description": "Trust deskew estimates up to this many degrees (only with --prep).",
        "group": "prep",
    },
    {
        "name": "--timeout",
        "default": 1800.0,
        "description": "Per-page OMR timeout in seconds.",
        "group": "omr",
    },
    {
        "name": "--midi",
        "default": False,
        "description": "Derive a plain quantized two-track recognized.mid (RH/LH) from merged recognized.musicxml.",
        "group": "derived",
    },
    {
        "name": "--env-file",
        "default": None,
        "description": "Path to a .env file (default: .env discovered from the working directory).",
        "group": "environment",
    },
]


def _resolve_source_files(paths: Sheet2XmlPaths) -> list[Path]:
    if paths.source_files and all(path.exists() for path in paths.source_files):
        return paths.source_files
    candidates = sheet_candidates(paths.piece_dir)
    if len(candidates) > 1:
        labels = ", ".join(candidate.label for candidate in candidates)
        raise ValueError(
            f"Multiple sheet targets found in {paths.piece_dir}: {labels}. "
            "Select one with --select or pass the exact PDF/image file."
        )
    if not candidates:
        raise FileNotFoundError(
            f"No sheet images or PDF files found in {paths.piece_dir}. "
            f"Put a PDF or image ({', '.join(sorted(SHEET_EXTENSIONS))}) there, "
            "or pass its path."
        )
    selected = candidates[0]
    paths.source_files = [file.resolve() for file in selected.files]
    paths.source_kind = (
        "pdf" if selected.files[0].suffix.lower() == ".pdf" else "image"
    )
    return paths.source_files


def _page_sources(paths: Sheet2XmlPaths) -> list[tuple[Path, int | None]]:
    if paths.source_kind == "pdf":
        pdf = paths.source_files[0]
        count = pdf_page_count(pdf)
        if count < 1:
            raise ValueError(f"PDF has no pages: {pdf}")
        return [(pdf, page_number) for page_number in range(1, count + 1)]
    if paths.source_kind == "image":
        return [(image, None) for image in paths.source_files]
    raise FileNotFoundError(
        f"No sheet images or PDF files found in {paths.piece_dir}. "
        f"Put a PDF or image ({', '.join(sorted(SHEET_EXTENSIONS))}) there, "
        "or pass its path."
    )


def _existing_page_paths(paths: Sheet2XmlPaths) -> list[Path]:
    return sorted(paths.work_dir.glob("recognized_*.musicxml"))


def _failed_artifact_paths(paths: Sheet2XmlPaths) -> list[Path]:
    return [
        *_existing_page_paths(paths),
        paths.musicxml_path,
        paths.midi_path,
        *sorted(paths.work_dir.glob("prepped_*.png")),
    ]


def _merge_pages(
    page_paths: list[Path],
    merged_path: Path,
    warnings: list[str],
) -> int:
    parts: list[tuple] = []
    first_counts: tuple[int, int] = (0, 0)
    for page_index, page_path in enumerate(page_paths, start=1):
        treble, bass, _ = load_grand_staff(page_path)
        treble_measures = len(list(treble.getElementsByClass("Measure")))
        bass_measures = len(list(bass.getElementsByClass("Measure")))
        if page_index == 1:
            first_counts = (treble_measures, bass_measures)
        if treble_measures != bass_measures:
            warnings.append(
                f"staff measure count mismatch: page {page_index}, staff 1 has "
                f"{treble_measures} measure(s), staff 2 has {bass_measures} measure(s)"
            )
        parts.append((treble, bass))

    if len(page_paths) == 1:
        shutil.copyfile(page_paths[0], merged_path)
        return max(first_counts)

    merged_treble, merged_bass, measure_count = merge_grand_staff_parts(parts)
    score = stream.Score()
    score.append(copy.deepcopy(merged_treble))
    score.append(copy.deepcopy(merged_bass))
    score.write("musicxml", fp=str(merged_path), makeNotation=False)
    return measure_count


def _page_label(source: Path, page_number: int | None) -> str:
    if page_number is not None:
        return f"{source.name} page {page_number}"
    return source.name


def run_pipeline(
    paths: Sheet2XmlPaths,
    config: Config,
    *,
    title: str = "",
    select: str | int | None = None,
    title_source: str = "derived",
    dpi: float = 300.0,
    timeout: float = 1800.0,
    prep: bool = False,
    max_skew: float = 3.0,
    derive_midi: bool = False,
) -> Sheet2XmlPaths:
    """Run the sheet2xml stage: PDF/images -> (prep) -> homr OMR -> MusicXML."""
    started = time.perf_counter()
    song_title = title or paths.work_dir.name
    inputs: list[dict] = []
    external_tools: dict = {}
    warnings: list[str] = []
    page_details: list[dict] = []
    page_count = 0
    parameters: dict = {
        "title": song_title,
        "title_source": title_source,
        "select": select,
        "dpi": dpi,
        "timeout": timeout,
        "prep": prep,
        "max_skew": max_skew,
        "midi": derive_midi,
        "env_file": str(config.env_file) if config.env_file else None,
        "omr_backend": "homr",
    }

    temp_page_paths: list[Path | None] = []
    temp_prepped_paths: list[Path | None] = []
    temp_merged: Path | None = None
    temp_midi: Path | None = None
    derived_midi_info: dict | None = None

    try:
        if max_skew <= 0:
            raise ValueError("--max-skew must be positive")
        source_files = _resolve_source_files(paths)
        for source in source_files:
            role = "pdf" if source.suffix.lower() == ".pdf" else "image"
            inputs.append(file_record(source, role=role))

        page_sources = _page_sources(paths)
        page_count = len(page_sources)
        page_paths = paths.page_musicxml_paths(page_count)
        prepped_paths = paths.prepped_page_paths(page_count) if prep else []
        planned_outputs = [
            *page_paths,
            paths.musicxml_path,
            paths.midi_path,
            *prepped_paths,
            paths.report_path,
            paths.failed_report_path,
        ]
        refuse_output_overwriting_inputs(source_files, planned_outputs)

        paths.work_dir.mkdir(parents=True, exist_ok=True)
        temp_page_paths = [
            temp_output_path(page_path, suffix=".musicxml") for page_path in page_paths
        ]
        if prep:
            temp_prepped_paths = [
                temp_output_path(prepped_path, suffix=".png")
                for prepped_path in prepped_paths
            ]

        prep_mod = None
        if prep:
            from sheet2xml import prep as prep_mod

        log(
            f"Recognizing {page_count} page(s) with homr"
            + (" (prep enabled)..." if prep else "...")
        )
        validator = MusicXMLValidator()
        for index, ((source, page_number), page_path, temp_path) in enumerate(
            zip(page_sources, page_paths, temp_page_paths), start=1
        ):
            label = f"{index}/{page_count}" if page_count > 1 else "1"
            log(f"  Page {label}: {_page_label(source, page_number)}...")
            assert temp_path is not None
            prep_info = None
            prepared_image = None
            if prep:
                assert prep_mod is not None
                raw_temp: Path | None = None
                try:
                    if source.suffix.lower() == ".pdf":
                        raw_temp = temp_output_path(page_path, suffix=".raw.png")
                        render_pdf_page(
                            source, page_number, raw_temp, dpi=dpi
                        )
                        raw_input = raw_temp
                    else:
                        raw_input = source
                    temp_prepped = temp_prepped_paths[index - 1]
                    assert temp_prepped is not None
                    prep_info = prep_mod.preprocess_page(
                        raw_input, temp_prepped, max_skew=max_skew
                    )
                    prep_info["prepped_path"] = str(prepped_paths[index - 1].resolve())
                    prep_info["prepped_sha256"] = sha256_file(temp_prepped)
                    prep_info["prepped_size"] = temp_prepped.stat().st_size
                    prepared_image = temp_prepped
                finally:
                    if raw_temp is not None:
                        remove_path(raw_temp)
            run = recognize_page(
                source,
                temp_path,
                page_number=page_number,
                page_label=label,
                dpi=dpi,
                timeout=timeout,
                prepared_image=prepared_image,
            )
            counts = page_xml_counts(temp_path)
            warnings.extend(validator.validate_page(temp_path, index))
            page_details.append(
                {
                    "page": index,
                    "source_path": str(source.resolve()),
                    "source_page": page_number,
                    "input_page_image_sha256": run.image_sha256,
                    "output_path": str(page_path.resolve()),
                    "output_sha256": sha256_file(temp_path),
                    "output_size": temp_path.stat().st_size,
                    "elapsed_seconds": round(run.elapsed_seconds, 3),
                    "measures": counts["measures"],
                    "note_count": counts["note_count"],
                    "rest_count": counts["rest_count"],
                    "prep": prep_info,
                    "argv": list(run.argv),
                    "command_line": format_command(run.argv),
                }
            )
            log(
                f"    -> {page_path.name} ({counts['measures']} measures, "
                f"{counts['note_count']} notes)"
            )
        warnings.extend(validator.finish())

        log(
            f"Merging {page_count} page(s) into {paths.musicxml_path.name}..."
            if page_count > 1
            else f"Writing {paths.musicxml_path.name}..."
        )
        temp_merged = temp_output_path(paths.musicxml_path, suffix=".musicxml")
        merged_measure_count = _merge_pages(
            [path for path in temp_page_paths if path is not None],
            temp_merged,
            warnings,
        )
        merged_notes = sum(detail["note_count"] for detail in page_details)
        merged_rests = sum(detail["rest_count"] for detail in page_details)
        log(
            f"  -> {paths.musicxml_path} ({page_count} page(s), "
            f"{merged_measure_count} measures, {merged_notes} notes)"
        )

        derived_midi_info = {"requested": bool(derive_midi), "produced": False}
        if derive_midi:
            log("Deriving plain quantized two-track MIDI (recognized.mid)...")
            temp_midi = temp_output_path(paths.midi_path, suffix=".mid")
            derived_midi_info = derive_midi_from_musicxml(temp_merged, temp_midi)
            derived_midi_info["requested"] = True
            derived_midi_info["produced"] = True
            derived_midi_info["source_musicxml"] = str(paths.musicxml_path.resolve())
            derived_midi_info["source_musicxml_sha256"] = sha256_file(temp_merged)
            derived_midi_info["output_path"] = str(paths.midi_path.resolve())
            derived_midi_info["output_sha256"] = sha256_file(temp_midi)
            derived_midi_info["output_size"] = temp_midi.stat().st_size
            log(
                f"  -> {paths.midi_path} (RH {derived_midi_info['rh_notes']} notes, "
                f"LH {derived_midi_info['lh_notes']} notes, "
                f"{derived_midi_info['ties_merged']} tie merge(s))"
            )

        omr_version = homr_version()
        first_argv = page_details[0]["argv"] if page_details else []
        external_tools["homr"] = {
            "backend": "homr",
            "binary": "uvx",
            "version": omr_version,
            "verified_version": HOMR_VERIFIED_VERSION,
            "verified_date": HOMR_VERIFIED_DATE,
            "command": first_argv,
            "command_line": format_command(first_argv) if first_argv else None,
        }

        # All new artifacts are built; swap them over the previous good outputs now.
        for index, (temp_path, page_path) in enumerate(
            zip(temp_page_paths, page_paths)
        ):
            assert temp_path is not None
            replace_file(temp_path, page_path)
            temp_page_paths[index] = None
        for stale in _existing_page_paths(paths):
            if stale.resolve() not in {path.resolve() for path in page_paths}:
                remove_file_strict(stale)
        assert temp_merged is not None
        replace_file(temp_merged, paths.musicxml_path)
        temp_merged = None
        if prep:
            for index, (temp_path, prepped_path) in enumerate(
                zip(temp_prepped_paths, prepped_paths)
            ):
                assert temp_path is not None
                replace_file(temp_path, prepped_path)
                temp_prepped_paths[index] = None
            for stale_prepped in sorted(paths.work_dir.glob("prepped_*.png")):
                if stale_prepped.resolve() not in {
                    path.resolve() for path in prepped_paths
                }:
                    remove_file_strict(stale_prepped)
        else:
            for stale_prepped in sorted(paths.work_dir.glob("prepped_*.png")):
                remove_file_strict(stale_prepped)
        if derive_midi:
            assert temp_midi is not None
            replace_file(temp_midi, paths.midi_path)
            temp_midi = None
        else:
            remove_file_strict(paths.midi_path)

        output_paths = [
            *page_paths,
            paths.musicxml_path,
            *prepped_paths,
        ]
        if derive_midi:
            output_paths.append(paths.midi_path)
        outputs = outputs_records(output_paths)
        statistics = {
            "pages": page_count,
            "measures": merged_measure_count,
            "note_count": merged_notes,
            "rest_count": merged_rests,
            "merged_measures": merged_measure_count,
            "merged_note_count": merged_notes,
            "merged_rest_count": merged_rests,
            "page_details": page_details,
            "prep": {"enabled": bool(prep), "max_skew": max_skew},
            "derived_midi": derived_midi_info,
            "omr_backend": "homr",
            "omr_version": omr_version,
            "confidence": {
                "available": False,
                "note": (
                    "homr's supported CLI exposes no confidence score/output; "
                    "no confidence data is reported and homr was not modified."
                ),
            },
            "output_musicxml": str(paths.musicxml_path.resolve()),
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
            warnings=warnings,
            source_type=SOURCE_TYPE,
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
                    outputs=outputs_records(_failed_artifact_paths(paths)),
                    parameters=parameters,
                    available_parameters=param_help(AVAILABLE_PARAMETERS),
                    runtime_seconds=time.perf_counter() - started,
                    external_tools=external_tools,
                    statistics={
                        "pages": page_count,
                        "page_details": page_details,
                    },
                    status="failed",
                    error=str(exc),
                    warnings=warnings,
                    source_type=SOURCE_TYPE,
                )
                write_report(paths.failed_report_path, report)
        except Exception:
            pass
        raise
    finally:
        for temp in temp_page_paths:
            if temp is not None:
                remove_path(temp)
        for temp in temp_prepped_paths:
            if temp is not None:
                remove_path(temp)
        if temp_merged is not None:
            remove_path(temp_merged)
        if temp_midi is not None:
            remove_path(temp_midi)

from __future__ import annotations

import os
import time
from pathlib import Path

from pianocore.config import Config
from pianocore.console import log
from pianocore.fs import (
    file_record,
    outputs_records,
    refuse_output_overwriting_inputs,
    remove_path,
    temp_output_path,
)
from pianocore.lilypond import translate_all_chunks
from pianocore.musicxml import chunk_musicxml
from pianocore.report import build_report, param_help, write_report
from pianocore.tools import command_version

from midi2ly.clean import clean_midi
from midi2ly.models import MIDI_EXTENSIONS, MidiPaths, find_input_midi_files
from midi2ly.structure import midi_to_musicxml, resolve_midi_ops_file, resolve_mscore_binary

STAGE_NAME = "midi2ly"
AUDIO2MIDI_REPORT_FILENAME = "audio2midi.report.json"

AVAILABLE_PARAMETERS = [
    {
        "name": "--title/-t",
        "default": None,
        "description": "Song title override (default: opaque target name, e.g. MIDI file stem).",
        "group": "target",
    },
    {
        "name": "--select",
        "default": None,
        "description": "Target name, stem, or 1-based index when a piece has multiple MIDI inputs.",
        "group": "target",
    },
    {
        "name": "--clean/--no-clean",
        "default": "auto (on if audio2midi.report.json sits beside input; off otherwise)",
        "description": "Run MIDI cleaning before structuring.",
        "group": "cleaning",
    },
    {
        "name": "--merge-gap-ms",
        "default": 30.0,
        "description": "Merge same-pitch notes separated by a gap under this threshold (also merges overlaps).",
        "group": "cleaning",
    },
    {
        "name": "--min-note-ms",
        "default": 30.0,
        "description": "Drop notes shorter than this after cleaning.",
        "group": "cleaning",
    },
    {
        "name": "--chunk-seconds",
        "default": 20.0,
        "description": "Target duration in seconds per MusicXML chunk.",
        "group": "structuring",
    },
    {
        "name": "--midi-measures-2x-less",
        "default": True,
        "description": "Treat MuseScore's detected beat as half its value when structuring MIDI.",
        "group": "structuring",
    },
    {
        "name": "--midi-ops",
        "default": None,
        "description": "MuseScore MIDI import operations file passed via -M (MSCORE_MIDI_OPS env overrides).",
        "group": "structuring",
    },
    {
        "name": "--env-file",
        "default": None,
        "description": "Path to a .env file (default: .env discovered from the working directory).",
        "group": "environment",
    },
]


def cleaning_decision(source_midi: Path, clean_flag: bool | None) -> tuple[bool, str, bool]:
    has_report = (source_midi.parent / AUDIO2MIDI_REPORT_FILENAME).is_file()
    if clean_flag is True:
        return True, "flag: --clean", has_report
    if clean_flag is False:
        return False, "flag: --no-clean", has_report
    if has_report:
        return (
            True,
            f"auto: {AUDIO2MIDI_REPORT_FILENAME} found next to input",
            has_report,
        )
    return (
        False,
        f"auto: no {AUDIO2MIDI_REPORT_FILENAME} next to input",
        has_report,
    )


def _resolve_source_midi(paths: MidiPaths) -> Path:
    source_midi = paths.source_midi
    if source_midi is not None and source_midi.exists():
        return source_midi
    midis = find_input_midi_files(paths.piece_dir)
    if len(midis) > 1:
        names = ", ".join(m.name for m in midis)
        raise ValueError(
            f"Multiple MIDI files found in {paths.piece_dir}: {names}. "
            "Select one with --select or pass the exact MIDI file."
        )
    if not midis:
        raise FileNotFoundError(
            f"No MIDI file found in {paths.piece_dir}. "
            f"Put a MIDI file ({', '.join(sorted(MIDI_EXTENSIONS))}) there, or pass its path."
        )
    paths.source_midi = midis[0].resolve()
    return paths.source_midi


def run_pipeline(
    paths: MidiPaths,
    config: Config,
    *,
    title: str = "",
    clean: bool | None = None,
    merge_gap_ms: float = 30.0,
    min_note_ms: float = 30.0,
) -> MidiPaths:
    """Run the midi2ly stage: MIDI -> (clean) -> MuseScore -> chunks -> LilyPond."""
    started = time.perf_counter()
    song_title = title or paths.work_dir.name
    inputs: list[dict] = []
    external_tools: dict = {}
    cleaning_info: dict = {}
    parameters: dict = {
        "title": song_title,
        "clean_flag": clean,
        "clean": None,
        "merge_gap_ms": merge_gap_ms,
        "min_note_ms": min_note_ms,
        "chunk_seconds": config.chunk_seconds,
        "midi_measures_2x_less": config.midi_measures_2x_less,
        "midi_ops_file": str(config.midi_ops_file) if config.midi_ops_file else None,
        "mscore_bin": config.mscore_bin,
        "env_file": str(config.env_file) if config.env_file else None,
    }

    try:
        source_midi = _resolve_source_midi(paths)
        inputs.append(file_record(source_midi, role="midi"))

        planned_outputs = [
            paths.output_path,
            paths.musicxml_path,
            paths.chunks_dir,
            paths.lilypond_chunks_dir,
            paths.cleaned_midi_path,
            paths.report_path,
        ]
        refuse_output_overwriting_inputs([source_midi], planned_outputs)

        paths.work_dir.mkdir(parents=True, exist_ok=True)
        remove_path(paths.output_path)
        remove_path(paths.musicxml_path)
        remove_path(paths.chunks_dir)
        remove_path(paths.lilypond_chunks_dir)
        remove_path(paths.cleaned_midi_path)
        remove_path(paths.report_path)

        clean_ran, clean_reason, auto_report = cleaning_decision(source_midi, clean)
        parameters["clean"] = clean_ran
        cleaning_info = {
            "ran": clean_ran,
            "reason": clean_reason,
            "auto_detected_audio2midi_report": auto_report,
            "stats": None,
        }

        structure_input = source_midi
        if clean_ran:
            log(
                "Cleaning MIDI (piano selection, merge, short-note drop, "
                "controller preservation)..."
            )
            stats = clean_midi(
                source_midi,
                paths.cleaned_midi_path,
                merge_gap_ms=merge_gap_ms,
                min_note_ms=min_note_ms,
            )
            cleaning_info["stats"] = stats
            structure_input = paths.cleaned_midi_path
            log(
                f"  -> {paths.cleaned_midi_path} "
                f"({stats['raw_notes']} raw notes, {stats['selected_notes']} selected, "
                f"{stats['clean_notes']} kept, {stats['merges']} merge(s), "
                f"{stats['dropped_short_notes']} short dropped, "
                f"{stats['unclosed_notes_closed']} unclosed closed)"
            )
        else:
            log(f"Cleaning skipped ({clean_reason}).")

        log("Structuring MIDI -> MusicXML (MuseScore)...")
        mscore_ops = resolve_midi_ops_file(
            config.midi_ops_file,
            measures_2x_less=config.midi_measures_2x_less,
        )
        temp_musicxml = temp_output_path(paths.musicxml_path, suffix=".musicxml")
        try:
            result = midi_to_musicxml(
                structure_input,
                temp_musicxml,
                mscore_bin=config.mscore_bin,
                midi_ops_file=mscore_ops,
            )
            os.replace(temp_musicxml, paths.musicxml_path)
        finally:
            remove_path(temp_musicxml)
        chunks = chunk_musicxml(
            result.treble,
            result.bass,
            paths.chunks_dir,
            chunk_seconds=config.chunk_seconds,
        )
        log(
            f"  -> {paths.musicxml_path} "
            f"({result.measure_count} measures, {len(chunks)} chunk(s))"
        )

        log(f"Translating {len(chunks)} chunk(s) to LilyPond...")
        temp_ly = temp_output_path(paths.output_path, suffix=".ly")
        try:
            translate_all_chunks(
                chunks,
                config,
                paths.lilypond_chunks_dir,
                temp_ly,
                title=song_title,
            )
            os.replace(temp_ly, paths.output_path)
        finally:
            remove_path(temp_ly)
        log(f"  -> {paths.output_path}")

        try:
            mscore_binary = resolve_mscore_binary(config.mscore_bin)
            mscore_version = command_version([str(mscore_binary), "--version"])
            external_tools["musescore"] = {
                "binary": str(mscore_binary),
                "version": mscore_version,
            }
        except Exception:
            external_tools["musescore"] = {
                "binary": config.mscore_bin,
                "version": None,
            }

        output_paths: list[Path] = [
            paths.output_path,
            paths.musicxml_path,
            paths.chunks_dir,
            paths.lilypond_chunks_dir,
        ]
        if clean_ran:
            output_paths.append(paths.cleaned_midi_path)
        outputs = outputs_records(output_paths)

        statistics = {
            "cleaning": cleaning_info,
            "measures": result.measure_count,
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
        )
        write_report(paths.report_path, report)
        return paths
    except BaseException as exc:
        try:
            if paths.work_dir.exists():
                report = build_report(
                    STAGE_NAME,
                    inputs=inputs,
                    outputs=[],
                    parameters=parameters,
                    available_parameters=param_help(AVAILABLE_PARAMETERS),
                    runtime_seconds=time.perf_counter() - started,
                    external_tools=external_tools,
                    statistics={"cleaning": cleaning_info},
                    status="failed",
                    error=str(exc),
                )
                write_report(paths.report_path, report)
        except Exception:
            pass
        raise

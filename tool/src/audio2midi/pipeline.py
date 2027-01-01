"""audio2midi stage: audio (or YouTube URL) -> raw MuScriptor MIDI.

One atomic stage: always downloads (for URL input) and transcribes from start
to finish. Output is the raw transcription MIDI plus audio2midi.report.json;
cleaning and structuring live in midi2xml, and LilyPond engraving lives in
xml2ly. Previous good outputs are only replaced after the new transcription
succeeds; a failed run writes audio2midi.failed.report.json and leaves
previous artifacts intact.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from pianocore.config import Config
from pianocore.console import log
from pianocore.fs import (
    file_record,
    outputs_records,
    refuse_output_overwriting_inputs,
    remove_file_strict,
    remove_path,
    replace_file,
    temp_output_path,
)
from pianocore.midi_analysis import analyze_midi
from pianocore.models import slugify_title
from pianocore.report import build_report, param_help, write_report
from pianocore.tools import command_version, detect_gpu, format_command

from audio2midi.beat_checkpoint import ensure_beat_this_checkpoint
from audio2midi.download import download_audio
from audio2midi.models import AudioPaths, find_downloaded_audio
from audio2midi.transcribe import (
    build_transcribe_command,
    muscriptor_version,
    run_transcribe,
)

AVAILABLE_PARAMETERS = [
    {
        "name": "--title/-t",
        "default": None,
        "description": "Song title override (default: opaque target name, e.g. file stem).",
        "group": "target",
    },
    {
        "name": "--select",
        "default": None,
        "description": "Target name, stem, or 1-based index when a piece has multiple audio files.",
        "group": "target",
    },
    {
        "name": "--model",
        "default": "large (or MUSCRIPTOR_MODEL env)",
        "description": "MuScriptor model size: small, medium, or large.",
        "group": "transcription",
    },
    {
        "name": "--instruments",
        "default": "acoustic_piano (or MUSCRIPTOR_INSTRUMENTS env)",
        "description": "Forwarded as MuScriptor --instruments (empty disables conditioning).",
        "group": "transcription",
    },
    {
        "name": "--bpm",
        "default": None,
        "description": "Override MuScriptor detected tempo (forwarded as --bpm only when set).",
        "group": "transcription",
    },
    {
        "name": "--beats-per-bar",
        "default": None,
        "description": "Override MuScriptor detected meter (forwarded as --beats-per-bar only when set).",
        "group": "transcription",
    },
    {
        "name": "--first-downbeat",
        "default": None,
        "description": "Seconds of a bar line (forwarded as --first-downbeat only when set).",
        "group": "transcription",
    },
    {
        "name": "--quantize/--no-quantize",
        "default": "MuScriptor default (no quantization)",
        "description": "Forwarded as --quantize/--no-quantize only when set; default preserves the tempo map.",
        "group": "transcription",
    },
    {
        "name": "--grid",
        "default": None,
        "description": "Quantize grid steps per beat, 1-32 (forwarded as --grid only when set).",
        "group": "transcription",
    },
    {
        "name": "--env-file",
        "default": None,
        "description": "Path to a .env file (default: .env discovered from the working directory).",
        "group": "environment",
    },
]


def _probe_audio_duration(audio_path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            timeout=30.0,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    try:
        return round(float(proc.stdout.strip()), 3)
    except ValueError:
        return None


def _parameters(
    song_title: str,
    config: Config,
    *,
    select: str | int | None,
    title_source: str,
    bpm: float | None,
    beats_per_bar: int | None,
    first_downbeat: float | None,
    quantize: bool | None,
    grid: int | None,
) -> dict:
    return {
        "title": song_title,
        "title_source": title_source,
        "select": select,
        "model": config.muscriptor_model,
        "instruments": config.muscriptor_instruments,
        "torch_backend": config.muscriptor_torch_backend,
        "muscriptor_bin": config.muscriptor_bin,
        "skip_beat_checkpoint": config.muscriptor_skip_beat_checkpoint,
        "bpm": bpm,
        "beats_per_bar": beats_per_bar,
        "first_downbeat": first_downbeat,
        "quantize": quantize,
        "grid": grid,
        "env_file": str(config.env_file) if config.env_file else None,
    }


def run_pipeline(
    paths: AudioPaths,
    config: Config,
    *,
    title: str = "",
    select: str | int | None = None,
    title_source: str = "derived",
    bpm: float | None = None,
    beats_per_bar: int | None = None,
    first_downbeat: float | None = None,
    quantize: bool | None = None,
    grid: int | None = None,
) -> AudioPaths:
    """Run the audio2midi stage: raw audio -> transcribed.mid + report."""
    started = time.perf_counter()
    song_title = title or paths.target_key or paths.piece_dir.name
    basename = slugify_title(song_title)
    parameters = _parameters(
        song_title,
        config,
        select=select,
        title_source=title_source,
        bpm=bpm,
        beats_per_bar=beats_per_bar,
        first_downbeat=first_downbeat,
        quantize=quantize,
        grid=grid,
    )
    inputs: list[dict] = []
    external_tools: dict = {
        "muscriptor": {
            "model": config.muscriptor_model,
            "instruments": config.muscriptor_instruments,
            "torch_backend": config.muscriptor_torch_backend,
            "binary": config.muscriptor_bin or "uvx",
            "version": None,
        }
    }

    try:
        paths.work_dir.mkdir(parents=True, exist_ok=True)
        planned_outputs = [
            paths.transcribed_midi_path,
            paths.report_path,
            paths.failed_report_path,
        ]
        local_inputs = [paths.source_audio] if paths.source_audio is not None else []
        refuse_output_overwriting_inputs(local_inputs, planned_outputs)

        audio_path = paths.source_audio
        if paths.source_url is not None:
            log(f"Downloading audio with yt-dlp: {paths.source_url}")
            audio_path = download_audio(paths.source_url, paths.work_dir, basename)
            paths.source_audio = audio_path.resolve()
            log(f"  -> {audio_path}")
        if audio_path is None:
            raise FileNotFoundError(
                f"No audio file found in {paths.piece_dir}. "
                "Put an audio file (.mp3, .wav, .flac, .m4a, .ogg) there, "
                "or pass its path."
            )
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")
        refuse_output_overwriting_inputs([audio_path], planned_outputs)

        if paths.source_url is not None:
            inputs.append({"role": "url", "url": paths.source_url})
            inputs.append(file_record(audio_path, role="downloaded_audio"))
        else:
            inputs.append(file_record(audio_path, role="audio"))

        log(
            f"Transcribing {audio_path.name} with MuScriptor "
            f"({config.muscriptor_model})..."
        )
        if config.muscriptor_skip_beat_checkpoint:
            log(
                "Skipping beat_this checkpoint prefetch "
                "(MUSCRIPTOR_SKIP_BEAT_CHECKPOINT is set)."
            )
        else:
            ensure_beat_this_checkpoint()

        temp_output = temp_output_path(paths.transcribed_midi_path, suffix=".mid")
        command = build_transcribe_command(
            audio_path,
            temp_output,
            config,
            bpm=bpm,
            beats_per_bar=beats_per_bar,
            first_downbeat=first_downbeat,
            quantize=quantize,
            grid=grid,
        )
        external_tools["muscriptor"]["command"] = list(command)
        external_tools["muscriptor"]["command_line"] = format_command(command)
        log(f"  Command: {format_command(command)}")
        try:
            run_transcribe(command, temp_output, model=config.muscriptor_model)
            replace_file(temp_output, paths.transcribed_midi_path)
        finally:
            remove_path(temp_output)
        log(f"  -> {paths.transcribed_midi_path}")

        external_tools["muscriptor"]["version"] = muscriptor_version(config)
        analysis = analyze_midi(paths.transcribed_midi_path)
        duration = _probe_audio_duration(audio_path)
        if duration is not None:
            duration_source = "ffprobe"
        else:
            duration = analysis["duration_seconds"]
            duration_source = "midi_note_span"

        external_tools["gpu_device_present"] = detect_gpu()
        ffprobe = shutil.which("ffprobe")
        if ffprobe:
            external_tools["ffprobe"] = command_version([ffprobe, "-version"])

        outputs = [
            file_record(paths.transcribed_midi_path, role="transcribed_midi")
        ]
        if paths.source_url is not None:
            outputs.append(file_record(audio_path, role="downloaded_audio"))

        statistics = {
            "audio_duration_seconds": duration,
            "audio_duration_source": duration_source,
            "detected_tempo_bpm": analysis["detected_tempo_bpm"],
            "detected_time_signature": analysis["detected_time_signature"],
            "total_notes": analysis["total_notes"],
            "tracks": analysis["tracks"],
            "midi": analysis,
        }
        report = build_report(
            "audio2midi",
            inputs=inputs,
            outputs=outputs,
            parameters=parameters,
            available_parameters=param_help(AVAILABLE_PARAMETERS),
            runtime_seconds=time.perf_counter() - started,
            external_tools=external_tools,
            statistics=statistics,
        )
        remove_file_strict(paths.failed_report_path)
        write_report(paths.report_path, report)
        return paths
    except BaseException as exc:
        try:
            if paths.work_dir.exists():
                artifact_paths = [paths.transcribed_midi_path]
                if paths.source_url is not None:
                    existing_download = find_downloaded_audio(
                        paths.work_dir, basename
                    )
                    if existing_download is not None:
                        artifact_paths.append(existing_download)
                report = build_report(
                    "audio2midi",
                    inputs=inputs,
                    outputs=outputs_records(artifact_paths),
                    parameters=parameters,
                    available_parameters=param_help(AVAILABLE_PARAMETERS),
                    runtime_seconds=time.perf_counter() - started,
                    external_tools=external_tools,
                    statistics={},
                    status="failed",
                    error=str(exc),
                )
                write_report(paths.failed_report_path, report)
        except Exception:
            pass
        raise

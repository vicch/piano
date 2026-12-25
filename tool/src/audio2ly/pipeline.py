"""audio2ly pipeline: audio -> MuScriptor -> cleaned MIDI -> midi2ly -> LilyPond."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from music2ly.config import Config
from music2ly.models import slugify_title

from audio2ly.beat_checkpoint import ensure_beat_this_checkpoint
from audio2ly.clean import (
    DEFAULT_MERGE_GAP_MS,
    DEFAULT_MIN_NOTE_MS,
    clean_midi,
)
from audio2ly.download import download_audio
from audio2ly.midi import analyze_midi
from audio2ly.models import AudioPaths, find_downloaded_audio
from audio2ly.transcribe import (
    build_transcribe_command,
    format_command,
    run_transcribe,
)
from midi2ly.models import MidiPaths
from midi2ly.pipeline import run_pipeline as run_midi_pipeline

ALL_STEPS = ("transcribe", "structure", "lilypond")


def _should_run(step: str, steps: set[str]) -> bool:
    return "all" in steps or step in steps


def _artifact_exists(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def _load_report(path: Path) -> dict | None:
    if not _artifact_exists(path):
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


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
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    try:
        return round(float(proc.stdout.strip()), 3)
    except ValueError:
        return None


def _midi_paths_for(
    paths: AudioPaths,
    song_title: str,
    source_midi: Path | None,
) -> MidiPaths:
    basename = slugify_title(song_title)
    return MidiPaths(
        piece_dir=paths.piece_dir,
        work_dir=paths.work_dir,
        source_midi=source_midi,
        musicxml_path=paths.work_dir / "structured.musicxml",
        chunks_dir=paths.work_dir / "chunks",
        lilypond_chunks_dir=paths.work_dir / "lilypond_chunks",
        output_path=paths.work_dir / f"{basename}.ly",
        target_key=paths.target_key,
    )


def run_pipeline(
    paths: AudioPaths,
    config: Config,
    *,
    title: str = "",
    steps: set[str] | None = None,
    resume: bool = False,
    bpm: float | None = None,
    beats_per_bar: int | None = None,
    first_downbeat: float | None = None,
    quantize: bool | None = None,
    grid: int | None = None,
    merge_gap_ms: float = DEFAULT_MERGE_GAP_MS,
    min_note_ms: float = DEFAULT_MIN_NOTE_MS,
) -> AudioPaths:
    """Run the audio2ly pipeline: transcribe (audio), structure, engrave."""
    if steps is None:
        steps = {"all"}
    song_title = title or paths.target_key or paths.piece_dir.name
    want_transcribe = _should_run("transcribe", steps)
    want_structure = _should_run("structure", steps)
    want_lilypond = _should_run("lilypond", steps)

    source_midi: Path | None = None

    if paths.is_passthrough:
        source_midi = paths.source_midi
        if want_transcribe:
            print(
                "MIDI passthrough: skipping transcription and cleaning.",
                file=sys.stderr,
            )
    elif want_transcribe:
        paths.work_dir.mkdir(parents=True, exist_ok=True)
        transcribed_exists = _artifact_exists(paths.transcribed_midi_path)
        skip_transcribe = resume and transcribed_exists
        audio_path = paths.source_audio
        basename = slugify_title(song_title)

        if paths.source_url is not None and not skip_transcribe:
            existing = find_downloaded_audio(paths.work_dir, basename) if resume else None
            if existing is not None:
                audio_path = existing
                print(f"Skipping download (exists): {existing}", file=sys.stderr)
            else:
                print(f"Downloading audio with yt-dlp: {paths.source_url}", file=sys.stderr)
                audio_path = download_audio(paths.source_url, paths.work_dir, basename)
                print(f"  → {audio_path}", file=sys.stderr)
            paths.source_audio = audio_path
        elif paths.source_url is not None and skip_transcribe:
            audio_path = find_downloaded_audio(paths.work_dir, basename)
            paths.source_audio = audio_path

        command: list[str] | None = None
        if skip_transcribe:
            print(
                f"Skipping transcribe (exists): {paths.transcribed_midi_path}",
                file=sys.stderr,
            )
        else:
            if audio_path is None:
                raise FileNotFoundError(
                    f"No audio file found in {paths.piece_dir}. "
                    "Put an audio file (.mp3, .wav, .flac, .m4a, .ogg) there, "
                    "pass its path, or pass a .mid/.midi file for passthrough."
                )
            if not audio_path.exists():
                raise FileNotFoundError(f"Audio file not found: {audio_path}")
            print(
                f"Step 1: Transcribing {audio_path.name} with MuScriptor "
                f"({config.muscriptor_model})...",
                file=sys.stderr,
            )
            ensure_beat_this_checkpoint()
            command = build_transcribe_command(
                audio_path,
                paths.transcribed_midi_path,
                config,
                bpm=bpm,
                beats_per_bar=beats_per_bar,
                first_downbeat=first_downbeat,
                quantize=quantize,
                grid=grid,
            )
            print(f"  Command: {format_command(command)}", file=sys.stderr)
            run_transcribe(
                command,
                paths.transcribed_midi_path,
                model=config.muscriptor_model,
            )
            print(f"  → {paths.transcribed_midi_path}", file=sys.stderr)

        report = _load_report(paths.report_path) if skip_transcribe else None
        if report is None:
            if command is None:
                command_path = audio_path if audio_path is not None else (
                    paths.work_dir / f"{basename}.mp3"
                )
                command = build_transcribe_command(
                    command_path,
                    paths.transcribed_midi_path,
                    config,
                    bpm=bpm,
                    beats_per_bar=beats_per_bar,
                    first_downbeat=first_downbeat,
                    quantize=quantize,
                    grid=grid,
                )
            analysis = analyze_midi(paths.transcribed_midi_path)
            duration = None
            if audio_path is not None and audio_path.exists():
                duration = _probe_audio_duration(audio_path)
            if duration is not None:
                duration_source = "ffprobe"
            else:
                duration = analysis["duration_seconds"]
                duration_source = "midi_note_span"
            report = {
                "tool": "audio2ly",
                "model": config.muscriptor_model,
                "command": command,
                "audio": {
                    "path": str(audio_path.resolve()) if audio_path is not None else None,
                    "duration_seconds": duration,
                    "duration_source": duration_source,
                },
                "midi": analysis,
                "cleaning": None,
            }
            _write_report(paths.report_path, report)

        if resume and _artifact_exists(paths.cleaned_midi_path):
            print(
                f"Skipping cleaning (exists): {paths.cleaned_midi_path}",
                file=sys.stderr,
            )
        else:
            print(
                "Step 2: Cleaning transcribed MIDI (piano selection, merge, short-note drop)...",
                file=sys.stderr,
            )
            stats = clean_midi(
                paths.transcribed_midi_path,
                paths.cleaned_midi_path,
                merge_gap_ms=merge_gap_ms,
                min_note_ms=min_note_ms,
            )
            print(
                f"  → {paths.cleaned_midi_path} "
                f"({stats['raw_notes']} raw notes, {stats['selected_notes']} selected, "
                f"{stats['clean_notes']} kept, {stats['merges']} merge(s), "
                f"{stats['dropped_short_notes']} short dropped)",
                file=sys.stderr,
            )
            report["cleaning"] = stats
            _write_report(paths.report_path, report)
        source_midi = paths.cleaned_midi_path

    if want_structure or want_lilypond:
        if paths.is_passthrough:
            source_midi = paths.source_midi
        elif source_midi is None or not source_midi.exists():
            source_midi = (
                paths.cleaned_midi_path
                if _artifact_exists(paths.cleaned_midi_path)
                else None
            )
        if want_structure and (source_midi is None or not source_midi.exists()):
            raise FileNotFoundError(
                f"Cleaned MIDI not found: {paths.cleaned_midi_path}. "
                "Run the transcribe step first (for example: --steps transcribe)."
            )

        midi_paths = _midi_paths_for(paths, song_title, source_midi)
        midi_steps: set[str] = set()
        if want_structure:
            midi_steps.add("musicxml")
        if want_lilypond:
            midi_steps.add("lilypond")
        run_midi_pipeline(
            midi_paths,
            config,
            title=song_title,
            steps=midi_steps,
            resume=resume,
        )

    return paths

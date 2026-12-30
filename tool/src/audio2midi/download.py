"""Optional YouTube URL download via yt-dlp (the ``audio`` extra).

yt-dlp is only imported/used for URL inputs; local audio files need nothing
beyond the shared core. Downloads always go into the target work directory
under ``sheet/<name>/<target>/``, never the piece root, and keep the original
audio format (no re-encoding to MP3).
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from pianocore.fs import remove_file_strict, remove_path, replace_file
from pianocore.tools import format_command

from audio2midi.models import AUDIO_EXTENSIONS, find_downloaded_audio


def resolve_ytdlp_command() -> list[str]:
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    raise RuntimeError(
        "YouTube URL input requires yt-dlp, which is not installed. "
        "Install it with: uv sync --extra audio (from tool/), or pass a local "
        "audio file instead."
    )


def build_download_command(
    url: str,
    work_dir: Path,
    basename: str,
    *,
    output_template: str | Path | None = None,
) -> list[str]:
    template = (
        Path(output_template)
        if output_template is not None
        else work_dir / f"{basename}.%(ext)s"
    )
    return [
        *resolve_ytdlp_command(),
        "-f",
        "bestaudio/best",
        "--no-playlist",
        "-o",
        str(template),
        url,
    ]


def _temp_files(work_dir: Path, temp_basename: str) -> list[Path]:
    if not work_dir.exists():
        return []
    return sorted(
        p
        for p in work_dir.iterdir()
        if p.is_file() and p.name.startswith(f"{temp_basename}.")
    )


def download_audio(
    url: str,
    work_dir: Path,
    basename: str,
    *,
    timeout: float = 600.0,
) -> Path:
    """Download the best audio for ``url`` into ``work_dir`` and return the file.

    yt-dlp writes to a hidden temp basename in the same directory; the finished
    file is renamed over the target name only on success, so a failed download
    keeps the previous download intact.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:12]
    temp_basename = f".{basename}.{token}"
    temp_template = work_dir / f"{temp_basename}.%(ext)s"
    command = build_download_command(
        url, work_dir, basename, output_template=temp_template
    )
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError as exc:
        for leftover in _temp_files(work_dir, temp_basename):
            remove_path(leftover)
        raise RuntimeError(
            f"Could not start yt-dlp ({command[0]} not found). "
            "Install with: uv sync --extra audio (from tool/)."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        for leftover in _temp_files(work_dir, temp_basename):
            remove_path(leftover)
        raise RuntimeError(
            f"yt-dlp timed out after {timeout:.0f}s.\nCommand: {format_command(command)}"
        ) from exc
    if proc.returncode != 0:
        for leftover in _temp_files(work_dir, temp_basename):
            remove_path(leftover)
        raise RuntimeError(
            f"yt-dlp failed (exit {proc.returncode}).\n"
            f"Command: {format_command(command)}\n"
            f"Output:\n{(proc.stderr or proc.stdout)[-2000:]}"
        )
    candidates = [
        p
        for p in _temp_files(work_dir, temp_basename)
        if p.suffix.lower() in AUDIO_EXTENSIONS and p.stat().st_size > 0
    ]
    if not candidates:
        for leftover in _temp_files(work_dir, temp_basename):
            remove_path(leftover)
        raise RuntimeError(
            f"yt-dlp reported success but no audio file appeared in {work_dir}.\n"
            f"Command: {format_command(command)}"
        )
    temp_file = max(candidates, key=lambda p: p.stat().st_mtime)
    final_path = work_dir / f"{basename}{temp_file.suffix}"
    replace_file(temp_file, final_path)
    for leftover in _temp_files(work_dir, temp_basename):
        remove_path(leftover)
    for other in work_dir.iterdir():
        if (
            other.is_file()
            and other != final_path
            and other.stem == basename
            and other.suffix.lower() in AUDIO_EXTENSIONS
        ):
            remove_file_strict(other)
    return final_path

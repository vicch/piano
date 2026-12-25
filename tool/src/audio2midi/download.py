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
from pathlib import Path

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


def build_download_command(url: str, work_dir: Path, basename: str) -> list[str]:
    return [
        *resolve_ytdlp_command(),
        "-f",
        "bestaudio/best",
        "--no-playlist",
        "-o",
        str(work_dir / f"{basename}.%(ext)s"),
        url,
    ]


def download_audio(
    url: str,
    work_dir: Path,
    basename: str,
    *,
    timeout: float = 600.0,
) -> Path:
    """Download the best audio for ``url`` into ``work_dir`` and return the file."""
    command = build_download_command(url, work_dir, basename)
    work_dir.mkdir(parents=True, exist_ok=True)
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
        raise RuntimeError(
            f"Could not start yt-dlp ({command[0]} not found). "
            "Install with: uv sync --extra audio (from tool/)."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"yt-dlp timed out after {timeout:.0f}s.\nCommand: {format_command(command)}"
        ) from exc
    if proc.returncode != 0:
        raise RuntimeError(
            f"yt-dlp failed (exit {proc.returncode}).\n"
            f"Command: {format_command(command)}\n"
            f"Output:\n{(proc.stderr or proc.stdout)[-2000:]}"
        )
    downloaded = find_downloaded_audio(work_dir, basename)
    if downloaded is None:
        candidates = sorted(
            (
                f
                for f in work_dir.iterdir()
                if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
            ),
            key=lambda p: p.stat().st_mtime,
        )
        downloaded = candidates[-1] if candidates else None
    if downloaded is None:
        raise RuntimeError(
            f"yt-dlp reported success but no audio file appeared in {work_dir}.\n"
            f"Command: {format_command(command)}"
        )
    return downloaded

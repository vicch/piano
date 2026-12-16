"""WAV -> MP3 through FFmpeg."""
from __future__ import annotations

import subprocess
from pathlib import Path


def encode_mp3(wav_path: Path, mp3_path: Path, ffmpeg_bin: str = "ffmpeg", *,
               quality: str = "2", title: str = "", bitrate: str | None = None) -> None:
    """Encode with libmp3lame. `quality` is the VBR setting (0 best .. 9 smallest)
    unless `bitrate` (e.g. "192k") is given for constant bitrate."""
    command = [ffmpeg_bin, "-y", "-loglevel", "error", "-i", str(wav_path),
               "-codec:a", "libmp3lame"]
    command += ["-b:a", bitrate] if bitrate else ["-q:a", quality]
    if title:
        command += ["-metadata", f"title={title}"]
    command.append(str(mp3_path))
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)

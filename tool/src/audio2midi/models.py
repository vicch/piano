from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from pianocore.config import project_root
from pianocore.models import natural_sort_key, slugify_title
from pianocore.targets import (
    TargetCandidate,
    explicit_target_layout,
    resolve_target_path,
    select_candidate,
    target_key_for,
)

TOOL_NAME = "audio2midi"
AUDIO_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".flac",
    ".m4a",
    ".ogg",
    ".opus",
    ".webm",
}
LOCAL_AUDIO_EXTENSIONS = {".mp3", ".wav", ".flac", ".m4a", ".ogg"}

_URL_RE = re.compile(r"^https?://", re.IGNORECASE)


def is_url(target: str | Path) -> bool:
    return bool(_URL_RE.match(str(target).strip()))


def youtube_video_id(url: str) -> str:
    """Best-effort video id from a YouTube URL (used as a fallback piece name)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    video_id = ""
    if host.endswith("youtu.be"):
        video_id = parsed.path.strip("/").split("/")[0]
    else:
        video_id = (parse_qs(parsed.query).get("v") or [""])[0]
        if not video_id:
            parts = [p for p in parsed.path.split("/") if p]
            for marker in ("shorts", "embed", "live", "v"):
                if marker in parts:
                    index = parts.index(marker)
                    if index + 1 < len(parts):
                        video_id = parts[index + 1]
                        break
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "", video_id)
    return cleaned


def find_audio_files(directory: Path) -> list[Path]:
    """Find audio files directly in a directory in natural sort order."""
    if not directory.exists() or not directory.is_dir():
        return []
    audio = [
        f for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
    ]
    return sorted(audio, key=natural_sort_key)


def find_downloaded_audio(work_dir: Path, basename: str) -> Path | None:
    """Locate a previously downloaded audio file for the target work dir."""
    if not work_dir.exists():
        return None
    for ext in sorted(AUDIO_EXTENSIONS):
        candidate = work_dir / f"{basename}{ext}"
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
    matches = sorted(
        (
            f for f in work_dir.iterdir()
            if f.is_file()
            and f.suffix.lower() in AUDIO_EXTENSIONS
            and f.stem == basename
        ),
        key=natural_sort_key,
    )
    return matches[0] if matches else None


def _sheet_root() -> Path:
    roots = [Path("sheet"), Path("../sheet"), project_root().parent / "sheet"]
    for root in roots:
        if root.is_dir():
            return root.resolve()
    return Path("sheet").resolve()


@dataclass
class AudioPaths:
    """Artifact layout for the audio2midi stage.

    Authoritative inputs live in ``piece_dir``; every intermediate and final
    artifact goes under ``<piece_dir>/<target>/``:

        <work_dir>/
        ├── <downloaded audio>.<ext>   # only for URL inputs
        ├── transcribed.mid            # raw MuScriptor output
        └── audio2midi.report.json     # model/command/timing/statistics report
    """

    piece_dir: Path
    work_dir: Path
    target_key: str
    source_audio: Path | None = None
    source_url: str | None = None

    @property
    def transcribed_midi_path(self) -> Path:
        return self.work_dir / "transcribed.mid"

    @property
    def report_path(self) -> Path:
        return self.work_dir / "audio2midi.report.json"

    @property
    def failed_report_path(self) -> Path:
        return self.work_dir / "audio2midi.failed.report.json"

    @classmethod
    def _build(
        cls,
        piece_dir: Path,
        target_key: str,
        *,
        source_audio: Path | None,
        source_url: str | None,
        title: str | None,
        work_dir: Path | None = None,
        title_fallback: str | None = None,
    ) -> tuple["AudioPaths", str]:
        if title:
            song_title = title
        elif title_fallback:
            song_title = title_fallback
        elif source_audio is not None:
            song_title = source_audio.stem
        else:
            song_title = target_key or piece_dir.name
        resolved_work_dir = (
            Path(work_dir).resolve()
            if work_dir is not None
            else (piece_dir / target_key).resolve()
        )
        paths = cls(
            piece_dir=piece_dir,
            work_dir=resolved_work_dir,
            target_key=target_key,
            source_audio=source_audio.resolve() if source_audio else None,
            source_url=source_url,
        )
        return paths, song_title

    @classmethod
    def from_target(
        cls,
        target: str | Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> tuple["AudioPaths", str]:
        text = str(target).strip().strip('"').strip("/")
        if not text:
            raise ValueError("Target must not be empty")

        if is_url(text):
            video_id = youtube_video_id(text)
            name = title or video_id or "youtube-audio"
            piece_name = slugify_title(name)
            piece_dir = (_sheet_root() / piece_name).resolve()
            target_key = target_key_for(name, video_id or "youtube-audio")
            return cls._build(
                piece_dir,
                target_key,
                source_audio=None,
                source_url=text,
                title=title or name,
            )

        piece_dir, explicit_file = resolve_target_path(target)

        if explicit_file is not None:
            suffix = explicit_file.suffix.lower()
            if suffix in AUDIO_EXTENSIONS:
                layout = explicit_target_layout(explicit_file)
                if layout is not None:
                    layout_piece_dir, layout_work_dir, layout_key = layout
                    return cls._build(
                        layout_piece_dir,
                        layout_key,
                        source_audio=explicit_file,
                        source_url=None,
                        title=title or "",
                        work_dir=layout_work_dir,
                        title_fallback=layout_key,
                    )
                target_key = target_key_for(explicit_file.stem, explicit_file.stem)
                return cls._build(
                    piece_dir,
                    target_key,
                    source_audio=explicit_file,
                    source_url=None,
                    title=title or "",
                )
            raise ValueError(
                f"Unsupported target file: {explicit_file.name} "
                f"(audio2midi expects an audio file: "
                f"{', '.join(sorted(AUDIO_EXTENSIONS))}; "
                "use midi2xml for MIDI input)"
            )

        audio_files = find_audio_files(piece_dir)
        if not audio_files:
            target_key = target_key_for(piece_dir.name, piece_dir.name)
            return cls._build(
                piece_dir,
                target_key,
                source_audio=None,
                source_url=None,
                title=title or "",
            )

        candidates = [
            TargetCandidate(
                key=target_key_for(audio.stem, audio.stem),
                label=audio.stem,
                detail="audio",
                files=[audio],
                aliases=(audio.name, audio.stem),
            )
            for audio in audio_files
        ]
        selected = select_candidate(
            candidates,
            select=select,
            location=piece_dir,
            noun="targets",
        )
        return cls._build(
            piece_dir,
            selected.key,
            source_audio=selected.files[0],
            source_url=None,
            title=title or "",
        )

    @classmethod
    def from_dir(
        cls,
        directory: Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> "AudioPaths":
        paths, _ = cls.from_target(directory, title=title, select=select)
        return paths

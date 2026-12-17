from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}
MIDI_EXTENSIONS = {".mid", ".midi"}

# Suffix convention of the legacy scanprep backup scheme ("1.jpg" was renamed
# to "1 (original).jpg" before the cleaned "1.png" was written). Raw inputs now
# stay untouched in the piece directory and scanprep writes under its tool
# target directory; leftover legacy backups are still skipped when listing pages.
ORIGINAL_SUFFIX = "(original)"


def is_original_backup(p: Path | str) -> bool:
    """True for files like "1 (original).jpg": legacy preserved raw backups."""
    s = p if isinstance(p, str) else p.stem
    return s.endswith(ORIGINAL_SUFFIX)


def natural_sort_key(p: Path | str) -> list[int | str]:
    """Natural sort key for ordering file names containing numbers (e.g. page 1, 2, 10)."""
    s = p.name if isinstance(p, Path) else str(p)
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", s)]


def find_image_files(directory: Path, *, include_originals: bool = False) -> list[Path]:
    """Find all image files directly in a directory in natural sort order.

    Only top-level files are listed (target output subdirectories are never
    scanned). Legacy
    files whose stem ends with "(original)" are preserved raw backups and are
    skipped unless include_originals is set.
    """
    if not directory.exists() or not directory.is_dir():
        return []
    images = [
        f for f in directory.iterdir()
        if f.is_file()
        and f.suffix.lower() in IMAGE_EXTENSIONS
        and (include_originals or not is_original_backup(f))
    ]
    return sorted(images, key=natural_sort_key)


def find_midi_files(directory: Path) -> list[Path]:
    """Find all MIDI files directly in a directory in natural sort order.

    Only top-level files are listed; subdirectories are never scanned.
    """
    if not directory.exists() or not directory.is_dir():
        return []
    midis = [
        f for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() in MIDI_EXTENSIONS
    ]
    return sorted(midis, key=natural_sort_key)


@dataclass
class ChunkInfo:
    index: int
    total: int
    measure_start: int
    measure_end: int
    duration_est: float
    musicxml_path: Path


def slugify_title(title: str) -> str:
    """Directory and .ly basename from a human title.

    Preserves the title as typed (spaces, apostrophes, case) so output paths
    read naturally, e.g. "It's A Small World". Only strips characters that are
    illegal in filesystem paths.
    """
    name = title.strip()
    if not name:
        raise ValueError("Title must not be empty")
    # Drop path separators, null, and Windows-reserved characters; keep spaces.
    name = re.sub(r'[/\\:\0<>"|?*]', "", name)
    name = name.strip(". ")
    if not name:
        raise ValueError("Title must contain at least one usable character")
    return name

from __future__ import annotations

import re
from pathlib import Path


def natural_sort_key(p: Path | str) -> list[int | str]:
    """Natural sort key for file names containing numbers."""
    s = p.name if isinstance(p, Path) else str(p)
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def find_files(directory: Path, extensions: set[str]) -> list[Path]:
    """Files directly in a directory (never subdirectories) with the given extensions."""
    if not directory.is_dir():
        return []
    return sorted(
        (f for f in directory.iterdir() if f.is_file() and f.suffix.lower() in extensions),
        key=natural_sort_key,
    )

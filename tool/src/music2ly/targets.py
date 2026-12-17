from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from music2ly.models import natural_sort_key, slugify_title


@dataclass
class TargetCandidate:
    """One selectable input target inside a piece directory."""

    key: str
    label: str
    detail: str = ""
    files: list[Path] = field(default_factory=list)
    aliases: tuple[str, ...] = ()


def _sheet_roots() -> list[Path]:
    roots = [Path("sheet"), Path("../sheet")]
    try:
        from music2ly.config import project_root

        roots.append(project_root().parent / "sheet")
    except Exception:  # pragma: no cover - defensive only
        pass
    unique: list[Path] = []
    seen: set[Path] = set()
    for root in roots:
        resolved = root.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(root)
    return unique


def resolve_target_path(target: str | Path) -> tuple[Path, Path | None]:
    """Resolve a target into (piece_dir, explicit_file).

    A directory or bare title resolves to a piece directory; a file resolves
    to its parent piece directory plus the explicit file. Bare titles are
    looked up under ``sheet/`` relative to cwd/parent/repo root.
    """
    text = str(target).strip().strip('"').strip("/")
    if not text:
        raise ValueError("Target must not be empty")

    path = Path(text)
    if path.is_dir():
        return path.resolve(), None
    if path.is_file():
        return path.parent.resolve(), path.resolve()

    for root in _sheet_roots():
        candidate = root / text
        if candidate.is_dir():
            return candidate.resolve(), None
        if candidate.is_file():
            return candidate.parent.resolve(), candidate.resolve()

    searched = ", ".join(str(r) for r in _sheet_roots())
    raise ValueError(f"Piece not found: {text!r} (looked at {searched})")


def target_key_for(text: str, fallback: str) -> str:
    """Safe, non-empty subdirectory name for a target."""
    try:
        key = slugify_title(text)
    except ValueError:
        key = slugify_title(fallback)
    return key or slugify_title(fallback)


def _unique_key(base: str, used: set[str]) -> str:
    key = base
    suffix = 2
    while key.casefold() in used:
        key = f"{base} {suffix}"
        suffix += 1
    used.add(key.casefold())
    return key


_PAGE_SEP_RE = re.compile(r"^(.*?)[\s_-]+(\d+)$")
_PAGE_PREFIX_RE = re.compile(
    r"^(.*?(?:pages?|pg|images?|img|scans?|sheets?))[\s_-]*(\d+)$", re.IGNORECASE
)


def _page_set_base(stem: str) -> str:
    if stem.isdigit():
        return ""
    match = _PAGE_SEP_RE.match(stem) or _PAGE_PREFIX_RE.match(stem)
    if match:
        base = match.group(1).strip()
        return base
    return stem


def group_image_pages(images: Iterable[Path], piece_dir: Path) -> list[TargetCandidate]:
    """Group top-level page images into score/page-set candidates."""
    groups: dict[str, list[Path]] = {}
    for image in sorted(images, key=natural_sort_key):
        base = _page_set_base(image.stem)
        groups.setdefault(base, []).append(image)

    used: set[str] = set()
    candidates: list[TargetCandidate] = []
    for base in sorted(groups, key=natural_sort_key):
        pages = sorted(groups[base], key=natural_sort_key)
        display = base or piece_dir.name
        key = _unique_key(target_key_for(display, piece_dir.name), used)
        count = len(pages)
        detail = f"{count} page{'s' if count != 1 else ''}"
        aliases = tuple(
            name
            for page in pages
            for name in (page.name, page.stem)
        ) + (base,)
        candidates.append(
            TargetCandidate(
                key=key,
                label=display,
                detail=detail,
                files=pages,
                aliases=tuple(a for a in aliases if a),
            )
        )
    return candidates


def is_interactive() -> bool:
    try:
        return sys.stdin.isatty()
    except Exception:  # pragma: no cover - defensive only
        return False


def _match_select(candidates: list[TargetCandidate], select: str) -> TargetCandidate | None:
    token = select.strip()
    if not token:
        return None
    if token.isdigit():
        index = int(token)
        if 1 <= index <= len(candidates):
            return candidates[index - 1]
    folded = token.casefold()
    for candidate in candidates:
        names = (candidate.key, candidate.label, *candidate.aliases)
        if any(name.casefold() == folded for name in names):
            return candidate
    return None


def _format_listing(
    candidates: list[TargetCandidate],
) -> str:
    lines = []
    for index, candidate in enumerate(candidates, start=1):
        suffix = f"  ({candidate.detail})" if candidate.detail else ""
        lines.append(f"  [{index}] {candidate.label}{suffix}")
    return "\n".join(lines)


def select_candidate(
    candidates: list[TargetCandidate],
    *,
    select: str | int | None = None,
    location: Path,
    noun: str = "targets",
) -> TargetCandidate:
    """Pick one candidate, prompting only when interactive."""
    if not candidates:
        raise ValueError(f"No {noun} found in {location}")
    if select is not None:
        chosen = _match_select(candidates, str(select))
        if chosen is None:
            listing = _format_listing(candidates)
            raise ValueError(
                f"Unknown {noun.rstrip('s')} selection: {select!r}\n"
                f"Available in {location}:\n{listing}"
            )
        return chosen
    if len(candidates) == 1:
        return candidates[0]

    header = f"Multiple {noun} found in {location}:"
    listing = _format_listing(candidates)
    if not is_interactive():
        raise ValueError(
            f"{header}\n{listing}\n"
            "Select one with --select <name|index>."
        )

    print(header, file=sys.stderr)
    print("", file=sys.stderr)
    print(listing, file=sys.stderr)
    print("", file=sys.stderr)
    while True:
        print(
            f"Select {noun.rstrip('s')} [1-{len(candidates)}], or q to cancel: ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        line = sys.stdin.readline()
        if line == "":
            raise ValueError("Selection cancelled (no input)")
        token = line.strip()
        if token.casefold() in {"q", "quit", "exit"}:
            raise ValueError("Selection cancelled")
        chosen = _match_select(candidates, token)
        if chosen is not None:
            return chosen
        print(f"Invalid selection: {token!r}. Try a number or name.", file=sys.stderr)

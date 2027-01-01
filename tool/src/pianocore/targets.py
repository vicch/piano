from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

from pianocore.console import ascii_safe, err
from pianocore.models import slugify_title


STAGE_REPORT_FILENAMES = (
    "audio2midi.report.json",
    "midi2ly.report.json",
    "midi2xml.report.json",
    "sheet2xml.report.json",
    "sheet2ly.report.json",
    "xml2ly.report.json",
    "audio2ly.report.json",
    "ly2audio.report.json",
)


def is_stage_target_dir(directory: Path) -> bool:
    """True when a directory already holds a stage report (a target work dir)."""
    root = Path(directory)
    return any((root / name).is_file() for name in STAGE_REPORT_FILENAMES)


def explicit_target_layout(explicit_file: Path) -> tuple[Path, Path, str] | None:
    """Return ``(piece_dir, work_dir, target_key)`` for an explicit file inside a target dir.

    When the file's parent already looks like a stage target work directory (it
    contains any ``<stage>.report.json``), that parent is reused as the work
    directory and its name is the target key (and default title). Otherwise
    ``None`` is returned.
    """
    parent = Path(explicit_file).resolve().parent
    if not is_stage_target_dir(parent):
        return None
    return parent.parent, parent, parent.name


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
        from pianocore.config import project_root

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

    err(header)
    err("")
    err(listing)
    err("")
    while True:
        sys.stderr.write(
            ascii_safe(
                f"Select {noun.rstrip('s')} [1-{len(candidates)}], or q to cancel: "
            )
        )
        sys.stderr.flush()
        line = sys.stdin.readline()
        if line == "":
            raise ValueError("Selection cancelled (no input)")
        token = line.strip()
        if token.casefold() in {"q", "quit", "exit"}:
            raise ValueError("Selection cancelled")
        chosen = _match_select(candidates, token)
        if chosen is not None:
            return chosen
        err(f"Invalid selection: {token!r}. Try a number or name.")

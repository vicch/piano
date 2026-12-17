from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from music2ly.models import (
    IMAGE_EXTENSIONS,
    find_image_files,
    natural_sort_key,
)
from music2ly.targets import (
    group_image_pages,
    resolve_target_path,
    select_candidate,
    target_key_for,
)

TOOL_NAME = "scanprep"


@dataclass
class PageSource:
    """One sheet page selected as input, with its output path in the tool dir."""

    stem: str
    raw_path: Path
    processed_path: Path
    strays: list[Path] = field(default_factory=list)


def discover_page_sources(
    source_images: list[Path],
    work_dir: Path,
) -> list[PageSource]:
    """Pair selected input images with their cleaned output paths.

    Inputs remain untouched in the authoritative piece directory. Duplicate
    top-level inputs sharing a stem are reported as strays; the first in
    natural order is processed.
    """
    by_stem: dict[str, list[Path]] = {}
    for image in sorted(source_images, key=natural_sort_key):
        by_stem.setdefault(image.stem, []).append(image)

    sources: list[PageSource] = []
    for stem in sorted(by_stem, key=natural_sort_key):
        raw_files = sorted(by_stem[stem], key=natural_sort_key)
        primary = raw_files[0]
        sources.append(
            PageSource(
                stem=stem,
                raw_path=primary,
                processed_path=work_dir / f"{stem}.png",
                strays=raw_files[1:],
            )
        )
    return sources


@dataclass
class ScanPaths:
    """Artifact layout for the scanprep pipeline.

    Authoritative raw scans stay untouched in ``piece_dir``; cleaned pages
    and QC artifacts are written under ``<piece_dir>/<target>/`` (a sibling
    directory named after the opaque target stem):
        <work_dir>/
        ├── 1.png              # cleaned page (restored, anti-aliased)
        ├── preview.png        # raw | clean contact sheet
        └── scanprep.json      # parameters + per-page metrics report
    """

    piece_dir: Path
    work_dir: Path
    source_images: list[Path]
    preview_path: Path
    report_path: Path
    target_key: str = ""

    @classmethod
    def _build(
        cls,
        piece_dir: Path,
        source_images: list[Path],
        target_key: str,
    ) -> "ScanPaths":
        work_dir = (piece_dir / target_key).resolve()
        return cls(
            piece_dir=piece_dir,
            work_dir=work_dir,
            source_images=source_images,
            preview_path=work_dir / "preview.png",
            report_path=work_dir / "scanprep.json",
            target_key=target_key,
        )

    @classmethod
    def from_target(
        cls,
        target: str | Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> tuple["ScanPaths", str]:
        """Resolve a piece directory, single image, or title into paths."""
        piece_dir, explicit_file = resolve_target_path(target)

        if explicit_file is not None:
            if explicit_file.suffix.lower() not in IMAGE_EXTENSIONS:
                raise ValueError(
                    f"Unsupported target file: {explicit_file.name} "
                    "(expected an image file)"
                )
            images = [explicit_file]
            target_key = target_key_for(explicit_file.stem, piece_dir.name)
        else:
            images = find_image_files(piece_dir)
            if images:
                candidates = group_image_pages(images, piece_dir)
                selected = select_candidate(
                    candidates,
                    select=select,
                    location=piece_dir,
                    noun="page sets",
                )
                images = selected.files
                target_key = selected.key
            else:
                target_key = target_key_for(piece_dir.name, piece_dir.name)

        song_title = title or target_key
        return cls._build(piece_dir, images, target_key), song_title

@dataclass
class PageReport:
    """Per-page processing record serialized into scanprep.json."""

    index: int
    stem: str
    source: str
    width: int = 0
    height: int = 0
    skipped: bool = False
    skew_angle_deg: float = 0.0
    skew_lines: int = 0
    deskewed: bool = False
    staff_space_px: int = 0
    background_method: str = ""
    background_size_px: float = 0.0
    background_range: float = 0.0
    illumination_corrected: bool = False
    contrast_applied: bool = False
    noise_pct: float = 0.0
    denoised: bool = False
    sharpened: bool = False
    sauvola_window_px: int = 0
    sauvola_k: float = 0.0
    specks_removed: int = 0
    paper_before: dict = field(default_factory=dict)
    paper_after: dict = field(default_factory=dict)
    ink_ratio: float = 0.0
    dark_border: bool = False
    warnings: list[str] = field(default_factory=list)
    outputs: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "stem": self.stem,
            "source": self.source,
            "width": self.width,
            "height": self.height,
            "skipped": self.skipped,
            "skew_angle_deg": round(self.skew_angle_deg, 3),
            "skew_lines": self.skew_lines,
            "deskewed": self.deskewed,
            "staff_space_px": self.staff_space_px,
            "background_method": self.background_method,
            "background_size_px": round(self.background_size_px, 1),
            "background_range": round(self.background_range, 1),
            "illumination_corrected": self.illumination_corrected,
            "contrast_applied": self.contrast_applied,
            "noise_pct": round(self.noise_pct, 2),
            "denoised": self.denoised,
            "sharpened": self.sharpened,
            "sauvola_window_px": self.sauvola_window_px,
            "sauvola_k": round(self.sauvola_k, 3),
            "specks_removed": self.specks_removed,
            "paper_before": self.paper_before,
            "paper_after": self.paper_after,
            "ink_ratio": round(self.ink_ratio, 4),
            "dark_border": self.dark_border,
            "warnings": self.warnings,
            "outputs": self.outputs,
        }

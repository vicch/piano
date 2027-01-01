from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pianocore.models import natural_sort_key, slugify_title
from pianocore.targets import (
    TargetCandidate,
    explicit_target_layout,
    resolve_target_path,
    select_candidate,
    target_key_for,
)

TOOL_NAME = "sheet2xml"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}
SHEET_EXTENSIONS = IMAGE_EXTENSIONS | {".pdf"}


def find_image_files(directory: Path) -> list[Path]:
    """Find top-level sheet page images in natural sort order."""
    if not directory.exists() or not directory.is_dir():
        return []
    images = [
        f
        for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
    ]
    return sorted(images, key=natural_sort_key)


def find_pdf_files(directory: Path) -> list[Path]:
    """Find top-level PDF scores in natural sort order."""
    if not directory.exists() or not directory.is_dir():
        return []
    pdfs = [
        f
        for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() == ".pdf"
    ]
    return sorted(pdfs, key=natural_sort_key)


def page_set_base_name(stem: str, piece_name: str) -> str:
    """Strip a trailing page number so ``1.png``/``2.png`` and ``page1.png`` group."""
    match = re.match(r"^(.*?)[\s_-]*(\d+)$", stem)
    if not match:
        return stem
    base = match.group(1).strip(" _-")
    return base or piece_name


def group_image_pages(images: list[Path], piece_dir: Path) -> list[TargetCandidate]:
    """Group page images into selectable page sets in natural sort order."""
    ordered = sorted(images, key=natural_sort_key)
    if len(ordered) == 1:
        image = ordered[0]
        return [
            TargetCandidate(
                key=target_key_for(image.stem, image.stem),
                label=image.stem,
                detail=image.suffix.lower(),
                files=[image],
                aliases=(image.name, image.stem),
            )
        ]

    groups: dict[str, list[Path]] = {}
    for image in ordered:
        base = page_set_base_name(image.stem, piece_dir.name)
        groups.setdefault(base, []).append(image)

    candidates: list[TargetCandidate] = []
    for base, files in groups.items():
        files_sorted = sorted(files, key=natural_sort_key)
        suffix = files_sorted[0].suffix.lower()
        detail = f"{len(files_sorted)} pages" if len(files_sorted) > 1 else suffix
        aliases = (base, *(f.name for f in files_sorted), *(f.stem for f in files_sorted))
        candidates.append(
            TargetCandidate(
                key=target_key_for(base, piece_dir.name),
                label=base,
                detail=detail,
                files=files_sorted,
                aliases=aliases,
            )
        )
    return sorted(candidates, key=lambda candidate: natural_sort_key(candidate.files[0]))


def sheet_candidates(piece_dir: Path) -> list[TargetCandidate]:
    """Selectable PDF/image targets for a piece directory.

    PDFs take precedence over loose page images in the same directory (e.g. a
    PDF with the same score extracted as PNG pages), so the same score is not
    offered twice. Explicit image paths still process that image only.
    """
    pdfs = find_pdf_files(piece_dir)
    if pdfs:
        return [
            TargetCandidate(
                key=target_key_for(pdf.stem, pdf.stem),
                label=pdf.stem,
                detail=".pdf",
                files=[pdf],
                aliases=(pdf.name, pdf.stem),
            )
            for pdf in pdfs
        ]
    images = find_image_files(piece_dir)
    if not images:
        return []
    return group_image_pages(images, piece_dir)


@dataclass
class Sheet2XmlPaths:
    """Artifact layout for the sheet2xml stage.

    Authoritative inputs live in ``piece_dir``; every intermediate and final
    artifact goes under ``<piece_dir>/<target>/``:

        <work_dir>/
        ├── recognized_001.musicxml   # per-page homr output
        ├── recognized_002.musicxml
        ├── recognized.musicxml       # merged seam artifact (all pages)
        └── sheet2xml.report.json     # parameters/statistics report
    """

    piece_dir: Path
    work_dir: Path
    source_files: list[Path]
    source_kind: str
    target_key: str = ""

    @property
    def source_pdf(self) -> Path | None:
        if self.source_kind == "pdf" and self.source_files:
            return self.source_files[0]
        return None

    @property
    def source_images(self) -> list[Path]:
        if self.source_kind == "image":
            return list(self.source_files)
        return []

    @property
    def source_image(self) -> Path:
        if self.source_files:
            return self.source_files[0]
        return self.piece_dir / "source.png"

    @property
    def musicxml_path(self) -> Path:
        return self.work_dir / "recognized.musicxml"

    @property
    def midi_path(self) -> Path:
        return self.work_dir / "recognized.mid"

    def page_musicxml_path(self, index: int) -> Path:
        return self.work_dir / f"recognized_{index:03d}.musicxml"

    def page_musicxml_paths(self, page_count: int | None = None) -> list[Path]:
        if page_count is None:
            page_count = len(self.source_files)
        return [self.page_musicxml_path(i) for i in range(1, page_count + 1)]

    def prepped_page_path(self, index: int) -> Path:
        return self.work_dir / f"prepped_{index:03d}.png"

    def prepped_page_paths(self, page_count: int | None = None) -> list[Path]:
        if page_count is None:
            page_count = len(self.source_files)
        return [self.prepped_page_path(i) for i in range(1, page_count + 1)]

    @property
    def report_path(self) -> Path:
        return self.work_dir / "sheet2xml.report.json"

    @property
    def failed_report_path(self) -> Path:
        return self.work_dir / "sheet2xml.failed.report.json"

    @classmethod
    def _build(
        cls,
        piece_dir: Path,
        target_key: str,
        source_files: list[Path],
        source_kind: str,
        title: str,
        *,
        work_dir: Path | None = None,
        title_fallback: str | None = None,
    ) -> tuple["Sheet2XmlPaths", str]:
        if title:
            song_title = title
        elif title_fallback:
            song_title = title_fallback
        elif len(source_files) == 1:
            song_title = source_files[0].stem
        elif source_files:
            song_title = page_set_base_name(source_files[0].stem, piece_dir.name)
        else:
            song_title = piece_dir.name
        slugify_title(song_title)
        resolved_work_dir = (
            Path(work_dir).resolve()
            if work_dir is not None
            else (piece_dir / target_key).resolve()
        )
        paths = cls(
            piece_dir=piece_dir,
            work_dir=resolved_work_dir,
            source_files=[source.resolve() for source in source_files],
            source_kind=source_kind,
            target_key=target_key,
        )
        return paths, song_title

    @classmethod
    def from_target(
        cls,
        target: str | Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> tuple["Sheet2XmlPaths", str]:
        piece_dir, explicit_file = resolve_target_path(target)

        if explicit_file is not None:
            suffix = explicit_file.suffix.lower()
            if suffix not in SHEET_EXTENSIONS:
                raise ValueError(
                    f"Unsupported target file: {explicit_file.name} "
                    f"(expected a sheet image or PDF file: "
                    f"{', '.join(sorted(SHEET_EXTENSIONS))})"
                )
            source_kind = "pdf" if suffix == ".pdf" else "image"
            layout = explicit_target_layout(explicit_file)
            if layout is not None:
                layout_piece_dir, layout_work_dir, layout_key = layout
                return cls._build(
                    layout_piece_dir,
                    layout_key,
                    [explicit_file],
                    source_kind,
                    title or "",
                    work_dir=layout_work_dir,
                    title_fallback=layout_key,
                )
            target_key = target_key_for(explicit_file.stem, explicit_file.stem)
            return cls._build(
                piece_dir,
                target_key,
                [explicit_file],
                source_kind,
                title or "",
            )

        candidates = sheet_candidates(piece_dir)
        if not candidates:
            target_key = target_key_for(piece_dir.name, piece_dir.name)
            return cls._build(piece_dir, target_key, [], "none", title or "")

        selected = select_candidate(
            candidates,
            select=select,
            location=piece_dir,
            noun="targets",
        )
        source_kind = (
            "pdf" if selected.files[0].suffix.lower() == ".pdf" else "image"
        )
        return cls._build(
            piece_dir,
            selected.key,
            list(selected.files),
            source_kind,
            title or "",
            title_fallback=selected.label,
        )

    @classmethod
    def from_dir(
        cls,
        directory: Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> "Sheet2XmlPaths":
        paths, _ = cls.from_target(directory, title=title, select=select)
        return paths

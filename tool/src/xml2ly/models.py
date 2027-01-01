from __future__ import annotations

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

TOOL_NAME = "xml2ly"
MUSICXML_EXTENSIONS = {".musicxml", ".xml", ".mxl"}


def find_input_musicxml_files(directory: Path) -> list[Path]:
    """Find top-level MusicXML files in a directory in natural sort order."""
    if not directory.exists() or not directory.is_dir():
        return []
    files = [
        f
        for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() in MUSICXML_EXTENSIONS
    ]
    return sorted(files, key=natural_sort_key)


@dataclass
class Xml2LyPaths:
    """Artifact layout for the xml2ly stage.

    Authoritative inputs live in ``piece_dir``; every intermediate and final
    artifact goes under ``<piece_dir>/<target>/`` (a sibling directory named
    after the opaque target stem, e.g. ``Minuet in G (Book)/``):

        <work_dir>/
        ├── chunks/                   # segmented MusicXML chunks
        ├── lilypond_chunks/          # engraved LilyPond chunks
        ├── <title>.ly                # generated LilyPond score
        └── xml2ly.report.json        # parameters/statistics report
    """

    piece_dir: Path
    work_dir: Path
    source_musicxml: Path | None
    chunks_dir: Path
    lilypond_chunks_dir: Path
    output_path: Path
    target_key: str = ""

    @property
    def report_path(self) -> Path:
        return self.work_dir / "xml2ly.report.json"

    @property
    def failed_report_path(self) -> Path:
        return self.work_dir / "xml2ly.failed.report.json"

    @classmethod
    def _build(
        cls,
        piece_dir: Path,
        target_key: str,
        source_musicxml: Path | None,
        title: str,
        *,
        work_dir: Path | None = None,
        title_fallback: str | None = None,
    ) -> tuple["Xml2LyPaths", str]:
        if title:
            song_title = title
        elif title_fallback:
            song_title = title_fallback
        elif source_musicxml:
            song_title = source_musicxml.stem
        else:
            song_title = piece_dir.name
        basename = slugify_title(song_title)
        resolved_work_dir = (
            Path(work_dir).resolve()
            if work_dir is not None
            else (piece_dir / target_key).resolve()
        )
        paths = cls(
            piece_dir=piece_dir,
            work_dir=resolved_work_dir,
            source_musicxml=source_musicxml.resolve() if source_musicxml else None,
            chunks_dir=resolved_work_dir / "chunks",
            lilypond_chunks_dir=resolved_work_dir / "lilypond_chunks",
            output_path=resolved_work_dir / f"{basename}.ly",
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
    ) -> tuple["Xml2LyPaths", str]:
        piece_dir, explicit_file = resolve_target_path(target)

        if explicit_file is not None:
            if explicit_file.suffix.lower() not in MUSICXML_EXTENSIONS:
                raise ValueError(
                    f"Unsupported target file: {explicit_file.name} "
                    "(expected a .musicxml/.xml/.mxl file)"
                )
            layout = explicit_target_layout(explicit_file)
            if layout is not None:
                layout_piece_dir, layout_work_dir, layout_key = layout
                return cls._build(
                    layout_piece_dir,
                    layout_key,
                    explicit_file,
                    title or "",
                    work_dir=layout_work_dir,
                    title_fallback=layout_key,
                )
            target_key = target_key_for(explicit_file.stem, explicit_file.stem)
            return cls._build(
                piece_dir,
                target_key,
                explicit_file,
                title or "",
            )

        musicxml_files = find_input_musicxml_files(piece_dir)
        if not musicxml_files:
            target_key = target_key_for(piece_dir.name, piece_dir.name)
            return cls._build(piece_dir, target_key, None, title or "")

        candidates = [
            TargetCandidate(
                key=target_key_for(xml.stem, xml.stem),
                label=xml.stem,
                detail=xml.suffix.lower(),
                files=[xml],
                aliases=(xml.name, xml.stem),
            )
            for xml in musicxml_files
        ]
        selected = select_candidate(
            candidates,
            select=select,
            location=piece_dir,
            noun="targets",
        )
        musicxml = selected.files[0]
        return cls._build(
            piece_dir,
            selected.key,
            musicxml,
            title or "",
        )

    @classmethod
    def from_dir(
        cls,
        directory: Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> "Xml2LyPaths":
        paths, _ = cls.from_target(directory, title=title, select=select)
        return paths

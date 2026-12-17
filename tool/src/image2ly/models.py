from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# Generic image-file discovery lives in the shared core (music2ly.models);
# re-exported here for backward compatibility with existing imports.
from music2ly.models import (  # noqa: F401
    IMAGE_EXTENSIONS,
    find_image_files,
    natural_sort_key,
    slugify_title,
)
from music2ly.targets import (
    TargetCandidate,
    group_image_pages,
    resolve_target_path,
    select_candidate,
    target_key_for,
)

TOOL_NAME = "image2ly"


@dataclass
class ImagePaths:
    """Artifact layout for the image2ly pipeline.

    Authoritative page images live in ``piece_dir``; every intermediate and
    generated score goes under ``<piece_dir>/<target>/`` (a sibling directory
    named after the opaque target stem).
    """

    piece_dir: Path
    work_dir: Path
    source_images: list[Path]
    musicxml_path: Path
    chunks_dir: Path
    lilypond_chunks_dir: Path
    output_path: Path
    target_key: str = ""

    @property
    def source_image(self) -> Path:
        """Single image alias for backward compatibility."""
        if self.source_images:
            return self.source_images[0]
        return self.piece_dir / "source.png"

    @property
    def page_musicxml_paths(self) -> list[Path]:
        """Paths to per-page recognized MusicXML files."""
        if len(self.source_images) <= 1:
            return [self.musicxml_path]
        return [
            self.work_dir / f"recognized_{i + 1:03d}.musicxml"
            for i in range(len(self.source_images))
        ]

    @classmethod
    def from_target(
        cls,
        target: str | Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> tuple["ImagePaths", str]:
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
        basename = slugify_title(song_title)
        work_dir = (piece_dir / target_key).resolve()
        paths = cls(
            piece_dir=piece_dir,
            work_dir=work_dir,
            source_images=images,
            musicxml_path=work_dir / "recognized.musicxml",
            chunks_dir=work_dir / "chunks",
            lilypond_chunks_dir=work_dir / "lilypond_chunks",
            output_path=work_dir / f"{basename}.ly",
            target_key=target_key,
        )
        return paths, song_title

    @classmethod
    def from_title(
        cls,
        title: str,
        image_path: Path | None = None,
        *,
        select: str | int | None = None,
    ) -> "ImagePaths":
        target = image_path if image_path is not None else title
        paths, _ = cls.from_target(target, title=title, select=select)
        return paths

    @classmethod
    def from_dir(
        cls,
        directory: Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> "ImagePaths":
        paths, _ = cls.from_target(directory, title=title, select=select)
        return paths

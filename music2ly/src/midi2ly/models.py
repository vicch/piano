from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from music2ly.models import (
    MIDI_EXTENSIONS,
    find_midi_files,
    slugify_title,
)


def find_input_midi_files(directory: Path) -> list[Path]:
    """MIDI input discovery for a project directory.

    Like find_midi_files, but when several MIDIs are present it skips the
    LilyPond-produced MIDI export (stem equal to the directory name, written
    when compiling <title>.ly), so re-running the pipeline on a finished
    project still finds the original input instead of raising the
    one-MIDI-per-project ambiguity error.
    """
    midis = find_midi_files(directory)
    if len(midis) > 1:
        inputs = [m for m in midis if m.stem != directory.name]
        if inputs:
            return inputs
    return midis


@dataclass
class MidiPaths:
    """Artifact layout for the midi2ly pipeline under a target directory (e.g. output/<title>/).

    One project dir holds exactly one MIDI file (the starting input) plus
    every intermediate and final artifact:

        <work_dir>/
        ├── <song>.mid                # starting MIDI input (provided by the user)
        ├── structured.musicxml       # structured MusicXML from MuseScore
        ├── chunks/                   # segmented MusicXML chunks
        ├── lilypond_chunks/          # engraved LilyPond chunks
        └── <title>.ly                # final merged LilyPond score
    """

    work_dir: Path
    source_midi: Path | None
    musicxml_path: Path
    chunks_dir: Path
    lilypond_chunks_dir: Path
    output_path: Path

    @classmethod
    def resolve_target(
        cls,
        target: str | Path,
        *,
        title: str | None = None,
        output_root: Path = Path("output"),
    ) -> tuple[Path, str, Path | None]:
        """Resolve a target directory, MIDI file, or name into (work_dir, title, midi).

        Mirrors image2ly target resolution:
          1. Existing directory -> the MIDI file inside it is the input.
          2. Existing MIDI file -> output/<title>/ is the work dir (the file is
             copied in by the pipeline, exactly like image2ly copies images).
          3. Bare name/title -> output/<name>/ (created if needed).
        """
        target_path = Path(target)

        # 1. Target is an existing directory
        if target_path.is_dir():
            work_dir = target_path.resolve()
            song_title = title or target_path.name
            midis = find_input_midi_files(work_dir)
            _reject_multiple_midis(midis, work_dir)
            return work_dir, song_title, (midis[0] if midis else None)

        # 2. Target is an existing MIDI file
        if target_path.is_file() and target_path.suffix.lower() in MIDI_EXTENSIONS:
            song_title = title or target_path.stem
            basename = slugify_title(song_title)
            # If the file is already in output_root/<basename>, use that as work_dir
            if target_path.parent.name == basename or target_path.parent == (output_root / basename).resolve():
                work_dir = target_path.parent.resolve()
                midis = find_input_midi_files(work_dir)
                _reject_multiple_midis(midis, work_dir)
                return work_dir, song_title, (midis[0] if midis else target_path.resolve())
            work_dir = (output_root / basename).resolve()
            work_dir.mkdir(parents=True, exist_ok=True)
            return work_dir, song_title, target_path.resolve()

        # 3. Target is a name/title or sub-dir relative to output_root
        song_title = title or str(target)
        basename = slugify_title(song_title)
        sub_dir = (output_root / basename).resolve()
        if not sub_dir.exists() and (output_root / str(target)).resolve().exists():
            sub_dir = (output_root / str(target)).resolve()

        sub_dir.mkdir(parents=True, exist_ok=True)
        midis = find_input_midi_files(sub_dir)
        _reject_multiple_midis(midis, sub_dir)
        return sub_dir, song_title, (midis[0] if midis else None)

    @classmethod
    def from_target(
        cls,
        target: str | Path,
        *,
        title: str | None = None,
        output_root: Path = Path("output"),
    ) -> tuple["MidiPaths", str]:
        work_dir, song_title, midi = cls.resolve_target(
            target, title=title, output_root=output_root
        )

        from music2ly.lilypond import _derive_sequence

        # Extract sequence from song_title if present, or from the MIDI file name
        match = re.search(r"\(([^)]+)\)", song_title)
        if match:
            title_clean = song_title[:match.start()].strip()
            sequence = match.group(1).strip()
        else:
            title_clean = song_title.strip()
            sequence = _derive_sequence(midi) if midi else ""

        if sequence:
            display_title = f"{title_clean} ({sequence})"
        else:
            display_title = title_clean

        basename = slugify_title(display_title)
        paths = cls(
            work_dir=work_dir,
            source_midi=midi,
            musicxml_path=work_dir / "structured.musicxml",
            chunks_dir=work_dir / "chunks",
            lilypond_chunks_dir=work_dir / "lilypond_chunks",
            output_path=work_dir / f"{basename}.ly",
        )
        return paths, title_clean

    @classmethod
    def from_title(
        cls,
        title: str,
        midi_path: Path | None = None,
        *,
        output_root: Path = Path("output"),
    ) -> "MidiPaths":
        target = midi_path if midi_path is not None else title
        paths, _ = cls.from_target(target, title=title, output_root=output_root)
        return paths

    @classmethod
    def from_dir(
        cls,
        directory: Path,
        *,
        title: str | None = None,
    ) -> "MidiPaths":
        paths, _ = cls.from_target(directory, title=title)
        return paths


def _reject_multiple_midis(midis: list[Path], work_dir: Path) -> None:
    """A project holds exactly one MIDI input; ambiguity is an error, not a guess."""
    if len(midis) > 1:
        names = ", ".join(m.name for m in midis)
        raise ValueError(
            f"Multiple MIDI files found in {work_dir}: {names}. "
            "Keep exactly one MIDI file per project directory."
        )

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pianocore.models import (
    MIDI_EXTENSIONS,
    find_midi_files,
    slugify_title,
)
from pianocore.targets import (
    TargetCandidate,
    explicit_target_layout,
    resolve_target_path,
    select_candidate,
    target_key_for,
)

TOOL_NAME = "midi2ly"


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
    """Artifact layout for the midi2ly stage.

    Authoritative inputs live in ``piece_dir``; every intermediate and final
    artifact goes under ``<piece_dir>/<target>/`` (a sibling directory named
    after the opaque target stem, e.g. ``Minuet in G (Book)/``):

        <work_dir>/
        ├── cleaned.mid               # only when cleaning ran
        ├── structured.musicxml       # structured MusicXML from MuseScore
        ├── chunks/                   # segmented MusicXML chunks
        ├── lilypond_chunks/          # engraved LilyPond chunks
        ├── <title>.ly                # generated LilyPond score
        └── midi2ly.report.json       # parameters/statistics report
    """

    piece_dir: Path
    work_dir: Path
    source_midi: Path | None
    musicxml_path: Path
    chunks_dir: Path
    lilypond_chunks_dir: Path
    output_path: Path
    target_key: str = ""

    @property
    def cleaned_midi_path(self) -> Path:
        return self.work_dir / "cleaned.mid"

    @property
    def report_path(self) -> Path:
        return self.work_dir / "midi2ly.report.json"

    @property
    def failed_report_path(self) -> Path:
        return self.work_dir / "midi2ly.failed.report.json"

    @classmethod
    def _build(
        cls,
        piece_dir: Path,
        target_key: str,
        source_midi: Path | None,
        title: str,
        *,
        work_dir: Path | None = None,
        title_fallback: str | None = None,
    ) -> tuple["MidiPaths", str]:
        if title:
            song_title = title
        elif title_fallback:
            song_title = title_fallback
        elif source_midi:
            song_title = source_midi.stem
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
            source_midi=source_midi.resolve() if source_midi else None,
            musicxml_path=resolved_work_dir / "structured.musicxml",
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
    ) -> tuple["MidiPaths", str]:
        piece_dir, explicit_file = resolve_target_path(target)

        if explicit_file is not None:
            if explicit_file.suffix.lower() not in MIDI_EXTENSIONS:
                raise ValueError(
                    f"Unsupported target file: {explicit_file.name} "
                    "(expected a .mid/.midi file)"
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

        midis = find_input_midi_files(piece_dir)
        if not midis:
            target_key = target_key_for(piece_dir.name, piece_dir.name)
            return cls._build(piece_dir, target_key, None, title or "")

        ly_files = sorted(
            (p for p in piece_dir.iterdir() if p.is_file() and p.suffix.lower() == ".ly"),
            key=lambda p: p.name.lower(),
        )
        candidates = []
        for midi in midis:
            paired = next((ly for ly in ly_files if ly.stem == midi.stem), None)
            candidates.append(
                TargetCandidate(
                    key=target_key_for(midi.stem, midi.stem),
                    label=midi.stem,
                    detail=".mid, .ly" if paired else ".mid",
                    files=[midi] + ([paired] if paired else []),
                    aliases=(midi.name, midi.stem),
                )
            )
        selected = select_candidate(
            candidates,
            select=select,
            location=piece_dir,
            noun="targets",
        )
        midi = selected.files[0]
        return cls._build(
            piece_dir,
            selected.key,
            midi,
            title or "",
        )

    @classmethod
    def from_dir(
        cls,
        directory: Path,
        *,
        title: str | None = None,
        select: str | int | None = None,
    ) -> "MidiPaths":
        paths, _ = cls.from_target(directory, title=title, select=select)
        return paths

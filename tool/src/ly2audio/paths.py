from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ly2audio.models import find_files
from pianocore.targets import (
    TargetCandidate,
    explicit_target_layout,
    resolve_target_path,
    select_candidate,
    target_key_for,
)

MIDI_EXTENSIONS = {".mid", ".midi"}
LY_EXTENSIONS = {".ly"}


@dataclass
class PiecePaths:
    """Inputs and artifacts of one ly2audio stage target.

    The piece directory holds the authoritative read-only inputs; every
    generated artifact lives under ``<piece_dir>/<target>/`` (a sibling
    directory named after the opaque target stem):
        <target>.expressive.mid   # performance (intermediate)
        <target>.wav              # rendered audio (intermediate)
        <target>.mp3              # final encoding
        ly2audio.report.json      # stage report
    """

    piece_dir: Path
    work_dir: Path
    title: str
    midi_path: Path
    ly_path: Path | None
    stem: str = ""
    target_key: str = ""

    @property
    def expressive_midi(self) -> Path:
        return self.work_dir / f"{self.stem}.expressive.mid"

    @property
    def wav_path(self) -> Path:
        return self.work_dir / f"{self.stem}.wav"

    @property
    def mp3_path(self) -> Path:
        return self.work_dir / f"{self.stem}.mp3"

    @property
    def report_path(self) -> Path:
        return self.work_dir / "ly2audio.report.json"

    @property
    def failed_report_path(self) -> Path:
        return self.work_dir / "ly2audio.failed.report.json"

    @property
    def artifacts(self) -> dict[str, Path]:
        return {
            "perform": self.expressive_midi,
            "render": self.wav_path,
            "encode": self.mp3_path,
        }


def _matching_ly(midi: Path, ly_files: list[Path]) -> Path | None:
    for ly in ly_files:
        if ly.stem == midi.stem:
            return ly
    return ly_files[0] if len(ly_files) == 1 else None


def _candidate_for(midi: Path, ly_files: list[Path]) -> TargetCandidate:
    ly = _matching_ly(midi, ly_files)
    detail = ".mid, .ly" if ly else ".mid"
    aliases = (midi.name, midi.stem)
    if ly is not None:
        aliases += (ly.name, ly.stem)
    return TargetCandidate(
        key=target_key_for(midi.stem, midi.stem),
        label=midi.stem,
        detail=detail,
        files=[midi] + ([ly] if ly else []),
        aliases=aliases,
    )


def resolve_target(
    target: str | Path,
    *,
    title: str | None = None,
    select: str | int | None = None,
) -> PiecePaths:
    """Resolve a piece directory, MIDI/LilyPond file, or bare name into paths."""
    piece_dir, explicit_file = resolve_target_path(target)

    if explicit_file is not None:
        input_dir = explicit_file.parent.resolve()
        ly_files = find_files(input_dir, LY_EXTENSIONS)
        layout = explicit_target_layout(explicit_file)
        suffix = explicit_file.suffix.lower()
        if suffix in MIDI_EXTENSIONS:
            midi_path = explicit_file
            matched_ly = _matching_ly(midi_path, ly_files) if ly_files else None
        elif suffix in LY_EXTENSIONS:
            midis = [
                m for m in find_files(input_dir, MIDI_EXTENSIONS)
                if m.stem == explicit_file.stem
            ]
            if not midis:
                raise ValueError(
                    f"No MIDI file found next to {explicit_file.name} in {input_dir}"
                )
            midi_path = midis[0]
            matched_ly = explicit_file
        else:
            raise ValueError(
                f"Unsupported target file: {explicit_file.name} "
                f"(expected a MIDI or LilyPond file)"
            )
        if layout is not None:
            piece_dir, layout_work_dir, target_key = layout
        else:
            layout_work_dir = None
            target_key = target_key_for(midi_path.stem, midi_path.stem)
    else:
        layout_work_dir = None
        ly_files = find_files(piece_dir, LY_EXTENSIONS)
        midis = find_files(piece_dir, MIDI_EXTENSIONS)
        if not midis:
            raise ValueError(
                f"No MIDI file found in {piece_dir.resolve()}. Compile the LilyPond "
                "score first (lilypond <score>.ly) to produce one."
            )
        candidates = [_candidate_for(midi, ly_files) for midi in midis]
        selected = select_candidate(
            candidates,
            select=select,
            location=piece_dir,
            noun="targets",
        )
        midi_path = selected.files[0]
        matched_ly = selected.files[1] if len(selected.files) > 1 else None
        target_key = selected.key

    song_title = title or target_key
    basename = _safe_name(song_title)
    if not basename:
        raise ValueError("Title must contain at least one usable character")
    work_dir = (
        layout_work_dir.resolve()
        if layout_work_dir is not None
        else (piece_dir / target_key).resolve()
    )
    return PiecePaths(
        piece_dir=piece_dir,
        work_dir=work_dir,
        title=song_title,
        midi_path=midi_path.resolve(),
        ly_path=matched_ly.resolve() if matched_ly else None,
        stem=basename,
        target_key=target_key,
    )


def _safe_name(title: str) -> str:
    name = re.sub(r'[/\\:\0<>"|?*]', "", title.strip())
    return name.strip(". ")

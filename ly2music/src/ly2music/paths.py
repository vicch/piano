from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ly2music.models import find_files, natural_sort_key

MIDI_EXTENSIONS = {".mid", ".midi"}
LY_EXTENSIONS = {".ly"}
# A bare name or a path that does not exist is also looked up under these roots.
SEARCH_ROOTS = (
    Path("."),
    Path("music"),
    Path("song"),
    Path("output"),
    Path("../music"),
    Path("../song"),
)


@dataclass
class PiecePaths:
    """Inputs and artifacts of one piece.

    work_dir holds every artifact:
        <title>.expressive.mid   # performance (perform)
        <title>.wav               # rendered audio (render)
        <title>.mp3               # final encoding (encode)
    """

    work_dir: Path
    title: str
    midi_path: Path
    ly_path: Path | None
    stem: str = ""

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
    def artifacts(self) -> dict[str, Path]:
        return {
            "perform": self.expressive_midi,
            "render": self.wav_path,
            "encode": self.mp3_path,
        }


def resolve_target(
    target: str | Path,
    *,
    title: str | None = None,
    output_root: Path = Path("output"),
) -> PiecePaths:
    """Resolve a piece directory, MIDI file, or bare name into its paths."""
    target = str(target).strip().strip('"').strip("/")
    if not target:
        raise ValueError("Target must not be empty")

    candidates = [Path(target)] + [root / target for root in SEARCH_ROOTS]
    directory = next((c for c in candidates if c.is_dir()), None)
    midi_file = next(
        (c for c in candidates if c.is_file() and c.suffix.lower() in MIDI_EXTENSIONS),
        None,
    )

    if directory is not None:
        midis = find_files(directory, MIDI_EXTENSIONS)
        if not midis:
            raise ValueError(
                f"No MIDI file found in {directory.resolve()}. Compile the LilyPond "
                "score first (lilypond <score>.ly) to produce one."
            )
        ly_files = find_files(directory, LY_EXTENSIONS)
        song_title = title or directory.name
    elif midi_file is not None:
        midis = [midi_file]
        ly_files = find_files(midi_file.parent, LY_EXTENSIONS)
        song_title = title or midi_file.stem.split(" (")[0].strip() or midi_file.stem
    else:
        searched = ", ".join(str(c) for c in candidates[:2])
        raise ValueError(
            f"Piece not found: {target!r} (looked at {searched}, music/, song/)"
        )

    midi_path = _pick_midi(midis, ly_files)
    ly_path = _matching_ly(midi_path, ly_files)
    return _build(midi_path, ly_path, song_title, output_root)


def _pick_midi(midis: list[Path], ly_files: list[Path]) -> Path:
    if len(midis) > 1:
        paired = [m for m in midis if _matching_ly(m, ly_files) is not None]
        if len(paired) == 1:
            return paired[0]
        names = ", ".join(m.name for m in midis)
        raise ValueError(f"Multiple MIDI files found: {names}. Keep exactly one per piece.")
    return midis[0]


def _matching_ly(midi: Path, ly_files: list[Path]) -> Path | None:
    for ly in ly_files:
        if ly.stem == midi.stem:
            return ly
    return ly_files[0] if len(ly_files) == 1 else None


def _build(
    midi_path: Path, ly_path: Path | None, title: str, output_root: Path
) -> PiecePaths:
    basename = _safe_name(title)
    if not basename:
        raise ValueError("Title must contain at least one usable character")
    work_dir = (output_root / basename).resolve()
    return PiecePaths(
        work_dir=work_dir,
        title=title,
        midi_path=midi_path.resolve(),
        ly_path=ly_path.resolve() if ly_path else None,
        stem=basename,
    )


def _safe_name(title: str) -> str:
    import re

    name = re.sub(r'[/\\:\0<>"|?*]', "", title.strip())
    return name.strip(". ")

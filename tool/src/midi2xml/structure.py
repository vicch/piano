"""MIDI -> MusicXML structuring via MuseScore CLI.

MuseScore's MIDI importer does what music21 cannot for piano transcriptions:
real tempo/time-signature inference, hand assignment across two staves,
polyphonic voice splitting, beat-aligned beaming, and tuplet detection.

We invoke the `mscore` binary as a subprocess and let it write MusicXML
(`structured.musicxml`), which is also parsed with music21 to report measure
counts and hand parts.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from music21 import converter, stream

DEFAULT_MSCORE_PATHS = (
    "/Applications/MuseScore 4.app/Contents/MacOS/mscore",
    "/Applications/MuseScore 3.app/Contents/MacOS/mscore",
)

_MIDI_OPS_DIR = Path(tempfile.gettempdir()) / "midi2xml"

_WINDOWS_MSCORE_EXES = (
    ("MuseScore 4", "bin", "MuseScore4.exe"),
    ("MuseScore 4", "bin", "mscore.exe"),
    ("MuseScore 3", "bin", "MuseScore3.exe"),
    ("MuseScore 3", "bin", "mscore.exe"),
)


class MuseScoreNotFound(RuntimeError):
    pass


def _windows_mscore_paths() -> list[Path]:
    """Windows install candidates: per-machine Program Files and per-user LOCALAPPDATA."""
    roots = (
        os.environ.get("ProgramFiles", ""),
        os.environ.get("ProgramFiles(x86)", ""),
        os.environ.get("ProgramW6432", ""),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"),
    )
    return [Path(root, *rel) for root in roots if root for rel in _WINDOWS_MSCORE_EXES]


def resolve_mscore_binary(override: str | None = None) -> Path:
    if override:
        path = Path(override)
        if not path.exists():
            raise MuseScoreNotFound(f"MSCORE_BIN points to missing file: {override}")
        return path

    env = os.environ.get("MSCORE_BIN", "").strip()
    if env:
        path = Path(env)
        if not path.exists():
            raise MuseScoreNotFound(f"MSCORE_BIN points to missing file: {env}")
        return path

    on_path = (
        shutil.which("mscore")
        or shutil.which("musescore")
        or shutil.which("MuseScore4")
        or shutil.which("MuseScore3")
    )
    if on_path:
        return Path(on_path)

    for candidate in DEFAULT_MSCORE_PATHS:
        if Path(candidate).exists():
            return Path(candidate)

    for candidate in _windows_mscore_paths():
        if candidate.exists():
            return candidate

    raise MuseScoreNotFound(
        "Could not locate the MuseScore binary. Install MuseScore "
        "(macOS: brew install --cask musescore; Windows: the installer from "
        "musescore.org; Linux: apt install musescore) or set MSCORE_BIN."
    )


@dataclass
class StructureResult:
    musicxml_path: Path
    measure_count: int
    treble: stream.Part
    bass: stream.Part
    command: list[str] = field(default_factory=list)


def resolve_midi_ops_file(
    explicit: str | Path | None = None, *, measures_2x_less: bool = True
) -> Path | None:
    """MuseScore MIDI import operations file to pass via `-M`, or None.

    An explicit file (Config.midi_ops_file / MSCORE_MIDI_OPS) wins. Otherwise a
    generated file pins <MeasureCount2xLess>true</MeasureCount2xLess>: MuseScore
    then treats its detected beat as half its length (eighth instead of quarter),
    halving note values and tempo. Without it, beat detection on transcription
    MIDIs tends to lock onto the fastest pulse (e.g. an 86 bpm waltz imported as
    173 bpm with quarter-note arpeggios spread over two measures). The operation
    only applies to MuseScore's human-performance path; quantized MIDI is
    unaffected by it.
    """
    if explicit:
        path = Path(explicit)
        if not path.exists():
            raise FileNotFoundError(f"MIDI import operations file not found: {path}")
        return path
    if not measures_2x_less:
        return None
    ops_path = _MIDI_OPS_DIR / "midi_ops_2x_less.musicxml"
    ops_path.parent.mkdir(parents=True, exist_ok=True)
    ops_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<MidiOptions>\n"
        "  <MeasureCount2xLess>true</MeasureCount2xLess>\n"
        "</MidiOptions>\n",
        encoding="utf-8",
    )
    return ops_path


def _mscore_command(
    binary: Path,
    musicxml_path: Path,
    midi_path: Path,
    midi_ops_file: Path | None,
) -> list[str]:
    command = [str(binary)]
    if midi_ops_file is not None:
        command += ["-M", str(midi_ops_file)]
    command += ["-o", str(musicxml_path), str(midi_path)]
    return command


def midi_to_musicxml(
    midi_path: Path,
    musicxml_path: Path,
    *,
    mscore_bin: str | None = None,
    timeout: float = 120.0,
    midi_ops_file: Path | None = None,
) -> StructureResult:
    binary = resolve_mscore_binary(mscore_bin)
    musicxml_path.parent.mkdir(parents=True, exist_ok=True)

    command = _mscore_command(binary, musicxml_path, midi_path, midi_ops_file)
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0 or not musicxml_path.exists():
        raise RuntimeError(
            f"mscore failed (exit {proc.returncode}). stderr:\n{proc.stderr[-2000:]}"
        )

    score = converter.parse(str(musicxml_path))
    parts = list(score.parts)
    if not parts:
        raise RuntimeError(f"MuseScore output has no parts: {musicxml_path}")

    # MuseScore exports a single Piano <score-part> with <staves>2</staves>;
    # music21 splits it on read into two Parts. Fall back to duplicating if
    # only a single part is present.
    if len(parts) >= 2:
        treble, bass = parts[0], parts[1]
    else:
        treble = bass = parts[0]

    measure_count = max(
        len(list(treble.getElementsByClass("Measure"))),
        len(list(bass.getElementsByClass("Measure"))),
    )

    return StructureResult(
        musicxml_path=musicxml_path,
        measure_count=measure_count,
        treble=treble,
        bass=bass,
        command=command,
    )

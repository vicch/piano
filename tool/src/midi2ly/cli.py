from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pianocore.config import Config
from pianocore.console import err

from midi2ly.models import MidiPaths
from midi2ly.pipeline import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="midi2ly",
        description=(
            "midi2ly stage: convert a MIDI piano file to LilyPond via optional "
            "MIDI cleaning, MuseScore structuring, MusicXML chunking and "
            "deterministic LilyPond translation."
        ),
    )
    target = parser.add_argument_group("target options")
    target.add_argument(
        "target",
        help="Piece directory under sheet/ containing a MIDI file, or path to a .mid/.midi file",
    )
    target.add_argument(
        "--title",
        "-t",
        default=None,
        help="Song title override (default: opaque target name, e.g. MIDI file stem)",
    )
    target.add_argument(
        "--select",
        default=None,
        help="Target name, stem, or 1-based index when a piece has multiple MIDI inputs",
    )

    cleaning = parser.add_argument_group("cleaning tuning")
    cleaning.add_argument(
        "--clean",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Run MIDI cleaning before structuring (default: auto - on when a "
            "sibling audio2midi.report.json is successful and its transcribed.mid "
            "hash matches the input; off otherwise)"
        ),
    )
    cleaning.add_argument(
        "--merge-gap-ms",
        type=float,
        default=30.0,
        help="Merge same-pitch notes separated by a gap under this threshold; overlaps always merge (default: 30 ms)",
    )
    cleaning.add_argument(
        "--min-note-ms",
        type=float,
        default=30.0,
        help="Drop notes shorter than this after cleaning (default: 30 ms)",
    )

    structuring = parser.add_argument_group("structuring and engraving tuning")
    structuring.add_argument(
        "--chunk-seconds",
        type=float,
        default=20.0,
        help="Target seconds per MusicXML chunk (default: 20)",
    )
    structuring.add_argument(
        "--midi-ops",
        type=Path,
        default=None,
        help=(
            "MuseScore MIDI import operations file passed via -M (default: generated "
            "from --midi-measures-2x-less; env MSCORE_MIDI_OPS overrides)"
        ),
    )
    structuring.add_argument(
        "--midi-measures-2x-less",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Treat MuseScore's detected beat as half its value (eighth notes instead "
            "of quarter notes, halved tempo) when structuring MIDI (default: on)"
        ),
    )

    environment = parser.add_argument_group("environment and config")
    environment.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path to .env file (default: .env discovered from the working directory)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config = Config.load(
            env_file=args.env_file,
            chunk_seconds=args.chunk_seconds,
            midi_ops_file=args.midi_ops,
            midi_measures_2x_less=args.midi_measures_2x_less,
        )
        paths, title = MidiPaths.from_target(
            args.target, title=args.title, select=args.select
        )
        run_pipeline(
            paths,
            config,
            title=title,
            select=args.select,
            title_source="flag" if args.title else "derived",
            clean=args.clean,
            merge_gap_ms=args.merge_gap_ms,
            min_note_ms=args.min_note_ms,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        err(f"Error: {exc}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

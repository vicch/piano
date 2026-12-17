from __future__ import annotations

import argparse
import sys
from pathlib import Path

from music2ly.config import Config

from midi2ly.models import MidiPaths
from midi2ly.pipeline import ALL_STEPS, run_pipeline


def parse_steps(raw: str) -> set[str]:
    if raw == "all":
        return {"all"}
    steps = {s.strip() for s in raw.split(",") if s.strip()}
    unknown = steps - set(ALL_STEPS)
    if unknown:
        raise argparse.ArgumentTypeError(
            f"Unknown steps: {unknown}. Valid: {', '.join(ALL_STEPS)}, all"
        )
    return steps


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert a MIDI piano file to LilyPond sheet music.",
    )
    parser.add_argument(
        "target",
        help="Piece directory under sheet/ containing a MIDI file, or path to a .mid/.midi file",
    )
    parser.add_argument(
        "--title",
        "-t",
        default=None,
        help="Song title override (default: opaque target name, e.g. MIDI file stem)",
    )
    parser.add_argument(
        "--select",
        default=None,
        help="Target name, stem, or 1-based index when a piece has multiple MIDI inputs",
    )
    parser.add_argument(
        "--chunk-seconds",
        type=float,
        default=20.0,
        help="Target seconds per MusicXML chunk (default: 20)",
    )
    parser.add_argument(
        "--midi-ops",
        type=Path,
        default=None,
        help="MuseScore MIDI import operations file passed via -M (default: generated "
        "from --midi-measures-2x-less; env MSCORE_MIDI_OPS overrides)",
    )
    parser.add_argument(
        "--midi-measures-2x-less",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Treat MuseScore's detected beat as half its value (eighth notes instead "
        "of quarter notes, halved tempo) when structuring MIDI; fixes transcription "
        "MIDIs whose detected beat is the fastest pulse. Disable for MIDI whose "
        "detected beat is already the notated beat (default: on)",
    )
    parser.add_argument(
        "--steps",
        type=parse_steps,
        default={"all"},
        help=f"Comma-separated steps to run, or 'all' (default). Steps: {', '.join(ALL_STEPS)}",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip steps whose output artifacts already exist",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path to .env file (default: .env in current directory)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    config = Config.load(
        env_file=args.env_file,
        chunk_seconds=args.chunk_seconds,
        midi_ops_file=args.midi_ops,
        midi_measures_2x_less=args.midi_measures_2x_less,
    )

    try:
        paths, title = MidiPaths.from_target(
            args.target, title=args.title, select=args.select
        )
        run_pipeline(
            paths,
            config,
            title=title,
            steps=args.steps,
            resume=args.resume,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

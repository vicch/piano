from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pianocore.config import Config
from pianocore.console import err

from audio2midi.models import AudioPaths
from audio2midi.pipeline import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="audio2midi",
        description=(
            "audio2midi stage: convert solo-piano audio (or a YouTube URL) to raw "
            "MIDI via MuScriptor transcription. Output is transcribed.mid plus "
            "audio2midi.report.json; run midi2xml for cleaning and structuring, "
            "then xml2ly for LilyPond."
        ),
    )
    target = parser.add_argument_group("target options")
    target.add_argument(
        "target",
        help=(
            "Piece directory under sheet/ containing an audio file, path to an "
            "audio file (.mp3/.wav/.flac/.m4a/.ogg), or a YouTube URL"
        ),
    )
    target.add_argument(
        "--title",
        "-t",
        default=None,
        help="Song title override (default: opaque target name, e.g. file stem)",
    )
    target.add_argument(
        "--select",
        default=None,
        help="Target name, stem, or 1-based index when a piece has multiple audio files",
    )

    tuning = parser.add_argument_group("transcription tuning")
    tuning.add_argument(
        "--model",
        default=None,
        help="MuScriptor model size: small, medium, large (default: MUSCRIPTOR_MODEL env or large)",
    )
    tuning.add_argument(
        "--instruments",
        default=None,
        help=(
            "MuScriptor --instruments value; empty string disables conditioning "
            "(default: MUSCRIPTOR_INSTRUMENTS env or acoustic_piano)"
        ),
    )
    tuning.add_argument(
        "--bpm",
        type=float,
        default=None,
        help="Forward --bpm to MuScriptor (override detected tempo); unset by default",
    )
    tuning.add_argument(
        "--beats-per-bar",
        type=int,
        default=None,
        help="Forward --beats-per-bar to MuScriptor (override detected meter); unset by default",
    )
    tuning.add_argument(
        "--first-downbeat",
        type=float,
        default=None,
        help="Forward --first-downbeat to MuScriptor (seconds of a bar line); unset by default",
    )
    tuning.add_argument(
        "--quantize",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Forward --quantize/--no-quantize to MuScriptor; unset by default "
            "(MuScriptor keeps its detected tempo map without quantization)"
        ),
    )
    tuning.add_argument(
        "--grid",
        type=int,
        default=None,
        help="Forward --grid to MuScriptor (quantize grid steps per beat, 1-32); unset by default",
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
            muscriptor_model=args.model,
            muscriptor_instruments=args.instruments,
        )
        paths, title = AudioPaths.from_target(
            args.target, title=args.title, select=args.select
        )
        run_pipeline(
            paths,
            config,
            title=title,
            select=args.select,
            title_source="flag" if args.title else "derived",
            bpm=args.bpm,
            beats_per_bar=args.beats_per_bar,
            first_downbeat=args.first_downbeat,
            quantize=args.quantize,
            grid=args.grid,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        err(f"Error: {exc}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

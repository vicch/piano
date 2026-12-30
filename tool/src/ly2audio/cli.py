from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from pianocore.config import Config
from pianocore.console import err

from ly2audio.paths import resolve_target
from ly2audio.pipeline import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ly2audio",
        description=(
            "ly2audio stage: convert a LilyPond score and its MIDI file into an "
            "expressive solo piano MP3 (score interpretation, performance engine, "
            "sampled renderer) and write ly2audio.report.json."
        ),
    )
    target = parser.add_argument_group("target options")
    target.add_argument(
        "target",
        help="Piece directory under sheet/ with a .mid and .ly, a .mid/.ly file, or a bare piece name",
    )
    target.add_argument(
        "--title",
        "-t",
        default=None,
        help="Title override (default: opaque target name, e.g. MIDI file stem)",
    )
    target.add_argument(
        "--select",
        default=None,
        help="Target name, stem, or 1-based index when a piece has multiple inputs",
    )

    tuning = parser.add_argument_group("performance and rendering tuning")
    tuning.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed of the performance (default: 1847)",
    )
    tuning.add_argument(
        "--tempo",
        type=float,
        default=None,
        help="Base tempo in BPM, overriding the score's tempo marking (default: score tempo)",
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
    try:
        args = build_parser().parse_args(argv)
        config = Config.load(env_file=args.env_file, seed=args.seed)
        paths = resolve_target(args.target, title=args.title, select=args.select)
        run_pipeline(
            paths,
            config,
            tempo=args.tempo,
            select=args.select,
            title_source="flag" if args.title else "derived",
        )
    except (FileNotFoundError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        err(f"Error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

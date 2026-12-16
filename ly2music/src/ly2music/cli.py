from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from ly2music.config import Config
from ly2music.paths import PiecePaths, resolve_target
from ly2music.pipeline import ALL_STEPS, run_pipeline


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
        prog="ly2music",
        description="Convert a LilyPond score and its MIDI file into an expressive piano MP3.",
    )
    parser.add_argument(
        "target",
        help="Piece directory with a .mid and .ly (e.g. \"music/Minuet in G\"), a .mid file, or a bare title",
    )
    parser.add_argument("--title", "-t", default=None, help="Title (default: directory or MIDI file name)")
    parser.add_argument("--seed", type=int, default=None, help="Random seed of the performance (default: 1847)")
    parser.add_argument("--tempo", type=float, default=None, help="Base tempo in BPM, overriding the score's tempo marking")
    parser.add_argument("--output", "-o", type=Path, default=Path("output"), help="Directory that receives <title>/ (default: output)")
    parser.add_argument("--steps", type=parse_steps, default={"all"}, help=f"Comma-separated steps to run, or 'all' (default). Steps: {', '.join(ALL_STEPS)}")
    parser.add_argument("--resume", action="store_true", help="Skip steps whose output artifacts already exist")
    parser.add_argument("--env-file", type=Path, default=None, help="Path to .env file (default: .env in current directory)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = Config.load(env_file=args.env_file)
    if args.seed is not None:
        config.seed = args.seed
    try:
        paths = resolve_target(args.target, title=args.title, output_root=args.output)
        run_pipeline(paths, config, steps=args.steps, resume=args.resume, tempo=args.tempo)
    except (FileNotFoundError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

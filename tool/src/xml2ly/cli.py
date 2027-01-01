from __future__ import annotations

import argparse
from pathlib import Path

from pianocore.config import Config
from pianocore.console import err

from xml2ly.models import Xml2LyPaths
from xml2ly.pipeline import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xml2ly",
        description=(
            "xml2ly stage: convert a MusicXML piano score to LilyPond via "
            "MusicXML chunking and deterministic LilyPond translation."
        ),
    )
    target = parser.add_argument_group("target options")
    target.add_argument(
        "target",
        help=(
            "Piece directory under sheet/ containing a MusicXML file, or path "
            "to a .musicxml/.xml/.mxl file"
        ),
    )
    target.add_argument(
        "--title",
        "-t",
        default=None,
        help="Song title override (default: opaque target name, e.g. target directory name)",
    )
    target.add_argument(
        "--select",
        default=None,
        help="Target name, stem, or 1-based index when a piece has multiple MusicXML inputs",
    )

    chunking = parser.add_argument_group("chunking tuning")
    chunking.add_argument(
        "--chunk-seconds",
        type=float,
        default=20.0,
        help="Target seconds per MusicXML chunk (default: 20)",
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
        )
        paths, title = Xml2LyPaths.from_target(
            args.target, title=args.title, select=args.select
        )
        run_pipeline(
            paths,
            config,
            title=title,
            select=args.select,
            title_source="flag" if args.title else "derived",
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        err(f"Error: {exc}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

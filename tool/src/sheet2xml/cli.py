from __future__ import annotations

import argparse
from pathlib import Path

from pianocore.config import Config
from pianocore.console import err

from sheet2xml.models import Sheet2XmlPaths
from sheet2xml.pipeline import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sheet2xml",
        description=(
            "sheet2xml stage: convert sheet-music PDF pages or page images to "
            "MusicXML via homr optical music recognition."
        ),
    )
    target = parser.add_argument_group("target options")
    target.add_argument(
        "target",
        help=(
            "Piece directory under sheet/ containing sheet images/PDF, or path "
            "to a .pdf/.png/.jpg/.jpeg/.webp/.bmp/.tif/.tiff file"
        ),
    )
    target.add_argument(
        "--title",
        "-t",
        default=None,
        help=(
            "Song title override (default: opaque target name, e.g. PDF/page-set "
            "stem or reused target directory name)"
        ),
    )
    target.add_argument(
        "--select",
        default=None,
        help="Target name, stem, or 1-based index when a piece has multiple PDFs or page sets",
    )

    rasterization = parser.add_argument_group("rasterization tuning")
    rasterization.add_argument(
        "--dpi",
        type=float,
        default=300.0,
        help="PDF rasterization resolution in DPI (images are passed as-is; default: 300)",
    )

    prep = parser.add_argument_group("prep tuning")
    prep.add_argument(
        "--prep",
        action="store_true",
        default=False,
        help=(
            "Run light adaptive scan prep before OMR (deskew, illumination "
            "flatten, isolated-noise removal; default: off)"
        ),
    )
    prep.add_argument(
        "--max-skew",
        type=float,
        default=3.0,
        help="Trust deskew estimates up to this many degrees (default: 3; only with --prep)",
    )

    omr = parser.add_argument_group("OMR tuning")
    omr.add_argument(
        "--timeout",
        type=float,
        default=1800.0,
        help="Per-page homr timeout in seconds (default: 1800)",
    )

    derived = parser.add_argument_group("derived MIDI")
    derived.add_argument(
        "--midi",
        action="store_true",
        default=False,
        help=(
            "Derive a plain quantized two-track recognized.mid (RH/LH) from "
            "merged recognized.musicxml (default: off)"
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
        config = Config.load(env_file=args.env_file)
        paths, title = Sheet2XmlPaths.from_target(
            args.target, title=args.title, select=args.select
        )
        run_pipeline(
            paths,
            config,
            title=title,
            select=args.select,
            title_source="flag" if args.title else "derived",
            dpi=args.dpi,
            timeout=args.timeout,
            prep=args.prep,
            max_skew=args.max_skew,
            derive_midi=args.midi,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        err(f"Error: {exc}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

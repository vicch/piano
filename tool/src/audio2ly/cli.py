from __future__ import annotations

import argparse
import sys
from pathlib import Path

from music2ly.config import Config

from audio2ly.clean import DEFAULT_MERGE_GAP_MS, DEFAULT_MIN_NOTE_MS
from audio2ly.models import AudioPaths
from audio2ly.pipeline import ALL_STEPS, run_pipeline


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
        description=(
            "Convert solo-piano audio (or MIDI) to LilyPond sheet music via "
            "MuScriptor transcription and the midi2ly structuring/engraving pipeline."
        ),
    )
    parser.add_argument(
        "target",
        help=(
            "Piece directory under sheet/ containing an audio or MIDI file, "
            "path to an audio (.mp3/.wav/.flac/.m4a/.ogg) or .mid/.midi file, "
            "or a YouTube URL (requires the audio extra: yt-dlp)"
        ),
    )
    parser.add_argument(
        "--title",
        "-t",
        default=None,
        help="Song title override (default: opaque target name, e.g. file stem)",
    )
    parser.add_argument(
        "--select",
        default=None,
        help="Target name, stem, or 1-based index when a piece has multiple inputs",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=(
            "MuScriptor model size (small, medium, large; default: "
            "MUSCRIPTOR_MODEL env or large)"
        ),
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
        help="Treat MuseScore's detected beat as half its value when structuring "
        "MIDI (default: on; see midi2ly)",
    )
    parser.add_argument(
        "--bpm",
        type=float,
        default=None,
        help="Forward --bpm to MuScriptor (override its detected tempo); unset by default",
    )
    parser.add_argument(
        "--beats-per-bar",
        type=int,
        default=None,
        help="Forward --beats-per-bar to MuScriptor (override its detected meter)",
    )
    parser.add_argument(
        "--first-downbeat",
        type=float,
        default=None,
        help="Forward --first-downbeat to MuScriptor (seconds of a bar line)",
    )
    parser.add_argument(
        "--quantize",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Forward --quantize/--no-quantize to MuScriptor; MuScriptor's default "
        "(no quantization, keep the detected tempo map) applies when unset",
    )
    parser.add_argument(
        "--grid",
        type=int,
        default=None,
        help="Forward --grid to MuScriptor (quantize grid steps per beat, 1-32)",
    )
    parser.add_argument(
        "--merge-gap-ms",
        type=float,
        default=DEFAULT_MERGE_GAP_MS,
        help="Merge same-pitch notes separated by a gap under this threshold "
        "(default: 30 ms); also merges overlapping same-pitch notes",
    )
    parser.add_argument(
        "--min-note-ms",
        type=float,
        default=DEFAULT_MIN_NOTE_MS,
        help="Drop notes shorter than this after cleaning (default: 30 ms)",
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
        muscriptor_model=args.model,
    )

    try:
        paths, title = AudioPaths.from_target(
            args.target, title=args.title, select=args.select
        )
        run_pipeline(
            paths,
            config,
            title=title,
            steps=args.steps,
            resume=args.resume,
            bpm=args.bpm,
            beats_per_bar=args.beats_per_bar,
            first_downbeat=args.first_downbeat,
            quantize=args.quantize,
            grid=args.grid,
            merge_gap_ms=args.merge_gap_ms,
            min_note_ms=args.min_note_ms,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

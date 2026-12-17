from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from music2ly.config import Config
from music2ly.lilypond import translate_all_chunks
from music2ly.models import ChunkInfo
from music2ly.musicxml import chunk_musicxml

from midi2ly.models import MIDI_EXTENSIONS, MidiPaths, find_input_midi_files
from midi2ly.structure import midi_to_musicxml, resolve_midi_ops_file

ALL_STEPS = ("musicxml", "lilypond")


def _should_run(step: str, steps: set[str]) -> bool:
    return "all" in steps or step in steps


def _artifact_exists(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def _load_chunks(chunks_dir: Path) -> list[ChunkInfo]:
    chunks: list[ChunkInfo] = []
    for xml_path in sorted(chunks_dir.glob("chunk_*.musicxml")):
        data = json.loads(xml_path.with_suffix(".json").read_text(encoding="utf-8"))
        chunks.append(
            ChunkInfo(
                index=data["index"],
                total=data["total"],
                measure_start=data["measure_start"],
                measure_end=data["measure_end"],
                duration_est=data["duration_est"],
                musicxml_path=xml_path,
            )
        )
    return chunks


def run_pipeline(
    paths: MidiPaths,
    config: Config,
    *,
    title: str = "",
    steps: set[str] | None = None,
    resume: bool = False,
) -> MidiPaths:
    """Run the midi2ly pipeline: user-provided MIDI â†’ MusicXML â†’ LilyPond."""
    if steps is None:
        steps = {"all"}
    song_title = title or paths.work_dir.name

    # The MIDI input is an authoritative input in the piece directory;
    # re-discover it when not pinned so a re-run picks up a fresh file.
    source_midi = paths.source_midi
    if source_midi is None or not source_midi.exists():
        midis = find_input_midi_files(paths.piece_dir)
        if len(midis) > 1:
            names = ", ".join(m.name for m in midis)
            raise ValueError(
                f"Multiple MIDI files found in {paths.piece_dir}: {names}. "
                "Select one with --select or pass the exact MIDI file."
            )
        source_midi = midis[0] if midis else None
        paths.source_midi = source_midi

    chunks: list[ChunkInfo] = []
    if _should_run("musicxml", steps):
        if source_midi is None or not source_midi.exists():
            raise FileNotFoundError(
                f"No MIDI file found in {paths.piece_dir}. "
                f"Put a MIDI file ({', '.join(sorted(MIDI_EXTENSIONS))}) there, or pass its path."
            )

        if resume and _artifact_exists(paths.musicxml_path) and paths.chunks_dir.exists():
            chunks = _load_chunks(paths.chunks_dir)
            if chunks:
                print(f"Skipping musicxml (exists): {paths.musicxml_path}", file=sys.stderr)

        if not chunks:
            print("Step 1: Structuring MIDI â†’ MusicXML (MuseScore)...", file=sys.stderr)
            result = midi_to_musicxml(
                source_midi,
                paths.musicxml_path,
                mscore_bin=config.mscore_bin,
                midi_ops_file=resolve_midi_ops_file(
                    config.midi_ops_file,
                    measures_2x_less=config.midi_measures_2x_less,
                ),
            )
            chunks = chunk_musicxml(
                result.treble,
                result.bass,
                paths.chunks_dir,
                chunk_seconds=config.chunk_seconds,
            )
            print(
                f"  â†’ {paths.musicxml_path} "
                f"({result.measure_count} measures, {len(chunks)} chunk(s))",
                file=sys.stderr,
            )

    if _should_run("lilypond", steps):
        if not chunks:
            chunks = _load_chunks(paths.chunks_dir)
        if not chunks:
            raise FileNotFoundError("No MusicXML chunks found. Run musicxml step first.")

        if resume and _artifact_exists(paths.output_path):
            print(f"Skipping lilypond (exists): {paths.output_path}", file=sys.stderr)
        else:
            print(f"Step 2: Translating {len(chunks)} chunk(s) to LilyPond...", file=sys.stderr)
            translate_all_chunks(
                chunks,
                config,
                paths.lilypond_chunks_dir,
                paths.output_path,
                title=song_title,
            )
            print(f"  â†’ {paths.output_path}", file=sys.stderr)

    return paths

from __future__ import annotations

import sys
from pathlib import Path

from ly2music.config import Config
from ly2music.encode import encode_mp3
from ly2music.lilypond import read_lilypond
from ly2music.midi import read_midi
from ly2music.paths import PiecePaths
from ly2music.performance import Profile, perform, write_expressive_midi
from ly2music.render import render, write_wav
from ly2music.sampler import PianoSampler
from ly2music.score import build_score

ALL_STEPS = ("perform", "render", "encode")


def run_pipeline(
    paths: PiecePaths,
    config: Config,
    *,
    steps: set[str] = {"all"},
    resume: bool = False,
    tempo: float | None = None,
    log=print,
) -> None:
    selected = set(ALL_STEPS) if "all" in steps else steps
    paths.work_dir.mkdir(parents=True, exist_ok=True)
    if resume:
        selected = {s for s in selected if not paths.artifacts[s].exists()}
        skipped = [s for s in ALL_STEPS if s not in selected and paths.artifacts[s].exists()]
        if skipped:
            log(f"Resuming; already done: {', '.join(skipped)}")
    if not selected:
        return

    ly = None
    if paths.ly_path is None:
        log("No LilyPond file next to the MIDI; playing the MIDI as written.")
    else:
        try:
            ly = read_lilypond(paths.ly_path)
        except Exception as exc:  # noqa: BLE001 - the MIDI alone still renders
            log(f"Warning: could not read {paths.ly_path.name} ({exc}); playing the MIDI as written.")

    midi = read_midi(paths.midi_path)
    score = build_score(midi, ly, tempo_override=tempo)
    for warning in score.warnings:
        log(f"Warning: {warning}")
    events, duration = perform(score, Profile(seed=config.seed))

    if "perform" in selected:
        write_expressive_midi(events, paths.expressive_midi)
        log(f"Performance: {len(events)} notes, {duration:.1f} s -> {paths.expressive_midi.name}")

    if "render" in selected or "encode" in selected:
        sampler = PianoSampler(config.samples_dir, config.ffmpeg_bin)
        sampler.prepare(event.midi for event in events)
        if "render" in selected:
            mix = render(events, sampler, duration=duration, seed=config.seed)
            write_wav(paths.wav_path, mix, sampler.sr)
            log(f"Rendered {len(mix) / sampler.sr:.1f} s stereo audio -> {paths.wav_path.name}")
        if "encode" in selected:
            if not paths.wav_path.exists():
                raise FileNotFoundError(
                    f"{paths.wav_path.name} is missing; run the render step first."
                )
            encode_mp3(paths.wav_path, paths.mp3_path, config.ffmpeg_bin, title=paths.title)
            log(f"MP3 -> {paths.mp3_path}")

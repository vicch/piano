"""ly2audio stage: LilyPond score + MIDI -> expressive piano MP3.

One atomic stage: always runs perform -> render -> encode from start to finish,
writing ly2audio.report.json. New outputs are staged as temp files in the work
directory and replace the previous good outputs only after all steps succeed; a
failed run writes ly2audio.failed.report.json and leaves previous artifacts
byte-identical.
"""

from __future__ import annotations

import time
from pathlib import Path

from pianocore.config import Config
from pianocore.console import ascii_safe, log as console_log
from pianocore.fs import (
    file_record,
    outputs_records,
    refuse_output_overwriting_inputs,
    remove_file_strict,
    remove_path,
    replace_file,
    temp_output_path,
)
from pianocore.report import build_report, param_help, write_report
from pianocore.tools import command_version

from ly2audio.encode import encode_mp3
from ly2audio.lilypond import read_lilypond
from ly2audio.midi import read_midi
from ly2audio.paths import PiecePaths
from ly2audio.performance import Profile, perform, write_expressive_midi
from ly2audio.render import render, write_wav
from ly2audio.sampler import PianoSampler
from ly2audio.score import build_score

STAGE_NAME = "ly2audio"

AVAILABLE_PARAMETERS = [
    {
        "name": "--title/-t",
        "default": None,
        "description": "Title override (default: opaque target name, e.g. MIDI file stem).",
        "group": "target",
    },
    {
        "name": "--select",
        "default": None,
        "description": "Target name, stem, or 1-based index when a piece has multiple MIDI inputs.",
        "group": "target",
    },
    {
        "name": "--seed",
        "default": 1847,
        "description": "Random seed of the performance (same seed reproduces the same performance).",
        "group": "performance",
    },
    {
        "name": "--tempo",
        "default": None,
        "description": "Base tempo in BPM, overriding the score's tempo marking.",
        "group": "performance",
    },
    {
        "name": "--env-file",
        "default": None,
        "description": "Path to a .env file (default: .env discovered from the working directory).",
        "group": "environment",
    },
]


def run_pipeline(
    paths: PiecePaths,
    config: Config,
    *,
    tempo: float | None = None,
    select: str | int | None = None,
    title_source: str = "derived",
    log=None,
) -> None:
    """Run perform -> render -> encode in one go and write the stage report."""
    emit = log or console_log

    def say(message: str) -> None:
        emit(ascii_safe(message))

    started = time.perf_counter()
    inputs: list[dict] = []
    external_tools: dict = {}
    parameters = {
        "title": paths.title,
        "title_source": title_source,
        "select": select,
        "seed": config.seed,
        "tempo": tempo,
        "ffmpeg_bin": config.ffmpeg_bin,
        "samples_dir": str(config.samples_dir),
        "env_file": str(config.env_file) if config.env_file else None,
    }
    statistics: dict = {}

    artifact_paths = [paths.mp3_path, paths.expressive_midi, paths.wav_path]
    temp_midi: Path | None = None
    temp_wav: Path | None = None
    temp_mp3: Path | None = None

    try:
        inputs.append(file_record(paths.midi_path, role="midi"))
        if paths.ly_path is not None:
            inputs.append(file_record(paths.ly_path, role="lilypond"))
        planned_outputs = [
            *artifact_paths,
            paths.report_path,
            paths.failed_report_path,
        ]
        input_paths = [paths.midi_path] + ([paths.ly_path] if paths.ly_path else [])
        refuse_output_overwriting_inputs(input_paths, planned_outputs)

        paths.work_dir.mkdir(parents=True, exist_ok=True)

        ly = None
        if paths.ly_path is None:
            say("No LilyPond file next to the MIDI; playing the MIDI as written.")
        else:
            try:
                ly = read_lilypond(paths.ly_path)
            except Exception as exc:  # noqa: BLE001 - the MIDI alone still renders
                say(
                    f"Warning: could not read {paths.ly_path.name} ({exc}); "
                    "playing the MIDI as written."
                )

        midi = read_midi(paths.midi_path)
        score = build_score(midi, ly, tempo_override=tempo)
        for warning in score.warnings:
            say(f"Warning: {warning}")
        events, duration = perform(score, Profile(seed=config.seed))

        temp_midi = temp_output_path(paths.expressive_midi, suffix=".mid")
        write_expressive_midi(events, temp_midi)
        say(
            f"Performance: {len(events)} notes, {duration:.1f} s -> "
            f"{paths.expressive_midi.name}"
        )

        sampler = PianoSampler(config.samples_dir, config.ffmpeg_bin)
        sampler.prepare(event.midi for event in events)
        mix = render(events, sampler, duration=duration, seed=config.seed)
        temp_wav = temp_output_path(paths.wav_path, suffix=".wav")
        write_wav(temp_wav, mix, sampler.sr)
        say(f"Rendered {len(mix) / sampler.sr:.1f} s stereo audio -> {paths.wav_path.name}")

        temp_mp3 = temp_output_path(paths.mp3_path, suffix=".mp3")
        encode_mp3(
            temp_wav,
            temp_mp3,
            config.ffmpeg_bin,
            title=paths.title,
        )
        say(f"MP3 -> {paths.mp3_path}")

        # All new artifacts are built; swap them over the previous good outputs now.
        assert temp_midi is not None
        replace_file(temp_midi, paths.expressive_midi)
        temp_midi = None
        assert temp_wav is not None
        replace_file(temp_wav, paths.wav_path)
        temp_wav = None
        assert temp_mp3 is not None
        replace_file(temp_mp3, paths.mp3_path)
        temp_mp3 = None

        ffmpeg = config.ffmpeg_bin
        external_tools["ffmpeg"] = {
            "binary": ffmpeg,
            "version": command_version([ffmpeg, "-version"]),
        }
        statistics = {
            "note_events": len(events),
            "duration_seconds": round(duration, 3),
            "warnings": list(score.warnings),
            "ly_read": ly is not None,
        }
        report = build_report(
            STAGE_NAME,
            inputs=inputs,
            outputs=outputs_records(artifact_paths),
            parameters=parameters,
            available_parameters=param_help(AVAILABLE_PARAMETERS),
            runtime_seconds=time.perf_counter() - started,
            external_tools=external_tools,
            statistics=statistics,
        )
        remove_file_strict(paths.failed_report_path)
        write_report(paths.report_path, report)
    except BaseException as exc:
        try:
            if paths.work_dir.exists():
                report = build_report(
                    STAGE_NAME,
                    inputs=inputs,
                    outputs=outputs_records(artifact_paths),
                    parameters=parameters,
                    available_parameters=param_help(AVAILABLE_PARAMETERS),
                    runtime_seconds=time.perf_counter() - started,
                    external_tools=external_tools,
                    statistics=statistics,
                    status="failed",
                    error=str(exc),
                )
                write_report(paths.failed_report_path, report)
        except Exception:
            pass
        raise
    finally:
        for temp in (temp_midi, temp_wav, temp_mp3):
            if temp is not None:
                remove_path(temp)

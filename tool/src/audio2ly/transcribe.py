"""MuScriptor transcription: audio file -> raw MIDI.

MuScriptor is an external tool (code MIT, model weights CC BY-NC 4.0, gated on
Hugging Face). It is never installed into this project: on Windows GPU it runs
via ``uvx --torch-backend=cu128 muscriptor transcribe``; elsewhere the torch
backend flag is not needed. ``MUSCRIPTOR_BIN`` can point at a local binary.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from music2ly.config import Config


class MuscriptorError(RuntimeError):
    pass


class MuscriptorAuthError(MuscriptorError):
    """Failure that looks like Hugging Face model gating / missing auth."""


_AUTH_HINT_RE = re.compile(
    r"("
    r"gated|gatedreporerror|401|403|unauthori[sz]ed|authenticat|"
    r"hf_token|hf auth|cannot download|"
    r"accept (?:the )?(?:model )?licen[cs]e|must accept|access to model|"
    r"token is (?:not )?(?:set|invalid)"
    r")",
    re.IGNORECASE,
)


def is_auth_failure(output: str) -> bool:
    return bool(_AUTH_HINT_RE.search(output or ""))


def auth_remedy(model: str) -> str:
    if model in {"small", "medium", "large"}:
        page = f"https://huggingface.co/MuScriptor/muscriptor-{model}"
    else:
        page = "https://huggingface.co/MuScriptor"
    return (
        "This looks like Hugging Face gating or missing authentication.\n"
        f"  1. Accept the model license on the model page: {page}\n"
        "  2. Authenticate once on this machine: uvx hf auth login\n"
        "     (or set HF_TOKEN to a read token from "
        "https://huggingface.co/settings/tokens)"
    )


def format_command(cmd: list[str]) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(cmd)
    return shlex.join(cmd)


def build_transcribe_command(
    audio_path: Path,
    output_path: Path,
    config: Config,
    *,
    bpm: float | None = None,
    beats_per_bar: int | None = None,
    first_downbeat: float | None = None,
    quantize: bool | None = None,
    grid: int | None = None,
) -> list[str]:
    """Build the exact MuScriptor argv (flags verified against --help)."""
    if config.muscriptor_bin:
        command = [config.muscriptor_bin]
    else:
        command = ["uvx"]
        if config.muscriptor_torch_backend:
            command.append(f"--torch-backend={config.muscriptor_torch_backend}")
    command += [
        "muscriptor",
        "transcribe",
        str(audio_path),
        "--model",
        config.muscriptor_model,
        "-o",
        str(output_path),
    ]
    if config.muscriptor_instruments:
        command += ["--instruments", config.muscriptor_instruments]
    if bpm is not None:
        command += ["--bpm", str(bpm)]
    if beats_per_bar is not None:
        command += ["--beats-per-bar", str(beats_per_bar)]
    if first_downbeat is not None:
        command += ["--first-downbeat", str(first_downbeat)]
    if quantize is True:
        command.append("--quantize")
    elif quantize is False:
        command.append("--no-quantize")
    if grid is not None:
        command += ["--grid", str(grid)]
    return command


def _child_env() -> dict[str, str]:
    env = os.environ.copy()
    # MuScriptor's CLI prints progress with unicode characters (…, ≥); piped
    # child output defaults to the console codepage on Windows (cp1252) and
    # would otherwise crash on encoding.
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run_transcribe(
    command: list[str],
    output_path: Path,
    *,
    model: str,
    timeout: float = 3600.0,
) -> None:
    """Run MuScriptor, streaming its output to stderr, and require MIDI output."""
    rendered = format_command(command)
    try:
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=_child_env(),
        )
    except FileNotFoundError as exc:
        raise MuscriptorError(
            f"Could not start MuScriptor: {command[0]} not found. "
            "Install uv (https://docs.astral.sh/uv/) or set MUSCRIPTOR_BIN.\n"
            f"Command: {rendered}"
        ) from exc

    timed_out = threading.Event()

    def _kill() -> None:
        timed_out.set()
        proc.kill()

    timer = threading.Timer(timeout, _kill)
    timer.daemon = True
    timer.start()
    tail: deque[str] = deque(maxlen=200)
    try:
        if proc.stdout is not None:
            for line in iter(proc.stdout.readline, ""):
                sys.stderr.write(line)
                sys.stderr.flush()
                tail.append(line)
        returncode = proc.wait()
    finally:
        timer.cancel()
        if proc.stdout is not None:
            proc.stdout.close()

    output = "".join(tail).strip()
    if timed_out.is_set():
        raise MuscriptorError(
            f"muscriptor timed out after {timeout:.0f}s.\n"
            f"Command: {rendered}\nOutput:\n{output[-2000:]}"
        )
    if returncode != 0:
        message = (
            f"muscriptor failed (exit {returncode}).\n"
            f"Command: {rendered}\n"
            f"Output:\n{output[-2000:]}"
        )
        if is_auth_failure(output):
            raise MuscriptorAuthError(message + "\n\n" + auth_remedy(model))
        raise MuscriptorError(message)
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise MuscriptorError(
            f"muscriptor reported success but wrote no MIDI to {output_path}.\n"
            f"Command: {rendered}\nOutput:\n{output[-2000:]}"
        )

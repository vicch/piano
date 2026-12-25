from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from typing import Any


def format_command(cmd: list[str]) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(cmd)
    return shlex.join(cmd)


def is_windows() -> bool:
    return sys.platform == "win32"


def command_version(command: list[str], *, timeout: float = 10.0) -> str | None:
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    for line in output.splitlines():
        line = line.strip()
        if line:
            return line
    return None


def detect_gpu() -> dict[str, Any] | None:
    """Best-effort GPU confirmation through nvidia-smi (no torch import)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "--query-gpu=name,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    devices = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return {"devices": devices} if devices else None

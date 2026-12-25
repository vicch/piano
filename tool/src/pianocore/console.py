from __future__ import annotations

import sys
from typing import Any, TextIO


def ascii_safe(text: Any) -> str:
    return str(text).encode("ascii", "backslashreplace").decode("ascii")


def _write(stream: TextIO, text: str) -> None:
    stream.write(ascii_safe(text))
    try:
        stream.flush()
    except Exception:  # pragma: no cover - defensive only
        pass


def out(*parts: Any) -> None:
    _write(sys.stdout, " ".join(str(part) for part in parts) + "\n")


def err(*parts: Any) -> None:
    _write(sys.stderr, " ".join(str(part) for part in parts) + "\n")


def log(message: Any) -> None:
    _write(sys.stderr, str(message) + "\n")


def stream_line(stream: TextIO, text: str) -> None:
    _write(stream, text)

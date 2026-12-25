from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_CHUNK_SECONDS = 20
DEFAULT_MUSCRIPTOR_MODEL = "large"
DEFAULT_MUSCRIPTOR_INSTRUMENTS = "acoustic_piano"
DEFAULT_WINDOWS_TORCH_BACKEND = "cu128"


def _default_muscriptor_torch_backend() -> str | None:
    """uvx torch backend: CUDA 12.8 wheels on Windows, PyPI default elsewhere."""
    return DEFAULT_WINDOWS_TORCH_BACKEND if sys.platform == "win32" else None


@dataclass
class Config:
    chunk_seconds: float = DEFAULT_CHUNK_SECONDS
    mscore_bin: str | None = None
    midi_ops_file: Path | None = None
    midi_measures_2x_less: bool = True
    muscriptor_model: str = DEFAULT_MUSCRIPTOR_MODEL
    muscriptor_torch_backend: str | None = field(
        default_factory=_default_muscriptor_torch_backend
    )
    muscriptor_bin: str | None = None
    muscriptor_instruments: str | None = DEFAULT_MUSCRIPTOR_INSTRUMENTS

    @classmethod
    def load(
        cls,
        *,
        env_file: Path | None = None,
        chunk_seconds: float = DEFAULT_CHUNK_SECONDS,
        mscore_bin: str | None = None,
        midi_ops_file: Path | str | None = None,
        midi_measures_2x_less: bool = True,
        muscriptor_model: str | None = None,
        muscriptor_torch_backend: str | None = None,
        muscriptor_bin: str | None = None,
        muscriptor_instruments: str | None = None,
        **_ignored_kwargs,
    ) -> Config:
        if env_file and env_file.exists():
            load_dotenv(env_file)
        else:
            load_dotenv()

        mscore = mscore_bin or os.environ.get("MSCORE_BIN", "").strip() or None
        ops = midi_ops_file or os.environ.get("MSCORE_MIDI_OPS", "").strip() or None

        model = (
            muscriptor_model
            or os.environ.get("MUSCRIPTOR_MODEL", "").strip()
            or DEFAULT_MUSCRIPTOR_MODEL
        )
        if muscriptor_torch_backend is not None:
            torch_backend: str | None = muscriptor_torch_backend.strip() or None
        elif "MUSCRIPTOR_TORCH_BACKEND" in os.environ:
            torch_backend = os.environ["MUSCRIPTOR_TORCH_BACKEND"].strip() or None
        else:
            torch_backend = _default_muscriptor_torch_backend()
        muscriptor = (
            muscriptor_bin
            or os.environ.get("MUSCRIPTOR_BIN", "").strip()
            or None
        )
        if muscriptor_instruments is not None:
            instruments: str | None = muscriptor_instruments.strip() or None
        elif "MUSCRIPTOR_INSTRUMENTS" in os.environ:
            instruments = os.environ["MUSCRIPTOR_INSTRUMENTS"].strip() or None
        else:
            instruments = DEFAULT_MUSCRIPTOR_INSTRUMENTS

        return cls(
            chunk_seconds=chunk_seconds,
            mscore_bin=mscore,
            midi_ops_file=Path(ops) if ops else None,
            midi_measures_2x_less=midi_measures_2x_less,
            muscriptor_model=model,
            muscriptor_torch_backend=torch_backend,
            muscriptor_bin=muscriptor,
            muscriptor_instruments=instruments,
        )


def project_root() -> Path:
    """App root when developing from the repo (tool/)."""
    return Path(__file__).resolve().parents[2]

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values, find_dotenv, load_dotenv

from pianocore.console import err

DEFAULT_CHUNK_SECONDS = 20
DEFAULT_MUSCRIPTOR_MODEL = "large"
DEFAULT_MUSCRIPTOR_INSTRUMENTS = "acoustic_piano"
DEFAULT_WINDOWS_TORCH_BACKEND = "cu128"
DEFAULT_SEED = 1847
DEFAULT_MERGE_GAP_MS = 30.0
DEFAULT_MIN_NOTE_MS = 30.0

SILENT_ENV_KEYS = {
    "HF_TOKEN",
    "HUGGING_FACE_HUB_TOKEN",
}
KNOWN_ENV_KEYS = {
    "MSCORE_BIN",
    "MSCORE_MIDI_OPS",
    "FFMPEG_BIN",
    "SALAMANDER_DIR",
    "MUSCRIPTOR_MODEL",
    "MUSCRIPTOR_TORCH_BACKEND",
    "MUSCRIPTOR_BIN",
    "MUSCRIPTOR_INSTRUMENTS",
    "MUSCRIPTOR_SKIP_BEAT_CHECKPOINT",
    *SILENT_ENV_KEYS,
}


def _default_muscriptor_torch_backend() -> str | None:
    """uvx torch backend: CUDA 12.8 wheels on Windows, PyPI default elsewhere."""
    return DEFAULT_WINDOWS_TORCH_BACKEND if sys.platform == "win32" else None


def _truthy(raw: str | None) -> bool:
    return bool(raw) and raw.strip().lower() in {"1", "true", "yes", "on"}


def _load_env(env_file: Path | None) -> Path | None:
    """Load .env settings.

    - A missing explicitly specified ``--env-file`` is a hard error.
    - Unknown keys in the env file warn on stderr and are ignored.
      ``HF_TOKEN`` and ``HUGGING_FACE_HUB_TOKEN`` are allowlisted silently.
    - Precedence: already-set process environment variables win over .env file
      values (python-dotenv override=False); explicit arguments passed to
      ``Config.load`` (e.g. CLI flags) win over both.
    """
    if env_file is not None:
        path = Path(env_file)
        if not path.is_file():
            raise FileNotFoundError(f"Env file not found: {path}")
        source = path
    else:
        found = find_dotenv(usecwd=True)
        source = Path(found) if found else None

    if source is not None:
        values = dotenv_values(source)
        unknown = sorted(key for key in values if key not in KNOWN_ENV_KEYS)
        if unknown:
            err(
                "Warning: ignoring unknown configuration key(s) in "
                f"{source}: {', '.join(unknown)}"
            )
        # override=False: values already present in the process environment win.
        load_dotenv(dotenv_path=source)
    return source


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
    muscriptor_skip_beat_checkpoint: bool = False
    ffmpeg_bin: str = "ffmpeg"
    samples_dir: Path = field(default_factory=lambda: project_root() / "salamander")
    seed: int = DEFAULT_SEED
    env_file: Path | None = None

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
        muscriptor_skip_beat_checkpoint: bool | None = None,
        ffmpeg_bin: str | None = None,
        samples_dir: Path | str | None = None,
        seed: int | None = None,
    ) -> Config:
        source = _load_env(env_file)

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
        if muscriptor_skip_beat_checkpoint is not None:
            skip_checkpoint = bool(muscriptor_skip_beat_checkpoint)
        else:
            skip_checkpoint = _truthy(
                os.environ.get("MUSCRIPTOR_SKIP_BEAT_CHECKPOINT")
            )

        ffmpeg = (
            ffmpeg_bin
            or os.environ.get("FFMPEG_BIN", "").strip()
            or shutil.which("ffmpeg")
            or "ffmpeg"
        )
        if samples_dir is not None:
            sample_path = Path(samples_dir)
        else:
            samples = os.environ.get("SALAMANDER_DIR", "").strip()
            sample_path = Path(samples) if samples else project_root() / "salamander"

        return cls(
            chunk_seconds=chunk_seconds,
            mscore_bin=mscore,
            midi_ops_file=Path(ops) if ops else None,
            midi_measures_2x_less=midi_measures_2x_less,
            muscriptor_model=model,
            muscriptor_torch_backend=torch_backend,
            muscriptor_bin=muscriptor,
            muscriptor_instruments=instruments,
            muscriptor_skip_beat_checkpoint=skip_checkpoint,
            ffmpeg_bin=ffmpeg,
            samples_dir=sample_path,
            seed=seed if seed is not None else DEFAULT_SEED,
            env_file=source,
        )


def project_root() -> Path:
    """App root when developing from the repo (tool/)."""
    return Path(__file__).resolve().parents[2]

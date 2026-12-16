from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_SEED = 1847
DEFAULT_STEPS = ("perform", "render", "encode")


def project_root() -> Path:
    """App root when developing from the repo (ly2music/)."""
    return Path(__file__).resolve().parents[2]


@dataclass
class Config:
    ffmpeg_bin: str
    samples_dir: Path
    seed: int = DEFAULT_SEED

    @classmethod
    def load(
        cls,
        *,
        env_file: Path | None = None,
        seed: int = DEFAULT_SEED,
    ) -> "Config":
        if env_file and env_file.exists():
            load_dotenv(env_file)
        else:
            load_dotenv()

        ffmpeg = (
            os.environ.get("FFMPEG_BIN", "").strip()
            or shutil.which("ffmpeg")
            or "ffmpeg"
        )
        samples = os.environ.get("SALAMANDER_DIR", "").strip()
        samples_dir = Path(samples) if samples else project_root() / "salamander"
        return cls(ffmpeg_bin=ffmpeg, samples_dir=samples_dir, seed=seed)

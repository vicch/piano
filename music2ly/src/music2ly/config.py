from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_CHUNK_SECONDS = 20


@dataclass
class Config:
    chunk_seconds: float = DEFAULT_CHUNK_SECONDS
    mscore_bin: str | None = None

    @classmethod
    def load(
        cls,
        *,
        env_file: Path | None = None,
        chunk_seconds: float = DEFAULT_CHUNK_SECONDS,
        mscore_bin: str | None = None,
        **_ignored_kwargs,
    ) -> Config:
        if env_file and env_file.exists():
            load_dotenv(env_file)
        else:
            load_dotenv()

        mscore = mscore_bin or os.environ.get("MSCORE_BIN", "").strip() or None

        return cls(
            chunk_seconds=chunk_seconds,
            mscore_bin=mscore,
        )


def project_root() -> Path:
    """App root when developing from the repo (music2ly/)."""
    return Path(__file__).resolve().parents[2]

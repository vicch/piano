from __future__ import annotations

import os

import pytest

from pianocore.config import KNOWN_ENV_KEYS


@pytest.fixture(autouse=True)
def _restore_tool_env():
    saved = {key: os.environ.get(key) for key in KNOWN_ENV_KEYS}
    yield
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from pianocore.config import Config
from pianocore.console import ascii_safe
from pianocore.fs import (
    atomic_write_text,
    file_record,
    outputs_records,
    refuse_output_overwriting_inputs,
)
from pianocore.report import build_report, param_help


def test_config_load_env_file_missing_errors_clearly(tmp_path):
    missing = tmp_path / "missing.env"
    with pytest.raises(FileNotFoundError, match="Env file not found"):
        Config.load(env_file=missing)


def test_config_load_env_file_rejects_unknown_keys(tmp_path):
    env_file = tmp_path / "bad.env"
    env_file.write_text("MUSCRIPTOR_MODEL=small\nTYPO_KEY=1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown configuration key"):
        Config.load(env_file=env_file)


def test_config_load_env_file_applies_known_keys(tmp_path, monkeypatch):
    for key in (
        "MUSCRIPTOR_MODEL",
        "MUSCRIPTOR_TORCH_BACKEND",
        "MUSCRIPTOR_BIN",
        "MUSCRIPTOR_INSTRUMENTS",
        "MUSCRIPTOR_SKIP_BEAT_CHECKPOINT",
        "FFMPEG_BIN",
        "SALAMANDER_DIR",
        "MSCORE_BIN",
        "MSCORE_MIDI_OPS",
    ):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / "good.env"
    env_file.write_text(
        "MUSCRIPTOR_MODEL=medium\n"
        "MUSCRIPTOR_TORCH_BACKEND=\n"
        "FFMPEG_BIN=C:/ffmpeg.exe\n"
        "SALAMANDER_DIR=C:/samples\n"
        "MSCORE_BIN=C:/musescore.exe\n"
        "MUSCRIPTOR_SKIP_BEAT_CHECKPOINT=1\n",
        encoding="utf-8",
    )
    config = Config.load(env_file=env_file)
    assert config.muscriptor_model == "medium"
    assert config.muscriptor_torch_backend is None
    assert config.ffmpeg_bin == "C:/ffmpeg.exe"
    assert config.samples_dir == Path("C:/samples")
    assert config.mscore_bin == "C:/musescore.exe"
    assert config.muscriptor_skip_beat_checkpoint is True
    assert config.env_file == env_file


def test_config_load_rejects_unknown_kwargs():
    with pytest.raises(TypeError):
        Config.load(unknown_option=True)  # type: ignore[call-arg]


def test_atomic_write_text_failure_leaves_old_file_and_no_temp(tmp_path, monkeypatch):
    target = tmp_path / "out.txt"
    target.write_text("old", encoding="utf-8")

    def fail_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("pianocore.fs.os.replace", fail_replace)
    with pytest.raises(OSError, match="disk full"):
        atomic_write_text(target, "new")
    assert target.read_text(encoding="utf-8") == "old"
    assert list(tmp_path.iterdir()) == [target]


def test_file_record_and_outputs_records(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"hello")
    record = file_record(path, role="input")
    assert record == {
        "path": str(path.resolve()),
        "sha256": hashlib.sha256(b"hello").hexdigest(),
        "size": 5,
        "role": "input",
    }
    directory = tmp_path / "dir"
    directory.mkdir()
    (directory / "b.txt").write_text("x", encoding="utf-8")
    records = outputs_records([path, directory])
    assert {Path(item["path"]).name for item in records} == {"a.bin", "b.txt"}


def test_refuse_output_overwriting_inputs(tmp_path):
    source = tmp_path / "in.mid"
    source.write_bytes(b"x")
    other = tmp_path / "out.mid"
    refuse_output_overwriting_inputs([source], [other])
    with pytest.raises(ValueError, match="Refusing to overwrite input"):
        refuse_output_overwriting_inputs([source], [source])


def test_ascii_safe_escapes_non_ascii():
    text = ascii_safe("a\u2192b \u767d\u6866\u6797")
    assert all(ord(ch) < 128 for ch in text)
    assert "a\\u2192b" in text


def test_report_includes_required_fields_and_param_help():
    report = build_report(
        "stage",
        inputs=[{"path": "in"}],
        outputs=[{"path": "out"}],
        parameters={"seed": 1},
        available_parameters=param_help(
            [{"name": "--seed", "default": 1847, "description": "seed", "group": "perf"}]
        ),
        runtime_seconds=1.2345,
        external_tools={"tool": "v1"},
        statistics={"n": 2},
    )
    assert report["stage"] == "stage"
    assert report["status"] == "ok"
    assert report["timestamp"].endswith("Z")
    assert report["runtime_seconds"] == 1.234
    assert report["available_parameters"] == [
        {"name": "--seed", "default": 1847, "description": "seed", "group": "perf"}
    ]


def test_cli_help_groups_tuning_defaults_and_has_no_removed_options():
    from audio2midi.cli import build_parser as audio_parser
    from ly2audio.cli import build_parser as ly_parser
    from midi2ly.cli import build_parser as midi_parser

    audio_help = audio_parser().format_help()
    assert "target options:" in audio_help
    assert "transcription tuning:" in audio_help
    assert "environment and config:" in audio_help
    assert "default:" in audio_help
    for removed in ("--steps", "--resume", "--merge-gap-ms"):
        assert removed not in audio_help

    midi_help = midi_parser().format_help()
    assert "target options:" in midi_help
    assert "cleaning tuning:" in midi_help
    assert "structuring and engraving tuning:" in midi_help
    assert "environment and config:" in midi_help
    assert "default:" in midi_help
    assert "--merge-gap-ms" in midi_help and "--min-note-ms" in midi_help
    for removed in ("--steps", "--resume"):
        assert removed not in midi_help

    ly_help = ly_parser().format_help()
    assert "target options:" in ly_help
    assert "performance and rendering tuning:" in ly_help
    assert "environment and config:" in ly_help
    assert "default:" in ly_help
    for removed in ("--steps", "--resume", "--model", "--chunk-seconds"):
        assert removed not in ly_help

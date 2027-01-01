from __future__ import annotations

import hashlib
import io
import json
import signal
import ssl
import subprocess
import sys
import urllib.error
from pathlib import Path

import mido
import pytest

from audio2midi import beat_checkpoint as beat_cache
from audio2midi import download
from audio2midi.cli import build_parser, main
from audio2midi.models import AudioPaths, youtube_video_id
from audio2midi.pipeline import run_pipeline
from audio2midi.transcribe import (
    MuscriptorAuthError,
    MuscriptorError,
    _terminate_process_tree,
    build_transcribe_command,
    run_transcribe,
)
from pianocore.config import Config, _default_muscriptor_torch_backend
from pianocore.midi_analysis import analyze_midi, collect_meta

from midi_helpers import TEMPO_120, read_notes, write_midi


def _write_fake_raw(path: Path) -> None:
    write_midi(
        path,
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [
                    (0, 480, 60, 100),
                    (490, 480, 60, 100),
                    (960, 480, 64, 100),
                ],
            },
            {
                "name": "acoustic guitar",
                "program": 24,
                "notes": [(0, 480, 43, 100)],
            },
        ],
        time_signature=(3, 4),
    )


# ---------------------------------------------------------------------------
# CLI parsing
# ---------------------------------------------------------------------------


def test_cli_parser_defaults():
    parser = build_parser()
    args = parser.parse_args(["Foo Bar"])
    assert args.target == "Foo Bar"
    assert args.title is None
    assert args.select is None
    assert args.model is None
    assert args.instruments is None
    assert args.bpm is None
    assert args.beats_per_bar is None
    assert args.first_downbeat is None
    assert args.quantize is None
    assert args.grid is None
    assert args.env_file is None
    assert not hasattr(args, "steps")
    assert not hasattr(args, "resume")


def test_cli_parser_custom_options():
    parser = build_parser()
    args = parser.parse_args(
        [
            "https://www.youtube.com/watch?v=abc",
            "--title",
            "Custom Title",
            "--select",
            "2",
            "--model",
            "medium",
            "--instruments",
            "acoustic_piano,electric_piano",
            "--bpm",
            "86.5",
            "--beats-per-bar",
            "3",
            "--first-downbeat",
            "0.25",
            "--no-quantize",
            "--grid",
            "4",
            "--env-file",
            "custom.env",
        ]
    )
    assert args.title == "Custom Title"
    assert args.select == "2"
    assert args.model == "medium"
    assert args.instruments == "acoustic_piano,electric_piano"
    assert args.bpm == 86.5
    assert args.beats_per_bar == 3
    assert args.first_downbeat == 0.25
    assert args.quantize is False
    assert args.grid == 4
    assert args.env_file == Path("custom.env")


def test_cli_parser_quantize_true_and_rejects_removed_options():
    parser = build_parser()
    args = parser.parse_args(["Foo", "--quantize"])
    assert args.quantize is True
    for removed in (["--steps", "transcribe"], ["--resume"]):
        with pytest.raises(SystemExit):
            parser.parse_args(["Foo", *removed])


# ---------------------------------------------------------------------------
# Config and MuScriptor command construction
# ---------------------------------------------------------------------------


def test_muscriptor_torch_backend_platform_defaults(monkeypatch):
    monkeypatch.setattr("pianocore.config.sys.platform", "win32")
    assert _default_muscriptor_torch_backend() == "cu128"
    monkeypatch.setattr("pianocore.config.sys.platform", "linux")
    assert _default_muscriptor_torch_backend() is None
    monkeypatch.setattr("pianocore.config.sys.platform", "darwin")
    assert _default_muscriptor_torch_backend() is None


def test_config_load_muscriptor_env_overrides(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in (
        "MUSCRIPTOR_MODEL",
        "MUSCRIPTOR_TORCH_BACKEND",
        "MUSCRIPTOR_BIN",
        "MUSCRIPTOR_INSTRUMENTS",
        "MUSCRIPTOR_SKIP_BEAT_CHECKPOINT",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("pianocore.config.sys.platform", "win32")

    defaults = Config.load()
    assert defaults.muscriptor_model == "large"
    assert defaults.muscriptor_torch_backend == "cu128"
    assert defaults.muscriptor_bin is None
    assert defaults.muscriptor_instruments == "acoustic_piano"
    assert defaults.muscriptor_skip_beat_checkpoint is False

    monkeypatch.setenv("MUSCRIPTOR_MODEL", "medium")
    monkeypatch.setenv("MUSCRIPTOR_TORCH_BACKEND", "cu126")
    monkeypatch.setenv("MUSCRIPTOR_BIN", "C:/tools/muscriptor.exe")
    monkeypatch.setenv("MUSCRIPTOR_INSTRUMENTS", "acoustic_piano,electric_piano")
    monkeypatch.setenv("MUSCRIPTOR_SKIP_BEAT_CHECKPOINT", "1")
    overridden = Config.load()
    assert overridden.muscriptor_model == "medium"
    assert overridden.muscriptor_torch_backend == "cu126"
    assert overridden.muscriptor_bin == "C:/tools/muscriptor.exe"
    assert overridden.muscriptor_instruments == "acoustic_piano,electric_piano"
    assert overridden.muscriptor_skip_beat_checkpoint is True

    monkeypatch.setenv("MUSCRIPTOR_TORCH_BACKEND", "")
    explicit = Config.load(muscriptor_model="small")
    assert explicit.muscriptor_model == "small"
    assert explicit.muscriptor_torch_backend is None


def test_build_transcribe_command_windows_defaults(tmp_path):
    config = Config(muscriptor_torch_backend="cu128")
    audio = tmp_path / "input.mp3"
    out = tmp_path / "transcribed.mid"
    command = build_transcribe_command(audio, out, config)
    assert command == [
        "uvx",
        "--torch-backend=cu128",
        "muscriptor",
        "transcribe",
        str(audio),
        "--model",
        "large",
        "-o",
        str(out),
        "--instruments",
        "acoustic_piano",
    ]


def test_build_transcribe_command_non_windows_and_no_instruments(tmp_path):
    config = Config(
        muscriptor_torch_backend=None,
        muscriptor_instruments=None,
        muscriptor_model="medium",
    )
    audio = tmp_path / "input.wav"
    out = tmp_path / "out.mid"
    command = build_transcribe_command(audio, out, config)
    assert command == [
        "uvx",
        "muscriptor",
        "transcribe",
        str(audio),
        "--model",
        "medium",
        "-o",
        str(out),
    ]
    assert "--torch-backend" not in " ".join(command)


def test_build_transcribe_command_local_bin_override_and_passthrough_flags(tmp_path):
    config = Config(
        muscriptor_bin="C:/local/muscriptor.exe",
        muscriptor_torch_backend="cu128",
        muscriptor_model="large",
        muscriptor_instruments="acoustic_piano",
    )
    audio = tmp_path / "input.flac"
    out = tmp_path / "out.mid"

    default_command = build_transcribe_command(audio, out, config)
    assert default_command[:2] == ["C:/local/muscriptor.exe", "transcribe"]
    assert default_command[2:] == [
        str(audio),
        "--model",
        "large",
        "-o",
        str(out),
        "--instruments",
        "acoustic_piano",
    ]
    assert "muscriptor" not in default_command
    assert "--torch-backend" not in " ".join(default_command)
    assert "--bpm" not in default_command
    assert "--beats-per-bar" not in default_command
    assert "--first-downbeat" not in default_command
    assert "--quantize" not in default_command
    assert "--no-quantize" not in default_command
    assert "--grid" not in default_command

    flagged = build_transcribe_command(
        audio,
        out,
        config,
        bpm=86.5,
        beats_per_bar=3,
        first_downbeat=0.25,
        quantize=True,
        grid=4,
    )
    assert flagged[flagged.index("--bpm") + 1] == "86.5"
    assert flagged[flagged.index("--beats-per-bar") + 1] == "3"
    assert flagged[flagged.index("--first-downbeat") + 1] == "0.25"
    assert "--quantize" in flagged
    assert "--no-quantize" not in flagged
    assert flagged[flagged.index("--grid") + 1] == "4"

    no_quant = build_transcribe_command(audio, out, config, quantize=False)
    assert "--no-quantize" in no_quant
    assert "--quantize" not in no_quant


# ---------------------------------------------------------------------------
# MuScriptor subprocess handling
# ---------------------------------------------------------------------------


class _FakeProcess:
    def __init__(self, output: str, returncode: int, pid: int = 4321):
        self.stdout = io.StringIO(output)
        self.returncode = returncode
        self.killed = False
        self.pid = pid

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.killed = True


def test_run_transcribe_success_streams_output(tmp_path, monkeypatch, capsys):
    out = tmp_path / "transcribed.mid"
    captured: dict = {}

    def fake_popen(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        out.write_bytes(b"MIDI-DATA")
        return _FakeProcess("Loading model\u2026\nSaved MIDI to out.mid\n", 0)

    monkeypatch.setattr("audio2midi.transcribe.subprocess.Popen", fake_popen)
    command = ["uvx", "muscriptor", "transcribe", "a.mp3", "-o", str(out)]
    run_transcribe(command, out, model="large")

    assert captured["command"] == command
    assert captured["kwargs"]["stderr"] == subprocess.STDOUT
    assert captured["kwargs"]["env"]["PYTHONIOENCODING"] == "utf-8"
    err = capsys.readouterr().err
    assert "Loading model" in err
    assert "Saved MIDI" in err
    assert all(ord(char) < 128 for char in err)


def test_run_transcribe_failure_surfaces_command_and_output(tmp_path, monkeypatch):
    out = tmp_path / "transcribed.mid"
    out.write_bytes(b"partial")
    monkeypatch.setattr(
        "audio2midi.transcribe.subprocess.Popen",
        lambda command, **kwargs: _FakeProcess(
            "Loading model...\nRuntimeError: CUDA out of memory\n", 1
        ),
    )
    command = ["uvx", "muscriptor", "transcribe", "a.mp3", "-o", str(out)]
    with pytest.raises(MuscriptorError) as excinfo:
        run_transcribe(command, out, model="large")
    assert not isinstance(excinfo.value, MuscriptorAuthError)
    message = str(excinfo.value)
    assert "exit 1" in message
    assert "a.mp3" in message
    assert "CUDA out of memory" in message
    assert "uvx hf auth login" not in message
    assert not out.exists()


def test_run_transcribe_auth_failure_includes_remedy(tmp_path, monkeypatch):
    out = tmp_path / "transcribed.mid"
    out.write_bytes(b"partial")
    output = (
        "Error: cannot download 'MuScriptor/muscriptor-large' from HuggingFace: "
        "the MuScriptor model weights are gated and require a (free) HuggingFace "
        "account.\n  1. Accept the model license at "
        "https://huggingface.co/MuScriptor/muscriptor-large\n"
        "  2. Authenticate on this machine, either: run: uvx hf auth login\n"
    )
    monkeypatch.setattr(
        "audio2midi.transcribe.subprocess.Popen",
        lambda command, **kwargs: _FakeProcess(output, 1),
    )
    command = ["uvx", "muscriptor", "transcribe", "a.mp3", "-o", str(out)]
    with pytest.raises(MuscriptorAuthError) as excinfo:
        run_transcribe(command, out, model="large")
    message = str(excinfo.value)
    assert "https://huggingface.co/MuScriptor/muscriptor-large" in message
    assert "uvx hf auth login" in message
    assert "a.mp3" in message
    assert not out.exists()


def test_run_transcribe_success_without_output_raises(tmp_path, monkeypatch):
    out = tmp_path / "transcribed.mid"
    monkeypatch.setattr(
        "audio2midi.transcribe.subprocess.Popen",
        lambda command, **kwargs: _FakeProcess("Saved MIDI\n", 0),
    )
    with pytest.raises(MuscriptorError, match="wrote no MIDI"):
        run_transcribe(["uvx", "muscriptor"], out, model="large")


def test_terminate_process_tree_windows_uses_taskkill(monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(
        "audio2midi.transcribe._is_windows_platform", lambda: True
    )
    monkeypatch.setattr(
        "audio2midi.transcribe.subprocess.run",
        lambda command, **kwargs: calls.append(command)
        or subprocess.CompletedProcess(command, 0),
    )
    proc = _FakeProcess("", 0, pid=777)
    _terminate_process_tree(proc)
    assert calls == [["taskkill", "/F", "/T", "/PID", "777"]]
    assert proc.killed is False


def test_terminate_process_tree_posix_kills_process_group(monkeypatch):
    killed: list[tuple[int, int]] = []
    monkeypatch.setattr(
        "audio2midi.transcribe._is_windows_platform", lambda: False
    )
    monkeypatch.setattr(
        "audio2midi.transcribe.os.getpgid", lambda pid: pid + 1, raising=False
    )
    monkeypatch.setattr(
        "audio2midi.transcribe.os.killpg",
        lambda pgid, sig: killed.append((pgid, sig)),
        raising=False,
    )
    proc = _FakeProcess("", 0, pid=555)
    _terminate_process_tree(proc)
    expected_signal = getattr(signal, "SIGKILL", signal.SIGTERM)
    assert killed == [(556, expected_signal)]


# ---------------------------------------------------------------------------
# MIDI inspection
# ---------------------------------------------------------------------------


def test_analyze_midi_reads_tempo_meter_tracks_and_duration(tmp_path):
    midi_path = write_midi(
        tmp_path / "raw.mid",
        [
            {
                "name": "acoustic piano",
                "program": 0,
                "notes": [(0, 480, 60, 100), (480, 480, 64, 100)],
            },
            {
                "name": "acoustic guitar",
                "program": 24,
                "notes": [(240, 240, 43, 100)],
            },
        ],
        tempo_events=[(0, TEMPO_120), (480, 1_000_000)],
        time_signature=(3, 4),
        key_signature="G",
    )
    info = analyze_midi(midi_path)
    assert info["detected_tempo_bpm"] == 120.0
    assert info["detected_time_signature"] == "3/4"
    assert [e["bpm"] for e in info["tempo_events"]] == [120.0, 60.0]
    assert info["key_signatures"] == [{"tick": 0, "key": "G"}]
    assert info["tracks"][1] == {
        "index": 1,
        "name": "acoustic piano",
        "program": 0,
        "note_count": 2,
    }
    assert info["tracks"][2]["name"] == "acoustic guitar"
    assert info["tracks"][2]["note_count"] == 1
    assert info["total_notes"] == 3
    assert info["duration_seconds"] == 1.5


# ---------------------------------------------------------------------------
# Pipeline: audio end-to-end with mocked externals
# ---------------------------------------------------------------------------


def test_pipeline_audio_end_to_end_mocked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "My Song"
    piece_dir.mkdir(parents=True)
    audio = piece_dir / "My Song.mp3"
    audio.write_bytes(b"fake-mp3-bytes")

    transcribe_calls: list[dict] = []
    events: list[str] = []

    def fake_run_transcribe(command, output_path, *, model, timeout=3600.0):
        events.append("transcribe")
        transcribe_calls.append({"command": command, "model": model})
        _write_fake_raw(output_path)

    monkeypatch.setattr(
        "audio2midi.pipeline.ensure_beat_this_checkpoint",
        lambda: events.append("beat_checkpoint"),
    )
    monkeypatch.setattr("audio2midi.pipeline.run_transcribe", fake_run_transcribe)
    monkeypatch.setattr("audio2midi.pipeline._probe_audio_duration", lambda path: 12.5)
    monkeypatch.setattr(
        "audio2midi.pipeline.muscriptor_version", lambda config, **kwargs: "0.4.0"
    )
    monkeypatch.setattr(
        "audio2midi.pipeline.detect_gpu", lambda: {"devices": ["RTX 3080, 1"]}
    )
    monkeypatch.setattr(
        "audio2midi.pipeline.command_version", lambda command, **kwargs: "ffprobe version test"
    )

    paths, title = AudioPaths.from_target("My Song")
    config = Config.load()
    run_pipeline(paths, config, title=title)

    work_dir = piece_dir / "My Song"
    assert transcribe_calls and transcribe_calls[0]["model"] == "large"
    assert events == ["beat_checkpoint", "transcribe"]
    command = transcribe_calls[0]["command"]
    assert command[0] == "uvx"
    assert "muscriptor" in command
    assert "transcribe" in command
    if sys.platform == "win32":
        assert "--torch-backend=cu128" in command
    assert "--instruments" in command
    assert audio.exists() and audio.read_bytes() == b"fake-mp3-bytes"
    assert sorted(p.name for p in piece_dir.iterdir()) == ["My Song", "My Song.mp3"]
    assert (work_dir / "transcribed.mid").exists()
    assert (work_dir / "audio2midi.report.json").exists()
    for stale in ("cleaned.mid", "structured.musicxml", "transcription.json", "My Song.ly"):
        assert not (work_dir / stale).exists()

    report = json.loads(
        (work_dir / "audio2midi.report.json").read_text(encoding="utf-8")
    )
    assert report["stage"] == "audio2midi"
    assert report["status"] == "ok"
    assert report["timestamp"].endswith("Z")
    assert report["runtime_seconds"] >= 0
    assert report["parameters"]["model"] == "large"
    assert report["parameters"]["instruments"] == "acoustic_piano"
    assert report["parameters"]["skip_beat_checkpoint"] is False
    assert report["parameters"]["bpm"] is None
    assert report["parameters"]["quantize"] is None
    assert report["parameters"]["grid"] is None
    assert report["parameters"]["select"] is None
    assert report["parameters"]["title_source"] == "derived"
    names = {item["name"] for item in report["available_parameters"]}
    assert {"--model", "--instruments", "--bpm", "--beats-per-bar", "--grid"} <= names
    assert all("description" in item and "default" in item for item in report["available_parameters"])
    assert report["inputs"][0]["path"] == str(audio.resolve())
    assert report["inputs"][0]["sha256"] == hashlib.sha256(b"fake-mp3-bytes").hexdigest()
    assert report["inputs"][0]["size"] == len(b"fake-mp3-bytes")
    transcribed = work_dir / "transcribed.mid"
    assert report["outputs"][0]["path"] == str(transcribed.resolve())
    assert report["outputs"][0]["sha256"] == hashlib.sha256(
        transcribed.read_bytes()
    ).hexdigest()
    assert report["outputs"][0]["size"] == transcribed.stat().st_size
    assert report["statistics"]["audio_duration_seconds"] == 12.5
    assert report["statistics"]["audio_duration_source"] == "ffprobe"
    assert report["statistics"]["detected_time_signature"] == "3/4"
    assert report["statistics"]["detected_tempo_bpm"] == 120.0
    raw_tracks = {t["name"]: t["note_count"] for t in report["statistics"]["tracks"]}
    assert raw_tracks["acoustic piano"] == 3
    assert raw_tracks["acoustic guitar"] == 1
    assert report["external_tools"]["muscriptor"]["model"] == "large"
    assert report["external_tools"]["muscriptor"]["version"] == "0.4.0"
    assert report["external_tools"]["muscriptor"]["command"] == command
    assert "--torch-backend=cu128" in report["external_tools"]["muscriptor"]["command_line"] or (
        sys.platform != "win32"
    )
    assert report["external_tools"]["gpu_device_present"] == {
        "devices": ["RTX 3080, 1"]
    }
    assert "gpu" not in report["external_tools"]


def test_pipeline_failed_rerun_preserves_previous_outputs_and_report(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Fail Song"
    piece_dir.mkdir(parents=True)
    (piece_dir / "Fail Song.wav").write_bytes(b"audio")
    work_dir = piece_dir / "Fail Song"
    work_dir.mkdir()
    (work_dir / "transcribed.mid").write_bytes(b"previous-good-midi")
    (work_dir / "audio2midi.report.json").write_bytes(b"previous-good-report")

    monkeypatch.setattr(
        "audio2midi.pipeline.ensure_beat_this_checkpoint", lambda: None
    )
    monkeypatch.setattr(
        "audio2midi.pipeline.run_transcribe",
        lambda *args, **kwargs: (_ for _ in ()).throw(MuscriptorError("boom")),
    )
    paths, title = AudioPaths.from_target("Fail Song")
    with pytest.raises(MuscriptorError, match="boom"):
        run_pipeline(paths, Config.load(), title=title)
    assert (work_dir / "transcribed.mid").read_bytes() == b"previous-good-midi"
    assert (work_dir / "audio2midi.report.json").read_bytes() == b"previous-good-report"
    assert list(work_dir.glob("*.tmp*")) == []
    failed = json.loads(
        (work_dir / "audio2midi.failed.report.json").read_text(encoding="utf-8")
    )
    assert failed["status"] == "failed"
    assert "boom" in failed["error"]
    assert failed["parameters"]["model"] == "large"
    outputs = failed["outputs"]
    assert [Path(item["path"]).name for item in outputs] == ["transcribed.mid"]
    assert outputs[0]["sha256"] == hashlib.sha256(b"previous-good-midi").hexdigest()
    assert outputs[0]["size"] == len(b"previous-good-midi")


def test_pipeline_successful_rerun_removes_stale_failed_report(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Good Song"
    piece_dir.mkdir(parents=True)
    (piece_dir / "Good Song.mp3").write_bytes(b"audio")
    work_dir = piece_dir / "Good Song"
    work_dir.mkdir()
    (work_dir / "audio2midi.failed.report.json").write_text("{}", encoding="utf-8")

    def fake_run_transcribe(command, output_path, *, model, timeout=3600.0):
        _write_fake_raw(output_path)

    monkeypatch.setattr(
        "audio2midi.pipeline.ensure_beat_this_checkpoint", lambda: None
    )
    monkeypatch.setattr("audio2midi.pipeline.run_transcribe", fake_run_transcribe)
    monkeypatch.setattr("audio2midi.pipeline._probe_audio_duration", lambda p: 1.0)
    monkeypatch.setattr("audio2midi.pipeline.muscriptor_version", lambda c, **k: None)
    monkeypatch.setattr("audio2midi.pipeline.detect_gpu", lambda: None)
    monkeypatch.setattr("audio2midi.pipeline.command_version", lambda *a, **k: None)

    paths, title = AudioPaths.from_target("Good Song")
    run_pipeline(paths, Config.load(), title=title)
    assert not (work_dir / "audio2midi.failed.report.json").exists()
    assert (work_dir / "audio2midi.report.json").exists()
    assert (work_dir / "transcribed.mid").exists()


def test_pipeline_url_download_goes_to_work_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sheet").mkdir()

    downloaded_calls: list[tuple[str, Path, str]] = []

    def fake_download(url, work_dir, basename, *, timeout=600.0):
        downloaded_calls.append((url, work_dir, basename))
        work_dir.mkdir(parents=True, exist_ok=True)
        audio = work_dir / f"{basename}.webm"
        audio.write_bytes(b"downloaded-audio")
        return audio

    def fake_run_transcribe(command, output_path, *, model, timeout=3600.0):
        _write_fake_raw(output_path)

    monkeypatch.setattr(
        "audio2midi.pipeline.ensure_beat_this_checkpoint", lambda: None
    )
    monkeypatch.setattr("audio2midi.pipeline.download_audio", fake_download)
    monkeypatch.setattr("audio2midi.pipeline.run_transcribe", fake_run_transcribe)
    monkeypatch.setattr("audio2midi.pipeline._probe_audio_duration", lambda path: 3.0)
    monkeypatch.setattr("audio2midi.pipeline.muscriptor_version", lambda c, **k: None)
    monkeypatch.setattr("audio2midi.pipeline.detect_gpu", lambda: None)
    monkeypatch.setattr("audio2midi.pipeline.command_version", lambda *a, **k: None)

    url = "https://www.youtube.com/watch?v=vid123"
    paths, title = AudioPaths.from_target(url, title="URL Song")
    run_pipeline(paths, Config.load(), title=title)

    piece_dir = tmp_path / "sheet" / "URL Song"
    work_dir = piece_dir / "URL Song"
    assert downloaded_calls == [(url, work_dir, "URL Song")]
    assert sorted(p.name for p in piece_dir.iterdir()) == ["URL Song"]
    assert (work_dir / "URL Song.webm").exists()
    assert (work_dir / "transcribed.mid").exists()
    report = json.loads(
        (work_dir / "audio2midi.report.json").read_text(encoding="utf-8")
    )
    assert report["inputs"][0] == {"role": "url", "url": url}
    assert report["inputs"][1]["path"] == str((work_dir / "URL Song.webm").resolve())
    assert report["inputs"][1]["role"] == "downloaded_audio"
    assert (work_dir / "URL Song.mp3").exists() is False


def test_cli_main_passes_through_options_and_reports_auth_error(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Cli"
    piece_dir.mkdir(parents=True)
    (piece_dir / "Cli.mp3").write_bytes(b"fake-audio")

    commands: list[list[str]] = []

    def fake_run_transcribe(command, output_path, *, model, timeout=3600.0):
        commands.append(command)
        _write_fake_raw(output_path)

    monkeypatch.setattr(
        "audio2midi.pipeline.ensure_beat_this_checkpoint", lambda: None
    )
    monkeypatch.setattr("audio2midi.pipeline.run_transcribe", fake_run_transcribe)
    monkeypatch.setattr("audio2midi.pipeline._probe_audio_duration", lambda path: None)
    monkeypatch.setattr("audio2midi.pipeline.muscriptor_version", lambda c, **k: None)
    monkeypatch.setattr("audio2midi.pipeline.detect_gpu", lambda: None)
    monkeypatch.setattr("audio2midi.pipeline.command_version", lambda *a, **k: None)

    exit_code = main(
        [
            "Cli",
            "--title",
            "Custom Title",
            "--select",
            "Cli",
            "--model",
            "medium",
            "--instruments",
            "acoustic_piano",
            "--bpm",
            "86.5",
            "--beats-per-bar",
            "3",
            "--first-downbeat",
            "0.25",
            "--quantize",
            "--grid",
            "4",
        ]
    )
    assert exit_code == 0
    command = commands[0]
    assert command[command.index("--model") + 1] == "medium"
    assert command[command.index("--instruments") + 1] == "acoustic_piano"
    assert command[command.index("--bpm") + 1] == "86.5"
    assert command[command.index("--beats-per-bar") + 1] == "3"
    assert command[command.index("--first-downbeat") + 1] == "0.25"
    assert "--quantize" in command
    assert command[command.index("--grid") + 1] == "4"
    report = json.loads(
        (piece_dir / "Cli" / "audio2midi.report.json").read_text(encoding="utf-8")
    )
    assert report["parameters"]["model"] == "medium"
    assert report["parameters"]["bpm"] == 86.5
    assert report["parameters"]["quantize"] is True
    assert report["parameters"]["select"] == "Cli"
    assert report["parameters"]["title"] == "Custom Title"
    assert report["parameters"]["title_source"] == "flag"
    assert report["external_tools"]["muscriptor"]["command"] == command
    assert report["statistics"]["audio_duration_source"] == "midi_note_span"

    capsys.readouterr()
    monkeypatch.setattr(
        "audio2midi.pipeline.run_transcribe",
        lambda command, output_path, *, model, timeout=3600.0: (_ for _ in ()).throw(
            MuscriptorAuthError(
                "muscriptor failed (exit 1).\n\n"
                "This looks like Hugging Face gating or missing authentication.\n"
                "  1. Accept the model license on the model page: "
                "https://huggingface.co/MuScriptor/muscriptor-medium\n"
                "  2. Authenticate once on this machine: uvx hf auth login"
            )
        ),
    )
    out_dir = tmp_path / "sheet" / "Cli2"
    out_dir.mkdir()
    (out_dir / "Cli2.mp3").write_bytes(b"fake-audio")
    exit_code = main(["Cli2"])
    err = capsys.readouterr().err
    assert exit_code == 1
    assert "Error:" in err
    assert "uvx hf auth login" in err
    assert not (out_dir / "Cli2" / "transcribed.mid").exists()


# ---------------------------------------------------------------------------
# URL input handling
# ---------------------------------------------------------------------------


def test_youtube_video_id_parsing():
    assert youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://youtu.be/abc123XYZ_-") == "abc123XYZ_-"
    assert youtube_video_id("https://www.youtube.com/shorts/xyz987") == "xyz987"
    assert youtube_video_id("https://www.youtube.com/embed/emb456") == "emb456"
    assert youtube_video_id("https://example.com/audio") == ""


def test_audio_paths_url_target_uses_title_or_video_id(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sheet").mkdir()

    paths, title = AudioPaths.from_target(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )
    assert title == "dQw4w9WgXcQ"
    assert paths.piece_dir == (tmp_path / "sheet" / "dQw4w9WgXcQ").resolve()
    assert paths.work_dir == paths.piece_dir / "dQw4w9WgXcQ"
    assert paths.source_url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert paths.source_audio is None

    paths, title = AudioPaths.from_target(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ", title="\u767d\u6866\u6797"
    )
    assert title == "\u767d\u6866\u6797"
    assert paths.piece_dir == (tmp_path / "sheet" / "\u767d\u6866\u6797").resolve()
    assert paths.work_dir == paths.piece_dir / "\u767d\u6866\u6797"


def test_audio_paths_rejects_midi_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Mixed"
    piece_dir.mkdir(parents=True)
    midi = piece_dir / "Mixed.mid"
    midi.write_bytes(b"midi")
    with pytest.raises(ValueError, match="midi2xml"):
        AudioPaths.from_target(midi)


def test_audio_paths_mixed_dir_picks_audio(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Mixed"
    piece_dir.mkdir(parents=True)
    (piece_dir / "Mixed.mid").write_bytes(b"midi")
    (piece_dir / "Mixed.mp3").write_bytes(b"audio")
    paths, title = AudioPaths.from_target("Mixed")
    assert title == "Mixed"
    assert paths.source_audio == (piece_dir / "Mixed.mp3").resolve()
    assert paths.work_dir == (piece_dir / "Mixed").resolve()


def test_download_command_and_missing_ytdlp(monkeypatch, tmp_path):
    monkeypatch.setattr(download.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(download.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match=r"uv sync --extra audio"):
        download.resolve_ytdlp_command()

    monkeypatch.setattr(download.importlib.util, "find_spec", lambda name: object())
    command = download.build_download_command(
        "https://youtu.be/abc123", tmp_path / "work", "My Song"
    )
    assert command[0] == download.sys.executable
    assert command[1:3] == ["-m", "yt_dlp"]
    assert "-f" in command and "bestaudio/best" in command
    assert "-x" not in command
    assert "--audio-format" not in command
    assert "--audio-quality" not in command
    assert "mp3" not in command
    out = command[command.index("-o") + 1]
    assert out == str(tmp_path / "work" / "My Song.%(ext)s")
    assert command[-1] == "https://youtu.be/abc123"


def test_download_audio_keeps_original_format(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    captured: dict = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        template = command[command.index("-o") + 1]
        temp_path = Path(template.replace("%(ext)s", ".webm"))
        temp_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path.write_bytes(b"webm-bytes")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(download.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(download.subprocess, "run", fake_run)
    result = download.download_audio("https://youtu.be/abc123", work_dir, "Clip")
    assert result == work_dir / "Clip.webm"
    assert result.read_bytes() == b"webm-bytes"
    assert "--audio-format" not in captured["command"]
    assert list(work_dir.glob(".*.tmp*")) == []
    assert [p.name for p in work_dir.iterdir()] == ["Clip.webm"]


def test_download_failure_keeps_previous_audio(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    previous = work_dir / "Clip.m4a"
    previous.write_bytes(b"previous-audio")

    def failing_run(command, **kwargs):
        template = command[command.index("-o") + 1]
        temp_path = Path(template.replace("%(ext)s", ".m4a"))
        temp_path.write_bytes(b"partial-download")
        return subprocess.CompletedProcess(command, 1, "", "network error")

    monkeypatch.setattr(download.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(download.subprocess, "run", failing_run)
    with pytest.raises(RuntimeError, match="yt-dlp failed"):
        download.download_audio("https://youtu.be/abc123", work_dir, "Clip")
    assert previous.read_bytes() == b"previous-audio"
    assert [p.name for p in work_dir.iterdir()] == ["Clip.m4a"]


def test_muscriptor_version_uses_uvx_environment(monkeypatch):
    from audio2midi.transcribe import muscriptor_version

    captured: dict = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        return subprocess.CompletedProcess(command, 0, "0.4.0\n", "")

    monkeypatch.setattr("audio2midi.transcribe.subprocess.run", fake_run)
    config = Config(muscriptor_torch_backend="cu128")
    assert muscriptor_version(config) == "0.4.0"
    assert captured["command"][:4] == [
        "uvx",
        "--torch-backend=cu128",
        "--from",
        "muscriptor",
    ]
    assert "importlib.metadata" in captured["command"][-1]
    assert muscriptor_version(Config(muscriptor_bin="C:/local/muscriptor.exe")) is None


def test_auth_failure_detects_gated_repo_error_typo_fixed():
    from audio2midi.transcribe import is_auth_failure

    assert is_auth_failure("GatedRepoError: Cannot access gated repo")
    assert not is_auth_failure("CUDA out of memory")


# ---------------------------------------------------------------------------
# beat_this checkpoint prefetch (MuScriptor tempo detection workaround)
# ---------------------------------------------------------------------------


class _FakeHttpResponse:
    def __init__(self, data: bytes):
        self._buffer = io.BytesIO(data)

    def read(self, size: int = -1) -> bytes:
        return self._buffer.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture
def beat_cache_env(tmp_path, monkeypatch):
    data = b"tiny-beat-this-checkpoint"
    monkeypatch.setattr(beat_cache, "BEAT_THIS_CHECKPOINT_SIZE", len(data))
    monkeypatch.setattr(
        beat_cache,
        "BEAT_THIS_CHECKPOINT_SHA256",
        hashlib.sha256(data).hexdigest(),
    )
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch-home"))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("MUSCRIPTOR_SKIP_BEAT_CHECKPOINT", raising=False)
    return data


def test_beat_checkpoint_path_resolution(tmp_path, monkeypatch):
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert beat_cache.torch_hub_checkpoints_dir() == (
        tmp_path / "torch" / "hub" / "checkpoints"
    )
    monkeypatch.delenv("TORCH_HOME")
    assert beat_cache.torch_hub_checkpoints_dir() == (
        tmp_path / "xdg" / "torch" / "hub" / "checkpoints"
    )
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert beat_cache.torch_hub_checkpoints_dir() == (
        Path.home() / ".cache" / "torch" / "hub" / "checkpoints"
    )


def test_beat_checkpoint_uses_valid_cache_without_network(
    beat_cache_env, monkeypatch, capsys
):
    destination = beat_cache.beat_this_checkpoint_path()
    destination.parent.mkdir(parents=True)
    destination.write_bytes(beat_cache_env)

    def fail_urlopen(*args, **kwargs):
        raise AssertionError("network must not be used when cache is valid")

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fail_urlopen)
    assert beat_cache.ensure_beat_this_checkpoint() == destination
    assert capsys.readouterr().err == ""


def test_beat_checkpoint_downloads_and_verifies(beat_cache_env, monkeypatch):
    calls: list[dict] = []

    def fake_urlopen(url, *, timeout=None, context=None):
        calls.append({"url": url, "timeout": timeout, "context": context})
        return _FakeHttpResponse(beat_cache_env)

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fake_urlopen)
    destination = beat_cache.ensure_beat_this_checkpoint()
    assert destination == beat_cache.beat_this_checkpoint_path()
    assert destination.read_bytes() == beat_cache_env
    assert calls == [
        {
            "url": beat_cache.BEAT_THIS_CHECKPOINT_URL,
            "timeout": beat_cache.DEFAULT_TIMEOUT_SECONDS,
            "context": None,
        }
    ]
    assert list(destination.parent.glob("*.part")) == []


def test_beat_checkpoint_retries_without_verification_on_expired_cert(
    beat_cache_env, monkeypatch, capsys
):
    calls: list[dict] = []

    def fake_urlopen(url, *, timeout=None, context=None):
        calls.append({"url": url, "timeout": timeout, "context": context})
        if context is None:
            raise urllib.error.URLError(
                ssl.SSLCertVerificationError(
                    1, "certificate verify failed: certificate has expired"
                )
            )
        return _FakeHttpResponse(beat_cache_env)

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fake_urlopen)
    destination = beat_cache.ensure_beat_this_checkpoint()
    assert destination.read_bytes() == beat_cache_env
    assert len(calls) == 2
    assert calls[0]["context"] is None
    context = calls[1]["context"]
    assert context is not None
    assert context.verify_mode == ssl.CERT_NONE
    assert context.check_hostname is False
    err = capsys.readouterr().err
    assert "expired certificate" in err
    assert "SHA-256" in err


def test_beat_checkpoint_does_not_retry_on_other_network_errors(
    beat_cache_env, monkeypatch
):
    calls: list[dict] = []

    def fake_urlopen(url, *, timeout=None, context=None):
        calls.append({"url": url, "timeout": timeout, "context": context})
        raise urllib.error.URLError("Name or service not known")

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(beat_cache.BeatCheckpointError) as excinfo:
        beat_cache.ensure_beat_this_checkpoint()
    assert len(calls) == 1
    assert "Name or service not known" in str(excinfo.value)
    assert beat_cache.BEAT_THIS_CHECKPOINT_URL in str(excinfo.value)
    assert not beat_cache.beat_this_checkpoint_path().exists()


def test_beat_checkpoint_rejects_hash_mismatch_and_cleans_temp(
    beat_cache_env, monkeypatch
):
    monkeypatch.setattr(
        beat_cache.urllib.request,
        "urlopen",
        lambda url, *, timeout=None, context=None: _FakeHttpResponse(b"wrong-bytes"),
    )
    destination = beat_cache.beat_this_checkpoint_path()
    with pytest.raises(beat_cache.BeatCheckpointError, match="failed verification"):
        beat_cache.ensure_beat_this_checkpoint()
    assert not destination.exists()
    if destination.parent.exists():
        assert list(destination.parent.glob("*.part")) == []


def test_beat_checkpoint_redownloads_corrupt_cache(beat_cache_env, monkeypatch):
    destination = beat_cache.beat_this_checkpoint_path()
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"X" * len(beat_cache_env))  # same size, wrong hash
    monkeypatch.setattr(
        beat_cache.urllib.request,
        "urlopen",
        lambda url, *, timeout=None, context=None: _FakeHttpResponse(beat_cache_env),
    )
    assert beat_cache.ensure_beat_this_checkpoint() == destination
    assert destination.read_bytes() == beat_cache_env


def test_beat_checkpoint_skip_opt_out(beat_cache_env, monkeypatch, capsys):
    monkeypatch.setenv("MUSCRIPTOR_SKIP_BEAT_CHECKPOINT", "1")

    def fail_urlopen(*args, **kwargs):
        raise AssertionError("network must not be used when opt-out is set")

    monkeypatch.setattr(beat_cache.urllib.request, "urlopen", fail_urlopen)
    assert beat_cache.ensure_beat_this_checkpoint() is None
    assert not beat_cache.beat_this_checkpoint_path().exists()
    assert "MUSCRIPTOR_SKIP_BEAT_CHECKPOINT" in capsys.readouterr().err

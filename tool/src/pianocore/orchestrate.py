"""Shared orchestration for the linear wrapper CLIs (sheet2ly, audio2ly).

Wrappers are intentionally thin: they resolve the target once, build the
fixed stage argv chain, then call ``run_wrapper``. Every stage still runs as
its own subprocess with its own report, failure safety and exit code; the
wrapper adds a per-stage intermediate manifest for eyes-closed runs.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from pianocore.console import err, out
from pianocore.fs import file_record, remove_file_strict, sha256_file
from pianocore.report import build_report, param_help, write_report
from pianocore.tools import format_command


@dataclass
class StageSpec:
    name: str
    argv: list[str]


def make_stage_argv(
    stage_name: str,
    target: str | Path,
    *,
    title: str | None = None,
    env_file: Path | None = None,
    extra_args: list[str] | None = None,
) -> list[str]:
    argv = [sys.executable, "-m", stage_name, str(target)]
    if title is not None:
        argv.extend(["--title", str(title)])
    if env_file is not None:
        argv.extend(["--env-file", str(env_file)])
    if extra_args:
        argv.extend(extra_args)
    return argv


def _short_sha(sha: str | None) -> str:
    return (sha or "")[:12]


def inspect_hint(path: str | Path, *, final: bool = False) -> str:
    target = Path(path)
    suffix = target.suffix.lower()
    if final and suffix == ".ly":
        return "FINAL OUTPUT: compile with lilypond or read the LilyPond source"
    if suffix in {".musicxml", ".xml", ".mxl"}:
        return "MusicXML: open in MuseScore or a text editor to inspect notation"
    if suffix in {".mid", ".midi"}:
        return "MIDI: play/import in a MIDI player or MuseScore to check notes"
    if suffix == ".ly":
        return "LilyPond: read or compile with lilypond"
    if suffix == ".json":
        return "report/metadata: parameters, hashes and warnings"
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}:
        return "image: open in an image viewer to inspect"
    if suffix in {".mp3", ".wav", ".flac", ".ogg"}:
        return "audio: play to inspect"
    if suffix == ".pdf":
        return "PDF: open in a PDF viewer"
    return "file: open to inspect"


def _read_json(path: Path) -> dict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _normalized_stats(stage: str, report: dict) -> dict:
    stats = report.get("statistics")
    if not isinstance(stats, dict):
        stats = {}
    warnings = report.get("warnings")
    if not isinstance(warnings, list):
        warnings = []
    result: dict = {}
    if stage == "audio2midi":
        if "total_notes" in stats:
            result["notes"] = stats.get("total_notes")
        if "audio_duration_seconds" in stats:
            result["duration_seconds"] = stats.get("audio_duration_seconds")
        if "detected_tempo_bpm" in stats:
            result["tempo_bpm"] = stats.get("detected_tempo_bpm")
        if "detected_time_signature" in stats:
            result["time_signature"] = stats.get("detected_time_signature")
        tracks = stats.get("tracks")
        if isinstance(tracks, list):
            result["tracks"] = len(tracks)
    elif stage == "midi2xml":
        if "measures" in stats:
            result["measures"] = stats.get("measures")
        cleaning = stats.get("cleaning")
        if isinstance(cleaning, dict):
            result["clean_ran"] = cleaning.get("ran")
            clean_stats = cleaning.get("stats")
            if isinstance(clean_stats, dict):
                result["cleaning_raw_notes"] = clean_stats.get("raw_notes")
                result["cleaning_clean_notes"] = clean_stats.get("clean_notes")
                result["cleaning_merges"] = clean_stats.get("merges")
                result["cleaning_drops"] = clean_stats.get("dropped_short_notes")
    elif stage == "sheet2xml":
        if "pages" in stats:
            result["pages"] = stats.get("pages")
        if "merged_measures" in stats:
            result["measures"] = stats.get("merged_measures")
        if "merged_note_count" in stats:
            result["notes"] = stats.get("merged_note_count")
        if "merged_rest_count" in stats:
            result["rests"] = stats.get("merged_rest_count")
        prep = stats.get("prep")
        if isinstance(prep, dict):
            result["prep"] = bool(prep.get("enabled"))
        derived = stats.get("derived_midi")
        if isinstance(derived, dict) and derived.get("produced"):
            result["derived_midi"] = True
            result["derived_midi_rh_notes"] = derived.get("rh_notes")
            result["derived_midi_lh_notes"] = derived.get("lh_notes")
            result["derived_midi_notes"] = derived.get("total_notes")
            result["derived_midi_ties_merged"] = derived.get("ties_merged")
    elif stage == "xml2ly":
        if "measures" in stats:
            result["measures"] = stats.get("measures")
        if "chunks" in stats:
            result["chunks"] = stats.get("chunks")
    result["warnings"] = len(warnings)
    return result


def _stage_artifacts(
    outputs: list,
    *,
    work_dir: Path,
    is_final_stage: bool,
) -> list[dict]:
    artifacts: list[dict] = []
    seen: set[Path] = set()
    for entry in outputs:
        if not isinstance(entry, dict):
            continue
        path_text = entry.get("path")
        if not isinstance(path_text, str) or not path_text:
            continue
        path = Path(path_text)
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved in seen:
            continue
        seen.add(resolved)
        sha = entry.get("sha256")
        if not isinstance(sha, str) or not sha:
            if path.is_file():
                try:
                    sha = sha256_file(path)
                except OSError:
                    sha = None
            else:
                sha = None
        size = entry.get("size")
        if not isinstance(size, int):
            try:
                size = path.stat().st_size if path.is_file() else None
            except OSError:
                size = None
        is_final = bool(
            is_final_stage
            and path.suffix.lower() == ".ly"
            and path.parent.resolve() == work_dir.resolve()
        )
        artifacts.append(
            {
                "path": str(path),
                "size": size,
                "sha256": sha,
                "short_sha256": _short_sha(sha),
                "final": is_final,
                "hint": inspect_hint(path, final=is_final),
            }
        )
    return artifacts


def _entry_from_report(
    *,
    index: int,
    total: int,
    spec: StageSpec,
    status: str,
    runtime_seconds: float,
    report: dict,
    report_path: Path,
    work_dir: Path,
    is_final_stage: bool,
) -> dict:
    inputs = []
    raw_inputs = report.get("inputs")
    if isinstance(raw_inputs, list):
        for entry in raw_inputs:
            if isinstance(entry, dict) and entry.get("path"):
                inputs.append(
                    {
                        "path": entry.get("path"),
                        "size": entry.get("size"),
                        "sha256": entry.get("sha256"),
                        "short_sha256": _short_sha(entry.get("sha256")),
                        "role": entry.get("role"),
                    }
                )
    outputs = report.get("outputs")
    if not isinstance(outputs, list):
        outputs = []
    artifacts = _stage_artifacts(
        outputs, work_dir=work_dir, is_final_stage=is_final_stage
    )
    warnings = report.get("warnings")
    if not isinstance(warnings, list):
        warnings = []
    external_tools = report.get("external_tools")
    if not isinstance(external_tools, dict):
        external_tools = {}
    report_file = None
    if report_path.is_file():
        record = file_record(report_path)
        report_file = {
            "path": str(report_path),
            "size": record["size"],
            "sha256": record["sha256"],
            "short_sha256": _short_sha(record["sha256"]),
            "hint": "report: parameters, effective values and warnings",
        }
    return {
        "index": index,
        "total": total,
        "stage": spec.name,
        "status": status,
        "runtime_seconds": round(float(runtime_seconds), 3),
        "argv": list(spec.argv),
        "argv_line": format_command(spec.argv),
        "inputs": inputs,
        "artifacts": artifacts,
        "report_path": str(report_path),
        "report_exists": report_path.is_file(),
        "report_file": report_file,
        "statistics": _normalized_stats(spec.name, report),
        "warnings": warnings,
        "warning_count": len(warnings),
        "external_tools": external_tools,
        "error": report.get("error") if status == "failed" else None,
    }


def _not_run_entry(index: int, total: int, spec: StageSpec, reason: str) -> dict:
    return {
        "index": index,
        "total": total,
        "stage": spec.name,
        "status": "not_run",
        "runtime_seconds": None,
        "argv": list(spec.argv),
        "argv_line": format_command(spec.argv),
        "inputs": [],
        "artifacts": [],
        "report_path": None,
        "report_exists": False,
        "report_file": None,
        "statistics": {},
        "warnings": [],
        "warning_count": 0,
        "external_tools": {},
        "error": reason,
    }


def _dedupe_records(records: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    result: list[dict] = []
    for record in records:
        key = (record.get("path"), record.get("role"))
        if key in seen:
            continue
        seen.add(key)
        result.append(record)
    return result


def _manifest_text(
    *,
    wrapper_name: str,
    target: str,
    title: str,
    work_dir: Path,
    entries: list[dict],
    final_output: dict | None,
    wrapper_report_path: Path,
    failed_stage: dict | None,
    failed_exit_code: int | None,
    reproduce_command: str | None,
) -> str:
    lines: list[str] = []
    lines.append(f"=== {wrapper_name} manifest ===")
    lines.append(f"Target: {target}")
    lines.append(f"Title: {title}")
    lines.append(f"Work dir: {work_dir}")
    ok_count = sum(1 for e in entries if e["status"] == "ok")
    failed_count = sum(1 for e in entries if e["status"] == "failed")
    not_run_count = sum(1 for e in entries if e["status"] == "not_run")
    lines.append(
        f"Stages: {len(entries)} (ok={ok_count}, failed={failed_count}, "
        f"not-run={not_run_count})"
    )
    if failed_stage is not None:
        lines.append("")
        lines.append(f"FAILED STAGE: {failed_stage['stage']}")
        lines.append(f"Exit code: {failed_exit_code}")
        lines.append(f"Failed report: {failed_stage.get('report_path')}")
        if failed_stage.get("error"):
            error_text = str(failed_stage["error"]).replace("\r", "").strip()
            first_line = error_text.splitlines()[0] if error_text else ""
            lines.append(f"Error: {first_line}")
        if reproduce_command:
            lines.append(f"Reproduce: {reproduce_command}")
    lines.append("")

    for entry in entries:
        status_label = {
            "ok": "OK",
            "failed": "FAILED",
            "not_run": "NOT RUN",
        }.get(entry["status"], entry["status"].upper())
        runtime = (
            f"{entry['runtime_seconds']:.2f}s"
            if entry.get("runtime_seconds") is not None
            else "n/a"
        )
        header = (
            f"[{entry['index']}/{entry['total']}] {entry['stage']} "
            f"{'.' * 3} {status_label}  {runtime}"
        )
        lines.append(header)
        if entry["status"] == "not_run":
            lines.append(f"  reason: {entry.get('error') or 'not run'}")
            lines.append("")
            continue
        lines.append(f"  argv: {entry['argv_line']}")
        if entry["inputs"]:
            lines.append("  inputs:")
            for record in entry["inputs"]:
                size = record.get("size")
                size_text = f"{size} B" if isinstance(size, int) else "size=?"
                role = f" role={record['role']}" if record.get("role") else ""
                lines.append(
                    f"    {record.get('path')}  {size_text}  "
                    f"sha256={record.get('short_sha256')}{role}"
                )
        else:
            lines.append("  inputs: (none recorded)")
        if entry["artifacts"]:
            lines.append("  outputs:")
            width = max(len(str(a.get("path"))) for a in entry["artifacts"])
            for artifact in entry["artifacts"]:
                size = artifact.get("size")
                size_text = f"{size} B" if isinstance(size, int) else "size=?"
                marker = "*" if artifact.get("final") else " "
                lines.append(
                    f"   {marker} {str(artifact.get('path')):<{width}}  "
                    f"{size_text}  sha256={artifact.get('short_sha256')}  "
                    f"{artifact.get('hint')}"
                )
        else:
            lines.append("  outputs: (none recorded)")
        if entry["statistics"]:
            stat_parts = []
            for key, value in entry["statistics"].items():
                stat_parts.append(f"{key}={value}")
            lines.append("  stats: " + ", ".join(stat_parts))
        else:
            lines.append("  stats: none")
        if entry["warning_count"]:
            lines.append(
                f"  warnings: {entry['warning_count']} (full list in "
                f"{entry['report_path']})"
            )
        else:
            lines.append("  warnings: none")
        lines.append(f"  report: {entry['report_path']}")
        if entry["status"] == "failed":
            lines.append(f"  reproduce: {entry['argv_line']}")
        lines.append("")

    if final_output is not None:
        lines.append("=== FINAL OUTPUT ===")
        lines.append(
            f"{final_output['path']}  {final_output.get('size')} B  "
            f"sha256={final_output.get('short_sha256')}  {final_output.get('hint')}"
        )
    else:
        lines.append("=== FINAL OUTPUT: not produced ===")
    lines.append("")
    lines.append(f"Manifest written to: {wrapper_report_path}")
    return "\n".join(lines)


def run_wrapper(
    *,
    wrapper_name: str,
    target: str,
    work_dir: Path,
    piece_dir: Path,
    title: str,
    title_source: str,
    select: str | int | None,
    env_file: Path | None,
    stages: list[StageSpec],
    forwarded_parameters: dict,
    available_parameters: list[dict],
) -> int:
    started = time.perf_counter()
    work_dir = Path(work_dir).resolve()
    wrapper_report_path = work_dir / f"{wrapper_name}.report.json"
    wrapper_failed_report_path = work_dir / f"{wrapper_name}.failed.report.json"
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        err(f"Error: could not create work directory {work_dir}: {exc}")
        return 1

    entries: list[dict] = []
    all_warnings: list[str] = []
    aggregated_inputs: list[dict] = []
    aggregated_outputs: list[dict] = []
    aggregated_external_tools: dict = {}
    failed = False
    failure_code: int | None = None
    failure_reproduce: str | None = None
    failed_stage_entry: dict | None = None

    for index, spec in enumerate(stages, start=1):
        total = len(stages)
        if failed:
            entries.append(
                _not_run_entry(
                    index,
                    total,
                    spec,
                    reason="not run: earlier stage failed",
                )
            )
            continue

        stage_started = time.perf_counter()
        error_text: str | None = None
        try:
            proc = subprocess.run(spec.argv)
            returncode = int(proc.returncode)
        except OSError as exc:
            returncode = 1
            error_text = f"could not start stage subprocess: {exc}"
        elapsed = time.perf_counter() - stage_started

        if returncode == 0:
            report_path = work_dir / f"{spec.name}.report.json"
            report = _read_json(report_path)
            if report is None:
                returncode = 1
                error_text = (
                    f"stage exited 0 but did not write report {report_path}"
                )
            else:
                entry = _entry_from_report(
                    index=index,
                    total=total,
                    spec=spec,
                    status="ok",
                    runtime_seconds=elapsed,
                    report=report,
                    report_path=report_path,
                    work_dir=work_dir,
                    is_final_stage=(index == total),
                )
                entries.append(entry)
                all_warnings.extend(entry["warnings"])
                aggregated_inputs.extend(entry["inputs"])
                aggregated_outputs.extend(entry["artifacts"])
                if entry["external_tools"]:
                    aggregated_external_tools[spec.name] = entry["external_tools"]
                continue

        # Failed stage: prefer its failed report; keep previous good outputs/report.
        failed = True
        failure_code = returncode
        failure_reproduce = format_command(spec.argv)
        failed_report_path = work_dir / f"{spec.name}.failed.report.json"
        failed_report = _read_json(failed_report_path) or {}
        if error_text is None:
            error_text = failed_report.get("error") or (
                f"stage exited with code {returncode}"
            )
        report_for_entry = dict(failed_report)
        if not report_for_entry:
            report_for_entry = {"status": "failed", "error": error_text}
        else:
            report_for_entry.setdefault("error", error_text)
            report_for_entry["status"] = "failed"
        entry = _entry_from_report(
            index=index,
            total=total,
            spec=spec,
            status="failed",
            runtime_seconds=elapsed,
            report=report_for_entry,
            report_path=failed_report_path,
            work_dir=work_dir,
            is_final_stage=(index == total),
        )
        entry["error"] = error_text
        entries.append(entry)
        failed_stage_entry = entry
        all_warnings.extend(entry["warnings"])
        aggregated_inputs.extend(entry["inputs"])
        aggregated_outputs.extend(entry["artifacts"])
        if entry["external_tools"]:
            aggregated_external_tools[spec.name] = entry["external_tools"]

    final_output: dict | None = None
    if not failed and entries:
        final_stage_entry = entries[-1]
        final_artifacts = [
            artifact
            for artifact in final_stage_entry["artifacts"]
            if artifact.get("final")
        ]
        if final_artifacts:
            final_output = final_artifacts[0]

    status = "failed" if failed else "ok"
    runtime_seconds = time.perf_counter() - started
    inputs = _dedupe_records(aggregated_inputs)
    outputs = _dedupe_records(aggregated_outputs)
    parameters = {
        "target": target,
        "title": title,
        "title_source": title_source,
        "select": select,
        "env_file": str(env_file) if env_file else None,
        **forwarded_parameters,
    }
    statistics: dict = {
        "stage_count": len(entries),
        "completed_stages": sum(1 for e in entries if e["status"] == "ok"),
        "failed_stages": sum(1 for e in entries if e["status"] == "failed"),
        "not_run_stages": sum(1 for e in entries if e["status"] == "not_run"),
        "validator_warning_count": len(all_warnings),
    }
    if failed_stage_entry is not None:
        statistics["failed_stage"] = failed_stage_entry["stage"]
        statistics["failed_stage_exit_code"] = failure_code
    report = build_report(
        wrapper_name,
        inputs=inputs,
        outputs=outputs,
        parameters=parameters,
        available_parameters=param_help(available_parameters),
        runtime_seconds=runtime_seconds,
        external_tools=aggregated_external_tools,
        statistics=statistics,
        status=status,
        error=(
            failed_stage_entry.get("error") if failed_stage_entry else None
        ),
        warnings=all_warnings,
    )
    report.update(
        {
            "target": target,
            "work_dir": str(work_dir),
            "piece_dir": str(Path(piece_dir).resolve()),
            "title": title,
            "title_source": title_source,
            "select": select,
            "env_file": str(env_file) if env_file else None,
            "manifest": entries,
            "stages": entries,
            "final_output": final_output,
        }
    )
    if failed_stage_entry is not None:
        report["failed_stage"] = failed_stage_entry["stage"]
        report["failed_report_path"] = failed_stage_entry["report_path"]
        report["reproduce_command"] = failure_reproduce

    manifest_text = _manifest_text(
        wrapper_name=wrapper_name,
        target=target,
        title=title,
        work_dir=work_dir,
        entries=entries,
        final_output=final_output,
        wrapper_report_path=(
            wrapper_failed_report_path if failed else wrapper_report_path
        ),
        failed_stage=failed_stage_entry,
        failed_exit_code=failure_code,
        reproduce_command=failure_reproduce,
    )
    if failed:
        write_report(wrapper_failed_report_path, report)
    else:
        remove_file_strict(wrapper_failed_report_path)
        write_report(wrapper_report_path, report)

    for line in manifest_text.splitlines():
        out(line)
    return failure_code if failed else 0


def _common_available_parameters() -> list[dict]:
    return [
        {
            "name": "--title/-t",
            "default": None,
            "description": "Song title override (resolved once and forwarded to every stage).",
            "group": "target",
        },
        {
            "name": "--select",
            "default": None,
            "description": "Target name, stem, or 1-based index when a piece has multiple inputs.",
            "group": "target",
        },
        {
            "name": "--env-file",
            "default": None,
            "description": "Path to a .env file (resolved once and forwarded to every stage).",
            "group": "environment",
        },
    ]


def wrapper_available_parameters(wrapper_name: str) -> list[dict]:
    common = _common_available_parameters()
    if wrapper_name == "sheet2ly":
        return common + [
            {
                "name": "--sheet-prep",
                "default": False,
                "description": "Forward --prep (light scan prep) to sheet2xml.",
                "group": "sheet2xml",
            },
            {
                "name": "--sheet-max-skew",
                "default": 3.0,
                "description": "Forward --max-skew to sheet2xml.",
                "group": "sheet2xml",
            },
            {
                "name": "--sheet-midi",
                "default": False,
                "description": "Forward --midi to sheet2xml to derive recognized.mid.",
                "group": "sheet2xml",
            },
            {
                "name": "--xml-chunk-seconds",
                "default": 20.0,
                "description": "Forward --chunk-seconds to xml2ly.",
                "group": "xml2ly",
            },
        ]
    if wrapper_name == "audio2ly":
        return common + [
            {
                "name": "--audio-model",
                "default": None,
                "description": "Forward --model to audio2midi (when set).",
                "group": "audio2midi",
            },
            {
                "name": "--audio-instruments",
                "default": None,
                "description": "Forward --instruments to audio2midi (when set).",
                "group": "audio2midi",
            },
            {
                "name": "--midi-clean/--midi-no-clean",
                "default": None,
                "description": "Forward --clean/--no-clean to midi2xml (default: auto).",
                "group": "midi2xml",
            },
            {
                "name": "--midi-merge-gap-ms",
                "default": 30.0,
                "description": "Forward --merge-gap-ms to midi2xml.",
                "group": "midi2xml",
            },
            {
                "name": "--xml-chunk-seconds",
                "default": 20.0,
                "description": "Forward --chunk-seconds to xml2ly.",
                "group": "xml2ly",
            },
        ]
    return common


def build_wrapper_parser(wrapper_name: str) -> argparse.ArgumentParser:
    epilog = (
        "For any other knob, run the atomic stage directly "
        "(for example `uv run sheet2xml --help`, `uv run midi2xml --help`, "
        "or `uv run xml2ly --help`)."
    )
    if wrapper_name == "sheet2ly":
        parser = argparse.ArgumentParser(
            prog="sheet2ly",
            description=(
                "sheet2ly wrapper: sheet2xml -> xml2ly in one eyes-closed run. "
                "Every stage always runs from scratch; intermediate artifacts "
                "and a per-stage manifest are reported."
            ),
            epilog=epilog,
        )
        target_help = (
            "Piece directory under sheet/ with sheet images/PDF, or path to a "
            ".pdf/image file"
        )
        desc = (
            "Sheet input -> final .ly in one command (sheet2xml then xml2ly). "
            "All stages run in order from scratch."
        )
    else:
        parser = argparse.ArgumentParser(
            prog="audio2ly",
            description=(
                "audio2ly wrapper: audio2midi -> midi2xml -> xml2ly in one "
                "eyes-closed run. Every stage always runs from scratch; "
                "intermediate artifacts and a per-stage manifest are reported."
            ),
            epilog=epilog,
        )
        target_help = (
            "Piece directory under sheet/ with an audio file, path to an audio "
            "file, or a YouTube URL"
        )
        desc = (
            "Audio (or YouTube URL) -> final .ly in one command (audio2midi, "
            "midi2xml, xml2ly). All stages run in order from scratch."
        )
    parser.description = desc
    target = parser.add_argument_group("target options")
    target.add_argument("target", help=target_help)
    target.add_argument(
        "--title",
        "-t",
        default=None,
        help="Song title override (resolved once; default: opaque target name)",
    )
    target.add_argument(
        "--select",
        default=None,
        help="Target name, stem, or 1-based index when a piece has multiple inputs",
    )

    if wrapper_name == "sheet2ly":
        sheet = parser.add_argument_group("sheet2xml options")
        sheet.add_argument(
            "--sheet-prep",
            action="store_true",
            default=False,
            help="Forward --prep (light scan prep) to sheet2xml (default: off)",
        )
        sheet.add_argument(
            "--sheet-max-skew",
            type=float,
            default=3.0,
            help="Forward --max-skew to sheet2xml (default: 3; only with --sheet-prep)",
        )
        sheet.add_argument(
            "--sheet-midi",
            action="store_true",
            default=False,
            help="Forward --midi to sheet2xml to derive recognized.mid (default: off)",
        )
    else:
        audio = parser.add_argument_group("audio2midi options")
        audio.add_argument(
            "--audio-model",
            default=None,
            help="Forward --model to audio2midi (default: audio2midi/stage env default)",
        )
        audio.add_argument(
            "--audio-instruments",
            default=None,
            help="Forward --instruments to audio2midi (default: audio2midi/stage env default)",
        )
        midi = parser.add_argument_group("midi2xml options")
        midi.add_argument(
            "--midi-clean",
            dest="midi_clean",
            action="store_true",
            default=None,
            help=(
                "Forward --clean to midi2xml (default: auto - on only for a "
                "matching audio2midi report)"
            ),
        )
        midi.add_argument(
            "--midi-no-clean",
            dest="midi_clean",
            action="store_false",
            default=None,
            help="Forward --no-clean to midi2xml",
        )
        midi.add_argument(
            "--midi-merge-gap-ms",
            type=float,
            default=30.0,
            help="Forward --merge-gap-ms to midi2xml (default: 30)",
        )

    xml_group = parser.add_argument_group("xml2ly options")
    xml_group.add_argument(
        "--xml-chunk-seconds",
        type=float,
        default=20.0,
        help="Forward --chunk-seconds to xml2ly (default: 20)",
    )

    environment = parser.add_argument_group("environment and config")
    environment.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path to .env file (resolved once; default: .env discovered from the working directory)",
    )
    return parser


def _resolve_env_file(args) -> Path | None:
    if args.env_file is None:
        return None
    path = Path(args.env_file).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Env file not found: {path}")
    return path


def sheet2ly_main(argv: list[str] | None = None) -> int:
    from sheet2xml.models import Sheet2XmlPaths

    parser = build_wrapper_parser("sheet2ly")
    args = parser.parse_args(argv)
    try:
        env_file = _resolve_env_file(args)
        paths, title = Sheet2XmlPaths.from_target(
            args.target, title=args.title, select=args.select
        )
        first_extra: list[str] = []
        if paths.source_kind == "pdf":
            first_target: str | Path = paths.source_files[0]
        elif paths.source_kind == "image" and len(paths.source_files) == 1:
            first_target = paths.source_files[0]
        elif paths.source_kind == "image" and len(paths.source_files) > 1:
            first_target = paths.piece_dir
            first_extra.extend(["--select", paths.target_key])
        else:
            first_target = str(args.target)
        if args.sheet_prep:
            first_extra.append("--prep")
        first_extra.extend(["--max-skew", f"{args.sheet_max_skew:g}"])
        if args.sheet_midi:
            first_extra.append("--midi")

        work_dir = paths.work_dir
        stages = [
            StageSpec(
                "sheet2xml",
                make_stage_argv(
                    "sheet2xml",
                    first_target,
                    title=title,
                    env_file=env_file,
                    extra_args=first_extra,
                ),
            ),
            StageSpec(
                "xml2ly",
                make_stage_argv(
                    "xml2ly",
                    work_dir / "recognized.musicxml",
                    title=title,
                    env_file=env_file,
                    extra_args=["--chunk-seconds", f"{args.xml_chunk_seconds:g}"],
                ),
            ),
        ]
        forwarded = {
            "sheet_prep": bool(args.sheet_prep),
            "sheet_max_skew": args.sheet_max_skew,
            "sheet_midi": bool(args.sheet_midi),
            "xml_chunk_seconds": args.xml_chunk_seconds,
        }
        return run_wrapper(
            wrapper_name="sheet2ly",
            target=str(args.target),
            work_dir=work_dir,
            piece_dir=paths.piece_dir,
            title=title,
            title_source="flag" if args.title else "derived",
            select=args.select,
            env_file=env_file,
            stages=stages,
            forwarded_parameters=forwarded,
            available_parameters=wrapper_available_parameters("sheet2ly"),
        )
    except (FileNotFoundError, ValueError, RuntimeError, OSError) as exc:
        err(f"Error: {exc}")
        return 1


def audio2ly_main(argv: list[str] | None = None) -> int:
    from audio2midi.models import AudioPaths

    parser = build_wrapper_parser("audio2ly")
    args = parser.parse_args(argv)
    try:
        env_file = _resolve_env_file(args)
        paths, title = AudioPaths.from_target(
            args.target, title=args.title, select=args.select
        )
        if paths.source_url:
            first_target: str | Path = paths.source_url
        elif paths.source_audio is not None:
            first_target = paths.source_audio
        else:
            first_target = str(args.target)
        audio_extra: list[str] = []
        if args.audio_model is not None:
            audio_extra.extend(["--model", args.audio_model])
        if args.audio_instruments is not None:
            audio_extra.extend(["--instruments", args.audio_instruments])
        midi_extra: list[str] = []
        if args.midi_clean is True:
            midi_extra.append("--clean")
        elif args.midi_clean is False:
            midi_extra.append("--no-clean")
        midi_extra.extend(["--merge-gap-ms", f"{args.midi_merge_gap_ms:g}"])
        work_dir = paths.work_dir
        stages = [
            StageSpec(
                "audio2midi",
                make_stage_argv(
                    "audio2midi",
                    first_target,
                    title=title,
                    env_file=env_file,
                    extra_args=audio_extra,
                ),
            ),
            StageSpec(
                "midi2xml",
                make_stage_argv(
                    "midi2xml",
                    work_dir / "transcribed.mid",
                    title=title,
                    env_file=env_file,
                    extra_args=midi_extra,
                ),
            ),
            StageSpec(
                "xml2ly",
                make_stage_argv(
                    "xml2ly",
                    work_dir / "structured.musicxml",
                    title=title,
                    env_file=env_file,
                    extra_args=["--chunk-seconds", f"{args.xml_chunk_seconds:g}"],
                ),
            ),
        ]
        forwarded = {
            "audio_model": args.audio_model,
            "audio_instruments": args.audio_instruments,
            "midi_clean": args.midi_clean,
            "midi_merge_gap_ms": args.midi_merge_gap_ms,
            "xml_chunk_seconds": args.xml_chunk_seconds,
        }
        return run_wrapper(
            wrapper_name="audio2ly",
            target=str(args.target),
            work_dir=work_dir,
            piece_dir=paths.piece_dir,
            title=title,
            title_source="flag" if args.title else "derived",
            select=args.select,
            env_file=env_file,
            stages=stages,
            forwarded_parameters=forwarded,
            available_parameters=wrapper_available_parameters("audio2ly"),
        )
    except (FileNotFoundError, ValueError, RuntimeError, OSError) as exc:
        err(f"Error: {exc}")
        return 1

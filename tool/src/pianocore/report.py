from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .fs import atomic_write_json


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def build_report(
    stage: str,
    *,
    inputs: list[dict[str, Any]],
    outputs: list[dict[str, Any]],
    parameters: dict[str, Any],
    available_parameters: list[dict[str, Any]],
    runtime_seconds: float,
    external_tools: dict[str, Any] | None = None,
    statistics: dict[str, Any] | None = None,
    status: str = "ok",
    error: str | None = None,
    notes: list[str] | None = None,
    warnings: list[str] | None = None,
    source_type: str | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "stage": stage,
        "status": status,
        "timestamp": utc_now(),
        "runtime_seconds": round(float(runtime_seconds), 3),
        "inputs": inputs,
        "outputs": outputs,
        "parameters": parameters,
        "available_parameters": available_parameters,
        "external_tools": external_tools or {},
        "statistics": statistics or {},
    }
    if source_type is not None:
        report["source_type"] = source_type
    if error is not None:
        report["error"] = error
    if notes:
        report["notes"] = notes
    if warnings is not None:
        report["warnings"] = warnings
    return report


def write_report(path: Path, report: dict[str, Any]) -> None:
    atomic_write_json(path, report)


def param_help(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize available-parameter metadata for reports."""
    normalized: list[dict[str, Any]] = []
    for entry in entries:
        item = {
            "name": entry["name"],
            "default": entry.get("default"),
            "description": entry.get("description", ""),
        }
        if entry.get("group"):
            item["group"] = entry["group"]
        normalized.append(item)
    return normalized

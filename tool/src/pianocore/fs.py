from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_record(path: Path, *, role: str | None = None) -> dict[str, Any]:
    resolved = Path(path).resolve()
    record: dict[str, Any] = {
        "path": str(resolved),
        "sha256": sha256_file(resolved),
        "size": resolved.stat().st_size,
    }
    if role is not None:
        record["role"] = role
    return record


def directory_records(directory: Path, *, role: str | None = None) -> list[dict[str, Any]]:
    root = Path(directory)
    if not root.exists():
        return []
    records = [
        file_record(path, role=role)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    ]
    return records


def outputs_records(paths: list[Path], *, role_map: dict[Path, str] | None = None) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for path in paths:
        resolved = Path(path).resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_dir():
            records.extend(directory_records(resolved))
        elif resolved.is_file():
            role = role_map.get(Path(path)) if role_map else None
            records.append(file_record(resolved, role=role))
    return records


def replace_file(temp_path: Path, destination: Path) -> None:
    """Atomically replace ``destination`` with ``temp_path``; name the target on failure."""
    source = Path(temp_path)
    target = Path(destination)
    try:
        os.replace(source, target)
    except OSError as exc:
        raise OSError(
            f"Could not replace output file {target}: {exc}"
        ) from exc


def replace_directory(temp_dir: Path, destination: Path) -> None:
    """Swap a staged temp directory into ``destination``, keeping the old one until success."""
    source = Path(temp_dir)
    target = Path(destination)
    backup: Path | None = None
    if target.exists():
        backup = target.parent / (
            f".{target.name}.old.{os.getpid()}.{uuid.uuid4().hex[:12]}"
        )
        try:
            os.rename(target, backup)
        except OSError as exc:
            raise OSError(
                f"Could not replace output directory {target}: "
                f"could not move the existing directory aside: {exc}"
            ) from exc
    try:
        os.rename(source, target)
    except OSError as exc:
        if backup is not None and not target.exists():
            try:
                os.rename(backup, target)
            except OSError:
                pass
        raise OSError(
            f"Could not replace output directory {target}: {exc}"
        ) from exc
    if backup is not None:
        try:
            if backup.is_dir():
                shutil.rmtree(backup)
            else:
                backup.unlink()
        except OSError as exc:
            raise OSError(
                f"Could not remove previous output directory {backup} "
                f"after replacing {target}: {exc}"
            ) from exc


def remove_file_strict(path: Path) -> None:
    """Remove a file if present, surfacing deletion errors with the file name."""
    target = Path(path)
    if not target.exists():
        return
    try:
        target.unlink()
    except OSError as exc:
        raise OSError(f"Could not remove output file {target}: {exc}") from exc


def atomic_write_bytes(path: Path, data: bytes) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        replace_file(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(
        path,
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
    )


def temp_output_path(path: Path, *, suffix: str | None = None) -> Path:
    """Reserve a deterministic-style temp sibling path for staged subprocess output."""
    target = Path(path)
    token = uuid.uuid4().hex[:12]
    ext = target.suffix if suffix is None else suffix
    return target.parent / f".{target.stem}.{os.getpid()}.{token}.tmp{ext}"


def remove_path(path: Path) -> None:
    target = Path(path)
    if target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
    else:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass


def same_path(a: Path, b: Path) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def refuse_output_overwriting_inputs(inputs: list[Path], outputs: list[Path]) -> None:
    """Raise when any planned output path resolves to one of the input paths."""
    input_paths = [Path(p).resolve() for p in inputs if p is not None]
    for output in outputs:
        resolved = Path(output).resolve()
        if resolved in input_paths:
            raise ValueError(
                f"Refusing to overwrite input file with stage output: {resolved}"
            )

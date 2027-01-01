from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from pianocore.fs import sha256_file
from pianocore.tools import format_command

from sheet2xml.raster import render_pdf_page

# homr 1.0.0, verified on Windows on 2027-01-01:
# - The base `homr` package omits onnxruntime; `homr[cpu]` installs the CPU
#   ONNX Runtime used by the verified run, pinned to the verified version.
# - homr requires Python >=3.11,<3.16 and this project allows 3.10; pinning
#   --python 3.12 keeps uvx on the verified interpreter.
# - --no-config and --default-index force public PyPI and ignore user-level uv
#   config, which may point at a private registry.
# - homr is pinned to the verified version for reproducibility.
# Only those demonstrably needed options are pinned.
HOMR_VERIFIED_VERSION = "1.0.0"
HOMR_VERIFIED_DATE = "2027-01-01"
HOMR_PYTHON_VERSION = "3.12"
HOMR_PYPI_INDEX = "https://pypi.org/simple"
HOMR_PACKAGE = f"homr[cpu]=={HOMR_VERIFIED_VERSION}"

_XML_GLOBS = ("*.musicxml", "*.xml", "*.mxl")


class OMRError(RuntimeError):
    pass


@dataclass
class PageRunResult:
    output_path: Path
    argv: list[str]
    cwd: str
    image_name: str
    image_sha256: str
    elapsed_seconds: float


def _uvx_base() -> list[str]:
    if shutil.which("uvx") is None:
        raise OMRError(
            "sheet2xml needs `uvx` on PATH to run homr (https://docs.astral.sh/uv/). "
            "Install uv, then re-run."
        )
    return [
        "uvx",
        "--no-config",
        "--default-index",
        HOMR_PYPI_INDEX,
        "--python",
        HOMR_PYTHON_VERSION,
        "--from",
        HOMR_PACKAGE,
    ]


def resolve_homr_command() -> list[str]:
    return [*_uvx_base(), "homr"]


def homr_version(*, timeout: float = 120.0) -> str | None:
    """Best-effort homr version from the uvx environment."""
    try:
        argv = [
            *_uvx_base(),
            "python",
            "-c",
            "import importlib.metadata as m; print(m.version('homr'))",
        ]
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError, RuntimeError):
        return None
    if proc.returncode != 0:
        return None
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line:
            return line
    return None


def _existing_xml(directory: Path) -> set[Path]:
    found: set[Path] = set()
    for pattern in _XML_GLOBS:
        found.update(directory.glob(pattern))
    return found


def _tail(text: str | bytes | None, limit: int) -> str:
    if text is None:
        return ""
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    return text[-limit:]


def _prepare_page_image(
    source_path: Path,
    page_number: int | None,
    out_dir: Path,
    dpi: float,
) -> Path:
    if source_path.suffix.lower() == ".pdf":
        if page_number is None:
            raise ValueError(f"PDF page number is required for {source_path}")
        return render_pdf_page(
            source_path,
            page_number,
            out_dir / "image.png",
            dpi=dpi,
        )
    suffix = source_path.suffix.lower() or ".png"
    destination = out_dir / f"image{suffix}"
    shutil.copy2(source_path, destination)
    return destination


def recognize_page(
    source_path: Path,
    out_musicxml: Path,
    *,
    page_number: int | None = None,
    page_label: str = "1",
    dpi: float = 300.0,
    timeout: float = 1800.0,
    prepared_image: Path | None = None,
) -> PageRunResult:
    """Run homr on one page image and write its MusicXML to ``out_musicxml``.

    The source image is copied/rendered into a temporary directory under an
    ASCII filename (Windows OpenCV limitation), homr runs with cwd there, and
    the newly produced MusicXML is moved to ``out_musicxml``.
    """
    source_path = Path(source_path).resolve()
    out_musicxml = Path(out_musicxml).resolve()
    if not source_path.exists():
        raise FileNotFoundError(f"Sheet input not found: {source_path}")

    out_musicxml.parent.mkdir(parents=True, exist_ok=True)
    base_command = resolve_homr_command()
    started = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="sheet2xml-") as temp_dir_str:
        temp_dir = Path(temp_dir_str)
        if prepared_image is not None:
            prepared = Path(prepared_image).resolve()
            if not prepared.exists():
                raise FileNotFoundError(f"Prepared page image not found: {prepared}")
            page_image = temp_dir / "image.png"
            shutil.copy2(prepared, page_image)
        else:
            page_image = _prepare_page_image(source_path, page_number, temp_dir, dpi)
        image_sha256 = sha256_file(page_image)
        before = _existing_xml(temp_dir)
        argv = [*base_command, page_image.name]

        try:
            proc = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                cwd=str(temp_dir),
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired as exc:
            raise OMRError(
                f"homr timed out after {timeout:.0f}s on page {page_label} "
                f"({source_path.name}).\n"
                f"Command: {format_command(argv)}\n"
                f"stderr:\n{_tail(exc.stderr, 2000)}"
            ) from exc
        except OSError as exc:
            raise OMRError(
                f"Could not run homr for page {page_label}: {exc}"
            ) from exc

        if proc.returncode != 0:
            raise OMRError(
                f"homr failed on page {page_label} (exit {proc.returncode}).\n"
                f"Command: {format_command(argv)}\n"
                f"stderr:\n{_tail(proc.stderr, 2000)}"
            )

        produced = sorted(
            _existing_xml(temp_dir) - before,
            key=lambda path: path.stat().st_mtime,
        )
        if not produced:
            raise OMRError(
                f"homr produced no MusicXML on page {page_label}.\n"
                f"Command: {format_command(argv)}\n"
                f"stdout tail:\n{_tail(proc.stdout, 1000)}\n"
                f"stderr:\n{_tail(proc.stderr, 2000)}"
            )

        result = produced[-1]
        shutil.move(str(result), str(out_musicxml))

    return PageRunResult(
        output_path=out_musicxml,
        argv=argv,
        cwd=temp_dir_str,
        image_name=page_image.name,
        image_sha256=image_sha256,
        elapsed_seconds=time.perf_counter() - started,
    )

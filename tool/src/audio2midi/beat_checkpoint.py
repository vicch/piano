"""Fetch the beat_this checkpoint MuScriptor's tempo detection needs.

MuScriptor's tempo/meter detection uses beat_this, whose ``final0`` checkpoint
is downloaded on first use via torch.hub (urllib) from cloud.cp.jku.at into
``<torch home>/hub/checkpoints/beat_this-final0.ckpt``. When that host serves
an expired TLS certificate, the download aborts with
``CERTIFICATE_VERIFY_FAILED`` inside ``Audio2Beats(...)`` and MuScriptor crashes
before transcribing (its best-effort mode only catches BeatDetectionError, not
ValueError/SSL errors).

To keep tempo detection working, audio2midi fetches the same official file into
the same torch.hub cache path, verifies its known size and SHA-256, and only
retries without certificate verification when verification fails due to the
host's certificate (retrying is safe against accidental corruption because the
hash is checked before the file is used; the hash pins the expected bytes).

Verified against MuScriptor 0.4.0 (2026-12). Remove this workaround once the
checkpoint host's TLS certificate has been renewed and torch.hub can download
beat_this-final0.ckpt itself again. Set ``MUSCRIPTOR_SKIP_BEAT_CHECKPOINT=1``
to opt out of the prefetch.
"""

from __future__ import annotations

import hashlib
import os
import ssl
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from pianocore.console import log

MUSCRIPTOR_VERSION_VERIFIED = "0.4.0"

BEAT_THIS_CHECKPOINT_URL = (
    "https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt"
)
BEAT_THIS_CHECKPOINT_FILENAME = "beat_this-final0.ckpt"
BEAT_THIS_CHECKPOINT_SIZE = 81_058_141
BEAT_THIS_CHECKPOINT_SHA256 = (
    "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331"
)
DEFAULT_TIMEOUT_SECONDS = 300.0


class BeatCheckpointError(RuntimeError):
    pass


def skip_requested() -> bool:
    return os.environ.get("MUSCRIPTOR_SKIP_BEAT_CHECKPOINT", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def torch_hub_checkpoints_dir() -> Path:
    """Mirror torch.hub.get_dir()/checkpoints without importing torch."""
    torch_home = os.environ.get("TORCH_HOME", "").strip()
    if torch_home:
        root = Path(torch_home).expanduser()
    else:
        xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
        if xdg_cache:
            root = Path(xdg_cache).expanduser() / "torch"
        else:
            root = Path.home() / ".cache" / "torch"
    return root / "hub" / "checkpoints"


def beat_this_checkpoint_path() -> Path:
    return torch_hub_checkpoints_dir() / BEAT_THIS_CHECKPOINT_FILENAME


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_valid_checkpoint(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size != BEAT_THIS_CHECKPOINT_SIZE:
            return False
        return _sha256_file(path) == BEAT_THIS_CHECKPOINT_SHA256
    except OSError:
        return False


def _is_certificate_error(exc: BaseException) -> bool:
    if isinstance(exc, ssl.SSLCertVerificationError):
        return True
    reason = getattr(exc, "reason", None)
    if reason is not None and reason is not exc:
        return _is_certificate_error(reason)
    return False


def _open_url(url: str, timeout: float):
    try:
        return urllib.request.urlopen(url, timeout=timeout)
    except urllib.error.URLError as exc:
        if not _is_certificate_error(exc):
            raise
        log(
            "Warning: beat_this checkpoint host TLS certificate could not be "
            "verified (expired certificate). Retrying the download without "
            "certificate verification and checking SHA-256 instead."
        )
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return urllib.request.urlopen(url, context=context, timeout=timeout)


def _download_checkpoint(url: str, dest: Path, *, timeout: float) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        response = _open_url(url, timeout)
        with response:
            with tempfile.NamedTemporaryFile(
                dir=dest.parent,
                prefix=f"{dest.name}.",
                suffix=".part",
                delete=False,
            ) as tmp:
                tmp_path = Path(tmp.name)
                digest = hashlib.sha256()
                size = 0
                next_report = 10 * 1024 * 1024
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    tmp.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                    if size >= next_report:
                        log(f"  ... {size / 1_000_000:.0f} MB")
                        next_report += 10 * 1024 * 1024
        if size != BEAT_THIS_CHECKPOINT_SIZE or digest.hexdigest() != BEAT_THIS_CHECKPOINT_SHA256:
            raise BeatCheckpointError(
                "Downloaded beat_this checkpoint failed verification "
                f"(size {size}, expected {BEAT_THIS_CHECKPOINT_SIZE}; "
                f"sha256 {digest.hexdigest()}).\nURL: {url}"
            )
        os.replace(tmp_path, dest)
        tmp_path = None
    except BeatCheckpointError:
        raise
    except Exception as exc:
        raise BeatCheckpointError(
            "Could not download the beat_this checkpoint needed for MuScriptor "
            f"tempo detection: {exc}\nURL: {url}\nCache path: {dest}"
        ) from exc
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def ensure_beat_this_checkpoint(
    *, timeout: float = DEFAULT_TIMEOUT_SECONDS
) -> Path | None:
    """Ensure the beat_this ``final0`` checkpoint is cached for torch.hub.

    Returns ``None`` when ``MUSCRIPTOR_SKIP_BEAT_CHECKPOINT`` opts out.
    """
    if skip_requested():
        log(
            "Skipping beat_this checkpoint prefetch "
            "(MUSCRIPTOR_SKIP_BEAT_CHECKPOINT is set)."
        )
        return None
    destination = beat_this_checkpoint_path()
    if _is_valid_checkpoint(destination):
        return destination
    log(f"Preparing beat_this beat-tracker checkpoint -> {destination}")
    _download_checkpoint(BEAT_THIS_CHECKPOINT_URL, destination, timeout=timeout)
    log(f"  -> {destination}")
    return destination

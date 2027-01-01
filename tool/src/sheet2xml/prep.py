"""Light adaptive scan prep for sheet2xml (--prep).

Only three measured passes, revived from the old scanprep subset:
deskew (Hough long-line estimate, capped by --max-skew), illumination
flattening (morphological background estimate, skipped when flat), and
isolated-noise removal (only lone dark pixels with no dark 3x3 neighbor,
so 1px staff lines and dots survive). Kernel sizes derive from measured
staff-line spacing. OpenCV/NumPy/Pillow are imported lazily so sheet2xml
without --prep never imports cv2.
"""

from __future__ import annotations

from pathlib import Path

DEFAULT_STAFF_SPACE = 10
MIN_STAFF_SPACE = 6
MIN_DESKEW_ANGLE = 0.05
SKEW_MIN_LINES = 3
FLAT_BG_RANGE = 12.0
DENOISE_NOISE_THRESHOLD = 0.05
BACKGROUND_SCALE = 4.0
BG_FLOOR_RATIO = 0.45
PAPER_TARGET = 245


def _prep_stack():
    try:
        import cv2
        import numpy as np
        from PIL import Image, ImageOps
    except ImportError as exc:  # pragma: no cover - exercised only without extra
        raise RuntimeError(
            "sheet2xml --prep requires OpenCV, Pillow and NumPy. Install with: "
            "uv sync --extra sheet"
        ) from exc
    return cv2, np, Image, ImageOps


def load_grayscale(path: Path):
    _, np, Image, ImageOps = _prep_stack()
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image)
        return np.array(image.convert("L"))


def save_image(array, path: Path) -> None:
    _, _, Image, _ = _prep_stack()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(array).save(path, format="PNG")


def otsu_ink(gray):
    cv2, _, _, _ = _prep_stack()
    _, ink = cv2.threshold(
        gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
    )
    return ink


def estimate_skew(gray, max_angle: float = 3.0, min_lines: int = SKEW_MIN_LINES):
    """Length-weighted median-ish skew from long near-horizontal Hough lines."""
    cv2, np, _, _ = _prep_stack()
    _, width = gray.shape
    ink = otsu_ink(gray)
    lines = cv2.HoughLinesP(
        ink,
        1,
        np.pi / 720,
        threshold=100,
        minLineLength=max(width // 4, 50),
        maxLineGap=20,
    )
    if lines is None:
        return 0.0, 0
    angles: list[float] = []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        angle = float(
            np.degrees(np.arctan2(float(y2) - float(y1), float(x2) - float(x1)))
        )
        if abs(angle) <= max_angle:
            angles.append(angle)
    if len(angles) < min_lines:
        return 0.0, len(angles)
    return float(np.median(angles)), len(angles)


def estimate_staff_space(gray):
    """Estimate vertical staff-line spacing from row-projection autocorrelation."""
    _, np, _, _ = _prep_stack()
    height = gray.shape[0]
    profile = otsu_ink(gray).astype(np.float32).sum(axis=1)
    profile -= profile.mean()
    variance = float((profile * profile).sum())
    if variance <= 0:
        return DEFAULT_STAFF_SPACE, []
    acf = np.correlate(profile, profile, mode="full")[len(profile) - 1:] / variance
    peaks = [
        lag
        for lag in range(6, min(height // 3, 400))
        if acf[lag] > acf[lag - 1]
        and acf[lag] >= acf[lag + 1]
        and acf[lag] > 0.2
    ]
    if not peaks:
        return DEFAULT_STAFF_SPACE, []
    return int(peaks[0]), peaks[:6]


def deskew(gray, angle_deg: float):
    cv2, np, _, _ = _prep_stack()
    height, width = gray.shape
    border = float(np.percentile(gray, 75))
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle_deg, 1.0)
    return cv2.warpAffine(
        gray,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border,
    )


def estimate_background(gray, staff_space: int):
    cv2, _, _, _ = _prep_stack()
    kernel_size = max(int(2 * BACKGROUND_SCALE * staff_space) | 1, 9)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    dilated = cv2.dilate(gray, kernel)
    sigma = max(BACKGROUND_SCALE * float(staff_space), 3.0)
    return cv2.GaussianBlur(dilated, (0, 0), sigma)


def background_range(background) -> float:
    _, np, _, _ = _prep_stack()
    return float(np.percentile(background, 95) - np.percentile(background, 5))


def needs_illumination(background, flat_range: float = FLAT_BG_RANGE) -> bool:
    return background_range(background) >= flat_range


def correct_illumination(
    gray,
    background,
    paper_target: int = PAPER_TARGET,
    floor_ratio: float = BG_FLOOR_RATIO,
):
    _, np, _, _ = _prep_stack()
    background_ref = float(np.percentile(background, 90))
    floor = max(floor_ratio * background_ref, 1.0)
    bg = np.maximum(background.astype(np.float32), floor)
    corrected = gray.astype(np.float32) / bg * float(paper_target)
    return np.clip(corrected, 0, 255).astype(np.uint8)


def isolated_speck_mask(gray):
    cv2, np, _, _ = _prep_stack()
    ink = otsu_ink(gray) > 0
    if ink.mean() > 0.5:
        return np.zeros_like(ink)
    neighbor_count = cv2.boxFilter(
        ink.astype(np.float32), -1, (3, 3), normalize=False
    )
    return ink & (neighbor_count <= 1.0)


def measure_noise(gray) -> float:
    return float(100.0 * isolated_speck_mask(gray).mean())


def denoise(gray):
    """Remove lone dark pixels while preserving every connected 1px structure."""
    cv2, np, _, _ = _prep_stack()
    isolated = isolated_speck_mask(gray)
    removed = int(isolated.sum())
    if not removed:
        return gray, 0
    fill = cv2.dilate(gray, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    out = gray.copy()
    out[isolated] = fill[isolated]
    return out, removed


def preprocess_page(
    source_path: Path,
    destination_path: Path,
    *,
    max_skew: float = 3.0,
) -> dict:
    """Run the adaptive prep passes on one page and save it as PNG."""
    if max_skew <= 0:
        raise ValueError("--max-skew must be positive")
    _, np, _, _ = _prep_stack()
    original = load_grayscale(source_path)
    gray = original
    measurements: dict = {
        "width": int(gray.shape[1]),
        "height": int(gray.shape[0]),
        "steps_applied": [],
        "steps_skipped": [],
        "deskewed": False,
        "illumination_corrected": False,
        "denoised": False,
        "specks_removed": 0,
        "warnings": [],
    }

    angle, lines = estimate_skew(gray, max_angle=max_skew)
    measurements["skew_angle_deg"] = round(angle, 3)
    measurements["skew_lines"] = int(lines)
    if lines < SKEW_MIN_LINES:
        measurements["steps_skipped"].append(
            f"deskew: fewer than {SKEW_MIN_LINES} long horizontal lines "
            f"(found {lines})"
        )
    elif abs(angle) < MIN_DESKEW_ANGLE:
        measurements["steps_skipped"].append(
            f"deskew: no skew (|angle|={abs(angle):.3f} deg < "
            f"{MIN_DESKEW_ANGLE} deg)"
        )
    else:
        gray = deskew(gray, angle)
        measurements["deskewed"] = True
        measurements["steps_applied"].append(
            f"deskew: rotated {angle:+.3f} deg (lines={lines})"
        )

    staff_space, peaks = estimate_staff_space(gray)
    measurements["staff_space_px"] = int(staff_space)
    measurements["staff_space_peaks"] = [int(p) for p in peaks]
    if staff_space < MIN_STAFF_SPACE:
        measurements["warnings"].append(
            f"staff spacing ~{staff_space}px is very small; "
            "low-resolution scan, consider rescanning at higher DPI"
        )

    background = estimate_background(gray, staff_space)
    bg_range = background_range(background)
    measurements["background_range"] = round(bg_range, 1)
    measurements["background_kernel_px"] = float(
        max(int(2 * BACKGROUND_SCALE * staff_space) | 1, 9)
    )
    if needs_illumination(background):
        gray = correct_illumination(gray, background)
        measurements["illumination_corrected"] = True
        measurements["steps_applied"].append(
            f"illumination: corrected (background range {bg_range:.1f} >= "
            f"{FLAT_BG_RANGE})"
        )
    else:
        measurements["steps_skipped"].append(
            f"illumination: flat background (range {bg_range:.1f} < "
            f"{FLAT_BG_RANGE})"
        )

    noise_pct = measure_noise(gray)
    measurements["noise_pct"] = round(noise_pct, 3)
    if noise_pct >= DENOISE_NOISE_THRESHOLD:
        gray, removed = denoise(gray)
        measurements["denoised"] = True
        measurements["specks_removed"] = int(removed)
        measurements["steps_applied"].append(
            f"denoise: removed {removed} isolated speck pixel(s) "
            f"(noise {noise_pct:.3f}% >= {DENOISE_NOISE_THRESHOLD}%)"
        )
    else:
        measurements["steps_skipped"].append(
            f"denoise: low noise (noise {noise_pct:.3f}% < "
            f"{DENOISE_NOISE_THRESHOLD}%)"
        )

    measurements["changed_pixels"] = int(np.count_nonzero(gray != original))
    save_image(gray, destination_path)
    return measurements

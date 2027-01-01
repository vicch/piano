from __future__ import annotations

from pathlib import Path


def _load_pdf_stack():
    """Lazily import the sheet extra's PDF rasterization stack."""
    try:
        import pypdfium2 as pdfium
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - exercised only without extra
        raise RuntimeError(
            "PDF input requires pypdfium2 and Pillow. Install with: "
            "uv sync --extra sheet"
        ) from exc
    return pdfium, Image


def pdf_page_count(pdf_path: Path) -> int:
    pdfium, _ = _load_pdf_stack()
    document = pdfium.PdfDocument(str(pdf_path))
    try:
        return len(document)
    finally:
        document.close()


def render_pdf_page(
    pdf_path: Path,
    page_number: int,
    out_png: Path,
    *,
    dpi: float = 300.0,
) -> Path:
    """Render one 1-based PDF page to a PNG at the requested DPI."""
    pdfium, _ = _load_pdf_stack()
    document = pdfium.PdfDocument(str(pdf_path))
    try:
        count = len(document)
        if page_number < 1 or page_number > count:
            raise ValueError(
                f"PDF page {page_number} is out of range for {pdf_path} "
                f"({count} page(s))"
            )
        page = document[page_number - 1]
        try:
            bitmap = page.render(scale=float(dpi) / 72.0)
            try:
                image = bitmap.to_pil()
                out_png.parent.mkdir(parents=True, exist_ok=True)
                image.save(out_png, format="PNG")
            finally:
                close_bitmap = getattr(bitmap, "close", None)
                if callable(close_bitmap):
                    close_bitmap()
        finally:
            close_page = getattr(page, "close", None)
            if callable(close_page):
                close_page()
    finally:
        document.close()
    return out_png

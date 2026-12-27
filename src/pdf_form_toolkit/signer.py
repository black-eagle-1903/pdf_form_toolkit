"""Utilities to make signature backgrounds transparent and embed them into PDF boxes."""

from __future__ import annotations

from pathlib import Path
import tempfile

from PIL import Image
import pymupdf


def _ensure_distinct_paths(src_pdf: Path, dst_pdf: Path) -> None:
    if src_pdf.resolve() == dst_pdf.resolve():
        raise ValueError("Output PDF path must be different from the source PDF path to avoid overwriting the original.")


def prepare_transparent_signature(image_path: Path, threshold: int = 235) -> Path:
    """Convert light/white background pixels of a signature image to transparent PNG."""
    img = Image.open(image_path).convert("RGBA")
    pixels = img.get_flattened_data() if hasattr(img, "get_flattened_data") else img.getdata()
    cleaned = [
        (r, g, b, 0) if (r >= threshold and g >= threshold and b >= threshold) else (r, g, b, a)
        for r, g, b, a in pixels
    ]
    out = Image.new("RGBA", img.size)
    out.putdata(cleaned)

    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()
    out.save(tmp_path, "PNG")
    return tmp_path


def find_signature_box(page: pymupdf.Page, label_text: str = "İMZA") -> pymupdf.Rect:
    """Locate the enclosing signature box beneath/around a label on the page."""
    hits = page.search_for(label_text)
    if not hits and label_text.upper() == "İMZA":
        hits = page.search_for("IMZA")

    if not hits:
        r = page.rect
        return pymupdf.Rect(r.width * 0.55, r.height * 0.72, r.width * 0.88, r.height * 0.86)

    label = hits[0]
    search_area = pymupdf.Rect(label.x0 - 180, label.y0 - 20, label.x1 + 180, label.y1 + 220)
    candidate_rects: list[pymupdf.Rect] = []

    for drawing in page.get_drawings():
        rect = drawing.get("rect")
        if rect is None or rect.is_empty:
            continue
        if rect.width >= 60 and rect.height >= 40 and search_area.intersects(rect):
            if rect.x0 <= label.x0 + 10 and rect.x1 >= label.x1 - 10 and rect.y0 <= label.y1 + 5:
                candidate_rects.append(rect)

    if candidate_rects:
        box = min(candidate_rects, key=lambda r: r.width * r.height)
        pad_x = min(10.0, box.width * 0.08)
        pad_bottom = min(10.0, box.height * 0.08)
        top_y = max(box.y0 + 14.0, label.y1 + 4.0)
        bottom_y = box.y1 - pad_bottom
        if bottom_y > top_y + 12:
            return pymupdf.Rect(box.x0 + pad_x, top_y, box.x1 - pad_x, bottom_y)

    return pymupdf.Rect(label.x0 - 95.0, label.y1 + 6.0, label.x1 + 95.0, label.y1 + 96.0)


def render_signature_preview_png(
    src_pdf: Path,
    sig_image: Path,
    label_text: str = "İMZA",
    threshold: int = 235,
    page_index: int = -1,
    dpi: int = 120,
) -> tuple[bytes, pymupdf.Rect]:
    """Render a cropped PNG preview showing the detected signature box and placed signature."""
    temp_png = prepare_transparent_signature(sig_image, threshold=threshold)
    doc = pymupdf.open(src_pdf)
    try:
        page = doc[page_index]
        target_rect = find_signature_box(page, label_text=label_text)
        page.insert_image(target_rect, filename=str(temp_png), keep_proportion=True, overlay=True)
        # Draw a subtle red dashed highlight around the detected box for preview only.
        shape = page.new_shape()
        shape.draw_rect(target_rect)
        shape.finish(color=(0.85, 0.15, 0.15), width=1.2, dashes="[4 2]")
        shape.commit()

        clip = pymupdf.Rect(
            max(0.0, target_rect.x0 - 60.0),
            max(0.0, target_rect.y0 - 45.0),
            min(page.rect.x1, target_rect.x1 + 60.0),
            min(page.rect.y1, target_rect.y1 + 45.0),
        )
        pix = page.get_pixmap(dpi=dpi, clip=clip)
        return pix.tobytes("png"), target_rect
    finally:
        doc.close()
        if temp_png.exists():
            temp_png.unlink()


def sign_pdf(
    src_pdf: Path,
    sig_image: Path,
    dst_pdf: Path,
    label_text: str = "İMZA",
    threshold: int = 235,
    flatten: bool = False,
    page_index: int = -1,
) -> pymupdf.Rect:
    """Embed a signature image into the detected box without overwriting form widget values."""
    _ensure_distinct_paths(src_pdf, dst_pdf)

    temp_png = prepare_transparent_signature(sig_image, threshold=threshold)
    doc = pymupdf.open(src_pdf)
    try:
        page = doc[page_index]
        target_rect = find_signature_box(page, label_text=label_text)
        page.insert_image(target_rect, filename=str(temp_png), keep_proportion=True, overlay=True)

        if flatten:
            doc.bake(annots=True, widgets=False)

        doc.save(dst_pdf, garbage=1, deflate=True)
        return target_rect
    finally:
        doc.close()
        if temp_png.exists():
            temp_png.unlink()

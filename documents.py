"""Turn an invoice file into something the model can read: text, or page images for scans."""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass, field
from pathlib import Path

PDF_EXT = {".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
TEXT_EXT = {".txt"}
SUPPORTED = PDF_EXT | IMAGE_EXT | TEXT_EXT

MIN_TEXT_CHARS = 40      # less than this on a PDF means it's a scan with no text layer
MAX_PAGES = 4            # invoices longer than this are unusual; keeps runs fast
MAX_IMAGE_SIDE = 1600    # px; larger images are slower and rarely more accurate


@dataclass
class Document:
    path: Path
    text: str = ""
    images: list[str] = field(default_factory=list)  # base64 PNGs

    @property
    def kind(self) -> str:
        return "image" if self.images else "text"


def _png_b64(img) -> str:
    from PIL import Image

    img = img.convert("RGB")
    if max(img.size) > MAX_IMAGE_SIDE:
        img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def _render_pdf(path: Path) -> list[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        return [_png_b64(pdf[i].render(scale=2).to_pil()) for i in range(min(len(pdf), MAX_PAGES))]
    finally:
        pdf.close()


def load(path: Path) -> Document:
    ext = path.suffix.lower()
    if ext in TEXT_EXT:
        return Document(path, text=path.read_text(encoding="utf-8", errors="replace"))
    if ext in IMAGE_EXT:
        from PIL import Image, ImageOps

        with Image.open(path) as img:
            return Document(path, images=[_png_b64(ImageOps.exif_transpose(img))])
    if ext in PDF_EXT:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages = [(p.extract_text() or "") for p in reader.pages[:MAX_PAGES]]
        text = "\n\n--- page break ---\n\n".join(pages).strip()
        if len(text) >= MIN_TEXT_CHARS:
            return Document(path, text=text)
        return Document(path, images=_render_pdf(path))  # scanned PDF: read it visually
    raise ValueError(f"Unsupported file type: {ext}")

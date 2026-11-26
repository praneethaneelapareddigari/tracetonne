"""Original-document store: keeps uploaded bytes and renders the page an entry was read from.

A document record (dict) can carry:
    "file":       path to the original upload (PDF or image), relative to the project root
    "page_files": {"1": path, "3": path}  pre-rendered page images (used by the demo documents)
    "sha256":     hash of the original bytes, so the evidence can be checked later
Entries can carry meta["bbox"] = [x0, y0, x1, y1] as fractions of the page, to highlight the source line.
"""

from __future__ import annotations

import hashlib
import io
import mimetypes
from pathlib import Path

from PIL import Image, ImageDraw

from .registry import DATA_DIR

PROJECT_ROOT = DATA_DIR.parent
UPLOAD_DIR = DATA_DIR / "uploads"


def save_upload(doc_id: str, data: bytes, filename: str, mime: str | None = None) -> dict:
    """Store the original bytes unchanged and return the fields to merge into the document record."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(filename).suffix.lower() or (mimetypes.guess_extension(mime or "") or ".bin")
    path = UPLOAD_DIR / f"{doc_id}{ext}"
    path.write_bytes(data)
    return {"file": str(path.relative_to(PROJECT_ROOT)), "sha256": hashlib.sha256(data).hexdigest(),
            "original_name": filename, "mime": mime or mimetypes.guess_type(filename)[0] or ""}


def _abs(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else PROJECT_ROOT / path


def has_original(doc: dict | None) -> bool:
    if not doc:
        return False
    return bool(doc.get("page_files")) or (bool(doc.get("file")) and _abs(doc["file"]).exists())


def page_image(doc: dict, page: int | None) -> Image.Image | None:
    page = page or 1
    files = doc.get("page_files") or {}
    if str(page) in files:
        p = _abs(files[str(page)])
        return Image.open(p).convert("RGB") if p.exists() else None
    if not doc.get("file"):
        return None
    path = _abs(doc["file"])
    if not path.exists():
        return None
    if path.suffix.lower() == ".pdf":
        try:
            import pypdfium2 as pdfium
        except ImportError:
            return None
        pdf = pdfium.PdfDocument(str(path))
        try:
            if not 1 <= page <= len(pdf):
                return None
            return pdf[page - 1].render(scale=1.5).to_pil().convert("RGB")
        finally:
            pdf.close()
    if page != 1:
        return None
    return Image.open(path).convert("RGB")


def highlight(img: Image.Image, bbox: list[float] | None) -> Image.Image:
    """Return a copy with the source region outlined. bbox is fractions of width and height."""
    if not bbox:
        return img
    out = img.copy()
    overlay = Image.new("RGBA", out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    w, h = out.size
    x0, y0, x1, y1 = bbox
    box = [x0 * w - 8, y0 * h - 6, x1 * w + 8, y1 * h + 6]
    d.rectangle(box, fill=(255, 214, 0, 70), outline=(214, 120, 0, 255), width=4)
    return Image.alpha_composite(out.convert("RGBA"), overlay).convert("RGB")


def crop_around(img: Image.Image, bbox: list[float] | None, context: float = 0.12) -> Image.Image:
    """Crop to the highlighted region plus surrounding context, wherever it sits on the page.
    Without a bbox (page-level evidence) the whole page is returned."""
    if not bbox:
        return img
    w, h = img.size
    x0, y0, x1, y1 = bbox
    top, bottom = int((y0 - context) * h), int((y1 + context) * h)
    min_height = int(0.25 * h)  # keep enough of the page to recognise it
    if bottom - top < min_height:
        pad = (min_height - (bottom - top)) // 2
        top, bottom = top - pad, bottom + pad
    # slide the window back inside the page instead of shrinking it at an edge
    if top < 0:
        bottom, top = bottom - top, 0
    if bottom > h:
        top, bottom = max(0, top - (bottom - h)), h
    return img.crop((0, top, w, bottom))


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def integrity(doc: dict | None) -> tuple[str, str]:
    """('ok' | 'no_original' | 'missing' | 'modified', explanation).

    'missing' and 'modified' make the evidence untrustworthy and block the report;
    'no_original' (manual entry without a file) is allowed but reported as page-less evidence."""
    if not doc:
        return "missing", "document record not found"
    files: list[tuple[str, str | None]] = []
    if doc.get("file"):
        files.append((doc["file"], doc.get("sha256")))
    for page, p in (doc.get("page_files") or {}).items():
        files.append((p, (doc.get("page_sha256") or {}).get(page)))
    if not files:
        return "no_original", "no original file stored for this document"
    for rel, expected in files:
        path = _abs(rel)
        if not path.exists():
            return "missing", f"original file {rel} is missing"
        if not expected:
            return "modified", f"no hash recorded for {rel}, so it cannot be checked"
        if file_hash(path) != expected:
            return "modified", f"{rel} no longer matches the hash recorded when it was stored"
    return "ok", "original file present and unchanged"


def verify_hash(doc: dict) -> bool | None:
    """True if the stored original still matches its recorded hash; None if there is nothing to check."""
    if not doc.get("file") or not doc.get("sha256"):
        return None
    path = _abs(doc["file"])
    return path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == doc["sha256"]


def to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

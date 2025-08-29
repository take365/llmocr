import io
import math
from typing import List, Sequence

from fastapi import HTTPException, UploadFile


ALLOWED_MIME_DEFAULT: Sequence[str] = (
    "image/jpeg",
    "image/png",
    "application/pdf",
)
MAX_UPLOAD_MB_DEFAULT = 10


async def _read_limited(upload: UploadFile, max_mb: int) -> bytes:
    max_bytes = max_mb * 1024 * 1024
    buf = await upload.read()
    if len(buf) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {max_mb}MB")
    return buf


def _ensure_allowed_mime(upload: UploadFile, allowed_mime: Sequence[str]):
    content_type = (upload.content_type or "").lower()
    if content_type not in allowed_mime:
        raise HTTPException(status_code=415, detail=f"MIME not allowed: {content_type}")


def _pil_process_image(image_bytes: bytes, longest: int = 1600, quality: int = 90) -> bytes:
    from PIL import Image

    im = Image.open(io.BytesIO(image_bytes))
    im = im.convert("RGB")
    w, h = im.size
    scale = min(1.0, float(longest) / float(max(w, h)))
    if scale < 1.0:
        new_w = int(math.floor(w * scale))
        new_h = int(math.floor(h * scale))
        im = im.resize((new_w, new_h), Image.LANCZOS)
    out = io.BytesIO()
    # Re-encode to JPEG to strip EXIF and reduce size
    im.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def _pdf_to_images(pdf_bytes: bytes, max_pages: int = 10, longest: int = 1600, quality: int = 90) -> List[bytes]:
    # Using PyMuPDF to render pages to images, then re-encode via PIL
    import fitz  # PyMuPDF
    from PIL import Image

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images: List[bytes] = []
    pages = min(max_pages, doc.page_count)
    for i in range(pages):
        page = doc.load_page(i)
        # Render at scale to have enough pixels; we will still resize to longest
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        raw = io.BytesIO()
        pil_img.save(raw, format="PNG")  # intermediate lossless buffer
        processed = _pil_process_image(raw.getvalue(), longest=longest, quality=quality)
        images.append(processed)
    return images


async def process_upload_to_images(
    upload: UploadFile,
    max_mb: int = MAX_UPLOAD_MB_DEFAULT,
    allowed_mime: Sequence[str] = ALLOWED_MIME_DEFAULT,
    pdf_max_pages: int = 10,
) -> List[bytes]:
    """
    Read an uploaded file, validate, and convert to a list of JPEG bytes.
    - JPEG/PNG -> single processed JPEG
    - PDF -> multiple processed JPEGs (up to pdf_max_pages)
    """
    _ensure_allowed_mime(upload, allowed_mime)
    buf = await _read_limited(upload, max_mb)
    ctype = (upload.content_type or "").lower()

    if ctype in ("image/jpeg", "image/png"):
        return [_pil_process_image(buf, longest=1600, quality=90)]
    elif ctype == "application/pdf":
        images = _pdf_to_images(buf, max_pages=pdf_max_pages, longest=1600, quality=90)
        if not images:
            raise HTTPException(status_code=400, detail="PDF has no renderable pages")
        return images
    else:
        raise HTTPException(status_code=415, detail="Unsupported media type")


import os
import sys
import json
import shutil
import asyncio
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv

# Ensure project root is on sys.path so we can import backend.* when executed as a script
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Reuse service from backend
from backend.services.openai_service import run_vision_ocr

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".pdf"}


def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}")


def ensure_dirs(*paths: Path):
    for p in paths:
        p.mkdir(parents=True, exist_ok=True)


def pil_process_image(image_bytes: bytes, longest: int = 1600, quality: int = 90) -> bytes:
    from PIL import Image
    import io
    import math

    im = Image.open(io.BytesIO(image_bytes))
    im = im.convert("RGB")
    w, h = im.size
    scale = min(1.0, float(longest) / float(max(w, h)))
    if scale < 1.0:
        im = im.resize((int(math.floor(w * scale)), int(math.floor(h * scale))), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def pdf_to_images(pdf_bytes: bytes, max_pages: int = 10, longest: int = 1600, quality: int = 90):
    import fitz  # PyMuPDF
    from PIL import Image
    import io

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images = []
    pages = min(max_pages, doc.page_count)
    for i in range(pages):
        page = doc.load_page(i)
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        raw = io.BytesIO()
        pil_img.save(raw, format="PNG")
        images.append(pil_process_image(raw.getvalue(), longest=longest, quality=quality))
    return images


def file_to_images(path: Path, pdf_max_pages: int) -> list[bytes]:
    ext = path.suffix.lower()
    data = path.read_bytes()
    if ext in {".jpg", ".jpeg", ".png"}:
        return [pil_process_image(data)]
    if ext == ".pdf":
        imgs = pdf_to_images(data, max_pages=pdf_max_pages)
        if not imgs:
            raise RuntimeError("PDF has no renderable pages")
        return imgs
    raise RuntimeError(f"Unsupported extension: {ext}")


def _strip_code_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        # remove starting fence with optional lang
        first_nl = t.find("\n")
        if first_nl != -1:
            t = t[first_nl + 1 :]
        t = t.rstrip("`\n ")
    return t.strip()


def _parse_possible_json_from_result(result: dict) -> object:
    """Try to parse JSON from result dict which may contain a raw string with code fences."""
    if isinstance(result, dict) and isinstance(result.get("raw"), str):
        s = _strip_code_fence(result["raw"])  # remove ```json ... ``` if present
        # Try whole string
        try:
            return json.loads(s)
        except Exception:
            # Try between first '{' and last '}'
            start = s.find("{")
            end = s.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    return json.loads(s[start : end + 1])
                except Exception:
                    pass
        # Fallback to returning the original structure
        return result
    # already structured
    return result


async def process_file(path: Path, out_dir: Path, archive_dir: Path, *, api_key: str, model: str, prompt: str | None, timeout: float, pdf_max_pages: int, out_mode: str):
    log(f"Processing: {path.name} (model={model}, timeout={timeout}s)")
    try:
        images = file_to_images(path, pdf_max_pages)
        result, usage = await run_vision_ocr(api_key=api_key, model=model, prompt=prompt, images=images, timeout=timeout)
        # Write pretty JSON (two modes: data | result)
        out_path = out_dir / (path.stem + ".json")
        if out_mode == "result":
            only = _parse_possible_json_from_result(result)
            out_path.write_text(json.dumps(only, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            out_obj = {"model": model, "result": result, "usage": usage}
            out_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        # Move original into archive
        dest = archive_dir / path.name
        if dest.exists():
            dest = archive_dir / f"{path.stem}-{datetime.now().strftime('%Y%m%d-%H%M%S')}{path.suffix}"
        shutil.move(str(path), str(dest))
        log(f"Done: {path.name} -> {out_path.name}; archived to {dest.name}")
    except Exception as e:
        log(f"ERROR on {path.name}: {e}")


async def main():
    load_dotenv()
    root = Path(__file__).resolve().parents[1]
    in_dir = root / "input"
    out_dir = root / "output"
    archive_dir = root / "archive"
    ensure_dirs(in_dir, out_dir, archive_dir)

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        log("OPENAI_API_KEY not set. Set it in .env or environment.")
        sys.exit(1)

    model = os.getenv("BATCH_MODEL", "gpt-4.1-mini")
    prompt_file = os.getenv("BATCH_PROMPT_FILE")
    prompt = None
    if prompt_file:
        p = Path(prompt_file)
        if p.exists():
            prompt = p.read_text(encoding="utf-8")
    if prompt is None:
        # default to backend's prompt
        default_prompt_path = root / "backend" / "data" / "default_prompt.txt"
        if default_prompt_path.exists():
            prompt = default_prompt_path.read_text(encoding="utf-8")

    timeout = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "300"))
    pdf_max_pages = int(os.getenv("PDF_MAX_PAGES", "10"))

    out_mode = (os.getenv("BATCH_OUTPUT_MODE", "data") or "data").strip().lower()
    if out_mode not in ("data", "result"):
        log(f"Unknown BATCH_OUTPUT_MODE={out_mode}, fallback to 'data'")
        out_mode = "data"

    files = [p for p in sorted(in_dir.iterdir()) if p.is_file() and p.suffix.lower() in ALLOWED_EXT]
    if not files:
        log("No input files found.")
        return

    for path in files:
        await process_file(path, out_dir, archive_dir, api_key=api_key, model=model, prompt=prompt, timeout=timeout, pdf_max_pages=pdf_max_pages, out_mode=out_mode)


if __name__ == "__main__":
    asyncio.run(main())

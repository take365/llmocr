import argparse
import asyncio
import csv
import io
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Tuple

import fitz  # PyMuPDF
from PIL import Image
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.openai_service import run_vision_ocr


PROMPT_TEMPLATE = """あなたは日本語OCRの専門家です。与えられた画像は資料PDFの{page_number}ページ目です。画像内のテキストを正確に読み取り、構造を保ったまま箇条書きなどの番号付き要素を抽出してください。\n\n出力フォーマットは必ず以下のJSON一つのみとします。\n{{\n  \"page_number\": \"<原文のページ表記があればそのまま。ない場合は数字で {page_number}>\",\n  \"page_title\": \"<ページの主要タイトル。ない場合は空文字>\",\n  \"rows\": [\n    {{\"number\": \"<箇条書き番号や記号。ない場合は空文字>\", \"content\": \"<対応する本文。段落が複数行なら改行を \\n で保持>\"}}\n  ]\n}}\n\n注意点:\n- contentには原文の日本語をできる限りそのまま記載し、省略や要約をしない。\n- 箇条書き以外の本文も読みやすい単位でrowsに追加し、numberは空文字にする。\n- JSON以外の文字は一切出力しない。"""

MULTI_PROMPT_TEMPLATE = """あなたは日本語OCRの専門家です。以下の{count}枚の画像は資料PDFのページです。\n画像とページ番号の対応:\n{page_map}\n\n各ページについて、構造を保ったまま箇条書きなどの番号付き要素を抽出してください。\n\n出力フォーマットは必ず以下のJSON一つのみとします。\n{{\n  \"pages\": [\n    {{\n      \"page_number\": \"<原文のページ表記があればそのまま。ない場合は数字で対応するページ番号>\",\n      \"page_title\": \"<ページの主要タイトル。ない場合は空文字>\",\n      \"rows\": [\n        {{\"number\": \"<箇条書き番号や記号。ない場合は空文字>\", \"content\": \"<対応する本文。段落が複数行なら改行を \\n で保持>\"}}\n      ]\n    }}\n  ]\n}}\n\n注意点:\n- contentには原文の日本語をできる限りそのまま記載し、省略や要約をしない。\n- 箇条書き以外の本文も読みやすい単位でrowsに追加し、numberは空文字にする。\n- JSON以外の文字は一切出力しない。\n- 出力するpages配列は指示した順番を厳守する。"""


def _strip_code_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        first_nl = t.find("\n")
        if first_nl != -1:
            t = t[first_nl + 1 :]
        t = t.rstrip("`\n ")
    return t.strip()


def _parse_json(text: str) -> Any:
    cleaned = _strip_code_fence(text)
    try:
        return json.loads(cleaned)
    except Exception:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except Exception:
                pass
    return None


def _result_to_dict(result: Dict[str, Any]) -> Dict[str, Any]:
    if isinstance(result, dict):
        if "raw" in result and isinstance(result["raw"], str):
            parsed = _parse_json(result["raw"])
            if isinstance(parsed, dict):
                return parsed
        else:
            return result
    return {}


def _normalise_pages(parsed: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(parsed, dict):
        return []
    pages = parsed.get("pages")
    if isinstance(pages, list):
        return [p for p in pages if isinstance(p, dict)]
    return [parsed]


def _ensure_api_env(base_url: str) -> None:
    os.environ.setdefault("OPENAI_BASE_URL", base_url.rstrip("/"))
    os.environ.setdefault("OPENAI_API_KEY", "dummy-key")


def _resize_to_jpeg(img: Image.Image, longest: int = 1600, quality: int = 90) -> bytes:
    img = img.convert("RGB")
    w, h = img.size
    scale = min(1.0, float(longest) / float(max(w, h)))
    if scale < 1.0:
        img = img.resize((int(math.floor(w * scale)), int(math.floor(h * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def render_pdf_to_images(
    pdf_path: Path,
    *,
    longest: int = 1600,
    start_page: int = 1,
    max_pages: int | None = None,
) -> List[Tuple[int, bytes]]:
    data = pdf_path.read_bytes()
    doc = fitz.open(stream=data, filetype="pdf")
    images: List[Tuple[int, bytes]] = []
    start_idx = max(start_page - 1, 0)
    if max_pages is not None and max_pages > 0:
        end_idx = min(start_idx + max_pages, doc.page_count)
    else:
        end_idx = doc.page_count
    try:
        for page_index in range(start_idx, end_idx):
            page = doc.load_page(page_index)
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            mode = "RGBA" if pix.alpha else "RGB"
            pil_img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
            if mode == "RGBA":
                pil_img = pil_img.convert("RGB")
            images.append((page_index + 1, _resize_to_jpeg(pil_img, longest=longest)))
    finally:
        doc.close()
    return images


def build_prompt(page_numbers: List[int], prompt_override: str | None) -> str:
    context = {
        "page_number": page_numbers[0],
        "page_numbers": ",".join(str(n) for n in page_numbers),
        "count": len(page_numbers),
        "page_map": "\n".join(f"- 画像{i + 1} -> {num}ページ" for i, num in enumerate(page_numbers)),
    }
    if prompt_override:
        return prompt_override.format(**context)
    if len(page_numbers) == 1:
        return PROMPT_TEMPLATE.format(**context)
    return MULTI_PROMPT_TEMPLATE.format(**context)


async def process_pdf(
    input_path: Path,
    output_path: Path,
    *,
    model: str,
    timeout: float,
    base_url: str,
    prompt_override: str | None,
    start_page: int,
    max_pages: int | None,
    batch_size: int,
) -> None:
    load_dotenv()
    _ensure_api_env(base_url)

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be set (dummy value is fine).")

    images = render_pdf_to_images(
        input_path,
        start_page=start_page,
        max_pages=max_pages,
    )
    if not images:
        raise RuntimeError("PDFにページがありません。")

    rows: List[Dict[str, str]] = []
    effective_batch = max(1, batch_size)
    for idx in range(0, len(images), effective_batch):
        batch = images[idx : idx + effective_batch]
        page_numbers = [p for p, _ in batch]
        prompt = build_prompt(page_numbers, prompt_override)
        print(f"[pdf_to_csv] pages {page_numbers} calling model...")
        result_dict, _usage = await run_vision_ocr(
            api_key=api_key,
            model=model,
            prompt=prompt,
            images=[img for _page, img in batch],
            timeout=timeout,
        )
        parsed = _result_to_dict(result_dict)
        page_entries = _normalise_pages(parsed)
        for page_idx, page_entry in enumerate(page_entries):
            fallback_num = str(page_numbers[page_idx]) if page_idx < len(page_numbers) else str(page_numbers[-1])
            page_num = str(page_entry.get("page_number") or fallback_num)
            page_title = str(page_entry.get("page_title") or "")
            page_rows = page_entry.get("rows")
            if not isinstance(page_rows, list):
                raise RuntimeError(f"ページ{fallback_num}の応答をrowsとして解釈できません: {page_entry}")
            for entry in page_rows:
                if not isinstance(entry, dict):
                    continue
                number = str(entry.get("number") or "")
                content = entry.get("content")
                if content is None:
                    continue
                rows.append(
                    {
                        "page_number": page_num,
                        "title": entry.get("title") or page_title,
                        "number": number,
                        "content": str(content),
                    }
                )
            print(f"[pdf_to_csv] page {page_num} done. rows={len(page_rows)}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["page_number", "title", "number", "content"])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert PDF pages to CSV using Gemma OCR")
    parser.add_argument("input", type=Path, help="Input PDF path")
    parser.add_argument("output", type=Path, help="Output CSV path")
    parser.add_argument("--model", default="google/gemma-3-27b", help="Model name")
    parser.add_argument("--timeout", type=float, default=300.0, help="Timeout seconds")
    parser.add_argument(
        "--base-url",
        default="http://172.25.192.1:1234/v1",
        help="OpenAI compatible endpoint base URL",
    )
    parser.add_argument("--prompt", type=Path, help="Optional prompt template file")
    parser.add_argument("--start-page", type=int, default=1, help="1-based start page")
    parser.add_argument("--max-pages", type=int, default=0, help="Number of pages to process (0 for all)")
    parser.add_argument("--batch-size", type=int, default=1, help="Number of pages per API call")

    args = parser.parse_args()

    prompt_override = None
    if args.prompt:
        prompt_override = args.prompt.read_text(encoding="utf-8")

    asyncio.run(
        process_pdf(
            input_path=args.input,
            output_path=args.output,
            model=args.model,
            timeout=args.timeout,
            base_url=args.base_url,
            prompt_override=prompt_override,
            start_page=args.start_page,
            max_pages=args.max_pages if args.max_pages > 0 else None,
            batch_size=args.batch_size,
        )
    )


if __name__ == "__main__":
    main()

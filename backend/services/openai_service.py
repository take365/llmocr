import base64
import json
from typing import List, Optional, Any, Dict, Tuple

from fastapi import HTTPException
import httpx
from openai import OpenAI
from openai import APIConnectionError  # type: ignore
try:
    from openai import APITimeoutError  # type: ignore
except Exception:  # older SDKs
    class APITimeoutError(Exception):
        pass


def _to_data_url_jpeg(img_bytes: bytes) -> str:
    b64 = base64.b64encode(img_bytes).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


async def run_vision_ocr(
    api_key: str,
    model: str,
    prompt: Optional[str],
    images: List[bytes],
    timeout: float = 30.0,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Call OpenAI Vision (gpt-4o / gpt-4o-mini) with multiple images.
    Returns a dict. Attempts to parse JSON from the response; if parsing fails, returns {"raw": text}.
    """
    tmo = httpx.Timeout(timeout=timeout, connect=timeout, read=timeout, write=timeout, pool=timeout)
    client = OpenAI(api_key=api_key, timeout=tmo)

    content = []
    if prompt:
        content.append({"type": "text", "text": prompt})

    # Attach each image as data URL
    for img in images:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": _to_data_url_jpeg(img)},
            }
        )

    print(f"[openai_service] model={model} images={len(images)} prompt_len={len(prompt or '')} timeout={timeout}")
    try:
        kwargs = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
        }
        # Some gpt-5* models error if temperature is provided; omit in that case
        if not str(model).startswith("gpt-5"):
            kwargs["temperature"] = 0
        resp = client.chat.completions.create(**kwargs, timeout=tmo)
        print("[openai_service] openai response received")
    except (httpx.TimeoutException, httpx.ReadTimeout, APITimeoutError) as e:
        print(f"[openai_service] timeout error: {type(e).__name__}: {e}")
        # Surface as TimeoutError for upstream handling (504)
        raise TimeoutError(str(e))
    except APIConnectionError as e:
        # Sometimes connection errors include timeouts; log and rethrow as 502
        print(f"[openai_service] api connection error: {type(e).__name__}: {e}")
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        print(f"[openai_service] generic error: {type(e).__name__}: {e}")
        raise HTTPException(status_code=502, detail=str(e))

    try:
        text = resp.choices[0].message.content or ""
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Invalid response: {e}")

    # Try to parse JSON object from the model output
    text_stripped = text.strip()
    parsed: Any
    try:
        parsed = json.loads(text_stripped)
        if not isinstance(parsed, dict):
            parsed = {"data": parsed}
        usage = getattr(resp, "usage", None)
        usage_dict: Dict[str, Any] = {}
        if usage:
            usage_dict = {
                "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "total_tokens": getattr(usage, "total_tokens", None),
            }
        print("[openai_service] parsed JSON result")
        return parsed, usage_dict
    except Exception:
        # best-effort fallback
        usage = getattr(resp, "usage", None)
        usage_dict: Dict[str, Any] = {}
        if usage:
            usage_dict = {
                "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "total_tokens": getattr(usage, "total_tokens", None),
            }
        print("[openai_service] returned raw text fallback")
        return {"raw": text_stripped}, usage_dict

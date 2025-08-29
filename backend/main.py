import os
import time
from uuid import uuid4
from typing import Optional

from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import JSONResponse
from dotenv import load_dotenv

from .deps.files import (
    ALLOWED_MIME_DEFAULT,
    MAX_UPLOAD_MB_DEFAULT,
    process_upload_to_images,
)
from .services.openai_service import run_vision_ocr

# Load .env before reading environment variables
load_dotenv()


def get_env_list(name: str, default: str = ""):
    value = os.getenv(name, default)
    return [v.strip() for v in value.split(",") if v.strip()] if value else []


ALLOWED_ORIGINS = get_env_list("ALLOWED_ORIGINS", "")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", str(MAX_UPLOAD_MB_DEFAULT)))
ALLOWED_MIME = get_env_list("ALLOWED_MIME", ",".join(ALLOWED_MIME_DEFAULT))
REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30"))
PDF_MAX_PAGES = int(os.getenv("PDF_MAX_PAGES", "10"))


app = FastAPI(title="OCR Demo (Proxy)")

# Same-origin deployment is assumed; CORS list may remain empty.
if ALLOWED_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-OpenAI-Api-Key"],
        allow_credentials=False,
    )


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # Basic security headers (CSP is intentionally minimal for self-hosted static)
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'",
    )
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


# Note: mount static AFTER API routes to avoid shadowing them when mounted at "/".


@app.get("/settings")
async def settings(request: Request):
    # Load notice and default prompt from files
    base_dir = os.path.dirname(__file__)
    data_dir = os.path.join(base_dir, "data")
    with open(os.path.join(data_dir, "notice.txt"), "r", encoding="utf-8") as f:
        notice = f.read().strip()
    with open(os.path.join(data_dir, "default_prompt.txt"), "r", encoding="utf-8") as f:
        default_prompt = f.read().strip()

    origin = request.headers.get("origin") or ""
    model_prices = {
        "gpt-5": {"input": 1.25, "output": 10.00},
        "gpt-5-mini": {"input": 0.25, "output": 2.00},
        "gpt-5-nano": {"input": 0.05, "output": 0.40},
        "gpt-4.1": {"input": 2.00, "output": 8.00},
        "gpt-4.1-mini": {"input": 0.40, "output": 1.60},
        "gpt-4.1-nano": {"input": 0.10, "output": 0.40},
        "gpt-4o": {"input": 2.50, "output": 10.00},
        "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    }
    return {
        "notice": notice,
        "default_prompt": default_prompt,
        "max_upload_mb": MAX_UPLOAD_MB,
        "allowed_mime": ALLOWED_MIME,
        "models": list(model_prices.keys()),
        "model_prices": model_prices,
        "usd_to_jpy": 150,
        "cors_origin": origin if origin else None,
    }


@app.post("/ocr/run")
async def ocr_run(
    request: Request,
    file: UploadFile = File(...),
    model: str = Form(...),
    prompt: Optional[str] = Form(None),
    x_openai_api_key: Optional[str] = Header(default=None, alias="X-OpenAI-Api-Key"),
):
    request_id = str(uuid4())
    t0 = time.perf_counter()

    allowed_models = {
        "gpt-5",
        "gpt-5-mini",
        "gpt-5-nano",
        "gpt-4.1",
        "gpt-4.1-mini",
        "gpt-4.1-nano",
        "gpt-4o",
        "gpt-4o-mini",
    }
    if model not in allowed_models:
        return JSONResponse(
            status_code=400,
            content={
                "requestId": request_id,
                "error": {"code": "INVALID_MODEL", "message": "Unsupported model"},
            },
        )

    api_key = x_openai_api_key or os.getenv("OPENAI_API_KEY")
    if not api_key:
        return JSONResponse(
            status_code=401,
            content={
                "requestId": request_id,
                "error": {"code": "UNAUTHORIZED", "message": "OpenAI API key not provided"},
            },
        )

    print(f"[ocr_run] request_id={request_id} model={model} timeout={REQUEST_TIMEOUT_SECONDS}s content_type={file.content_type}")
    try:
        images_jpeg_bytes = await process_upload_to_images(
            upload=file,
            max_mb=MAX_UPLOAD_MB,
            allowed_mime=ALLOWED_MIME,
            pdf_max_pages=PDF_MAX_PAGES,
        )
    except HTTPException as e:
        return JSONResponse(
            status_code=e.status_code,
            content={
                "requestId": request_id,
                "error": {"code": e.detail if isinstance(e.detail, str) else "ERROR", "message": str(e.detail)},
            },
        )
    except Exception as e:
        return JSONResponse(
            status_code=400,
            content={"requestId": request_id, "error": {"code": "BAD_REQUEST", "message": str(e)}},
        )

    print(f"[ocr_run] images_prepared count={len(images_jpeg_bytes)} total_bytes={sum(len(b) for b in images_jpeg_bytes)}")
    try:
        result_obj, usage = await run_vision_ocr(
            api_key=api_key,
            model=model,
            prompt=prompt,
            images=images_jpeg_bytes,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        print(f"[ocr_run] timeout request_id={request_id}")
        return JSONResponse(
            status_code=504,
            content={
                "requestId": request_id,
                "error": {"code": "GATEWAY_TIMEOUT", "message": "Request timeout"},
            },
        )
    except HTTPException as e:
        print(f"[ocr_run] upstream http error request_id={request_id} status={e.status_code} detail={e.detail}")
        return JSONResponse(
            status_code=e.status_code,
            content={
                "requestId": request_id,
                "error": {"code": "UPSTREAM_ERROR", "message": str(e.detail)},
            },
        )
    except Exception as e:
        print(f"[ocr_run] generic error request_id={request_id} err={type(e).__name__}: {e}")
        return JSONResponse(
            status_code=502,
            content={
                "requestId": request_id,
                "error": {"code": "UPSTREAM_ERROR", "message": str(e)},
            },
        )

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    print(f"[ocr_run] success request_id={request_id} elapsed_ms={elapsed_ms} usage={usage}")
    return {
        "requestId": request_id,
        "model": model,
        "elapsed_ms": elapsed_ms,
        "result": result_obj,
        "usage": usage,
    }

# Serve frontend statically for same-origin (mount last)
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")

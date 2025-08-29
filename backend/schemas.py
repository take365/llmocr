from typing import List, Optional, Any
from pydantic import BaseModel, Field


class SettingsResponse(BaseModel):
    notice: str
    default_prompt: str = Field(alias="default_prompt")
    max_upload_mb: int
    allowed_mime: List[str]
    models: List[str]
    cors_origin: Optional[str]


class ErrorPayload(BaseModel):
    code: str
    message: str


class OCRSuccess(BaseModel):
    requestId: str
    model: str
    elapsed_ms: int
    result: Any


class OCRError(BaseModel):
    requestId: str
    error: ErrorPayload


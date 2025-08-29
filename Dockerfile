# syntax=docker/dockerfile:1
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY backend /app/backend
COPY frontend /app/frontend
COPY .env.example /app/.env.example

RUN pip install --no-cache-dir \
    fastapi \
    uvicorn[standard] \
    python-multipart \
    pydantic \
    openai \
    python-dotenv \
    pillow \
    pymupdf

EXPOSE 8080

ENV WORKERS=2

CMD ["bash", "-lc", "uvicorn backend.main:app --host 0.0.0.0 --port 8080 --workers ${WORKERS}"]

# Multi-stage Dockerfile serving both the FastAPI backend and built React UI

FROM node:22-slim AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.10-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CHROMA_DIR=/app/.chroma \
    CACHE_DIR=/app/.cache/llm \
    REQUEST_TIMEOUT_S=300 \
    WARMUP_ON_STARTUP=true

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libgl1 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY app/ ./app/
COPY schemas/ ./schemas/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

# Pre-bake RapidOCR and Chroma MiniLM ONNX weights so cold container boot stays fast
RUN python -c "from pathlib import Path; import tempfile; from app.kb import SchemaKB; from app.preprocess import warm_up_ocr_models; SchemaKB(chroma_dir=Path(tempfile.mkdtemp())).warm_up(); warm_up_ocr_models()"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=25s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=5)"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-keep-alive 310"]


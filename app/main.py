"""FastAPI application entrypoint, schema KB routes, and POST /extract endpoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import time
from typing import Any, AsyncIterator, Dict, List, Optional
import uuid

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings, setup_logging
from app.ingest import IngestError
from app.kb import get_kb
from app.llm import LLMResponseError, RateLimitQuotaError
from app.models import DocumentSchema, ExtractionResponse, SchemaSummary
from app.pipeline import run_pipeline
from app.preprocess import warm_up_ocr_models
from app.utils import RequestTimeoutError

settings = get_settings()
logger = setup_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize the schema KB and warm OCR/embedding models at server startup."""
    t0 = time.perf_counter()
    kb = get_kb()
    kb.ensure_loaded()
    current = get_settings()
    if current.warmup_on_startup:
        kb.warm_up()
        warm_up_ocr_models()
        logger.info(
            "Startup warm-up (OCR + embedding) completed in %d ms.",
            int(round((time.perf_counter() - t0) * 1000)),
        )
    yield


app = FastAPI(
    title="IntelliDocs — Intelligent Multi-Document Extraction System",
    version="0.1.0",
    description="Extracts structured fields and citations from multi-page business PDFs.",
    lifespan=lifespan,
)

_cors_list = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
if _cors_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )


@app.get("/health")
def health() -> Dict[str, Any]:
    """Return service health and non-secret configuration flags."""
    current = get_settings()
    kb = get_kb()
    kb.ensure_loaded()
    if current.llm_provider == "gemini":
        active_model = current.gemini_model
    elif current.llm_provider == "groq":
        active_model = current.groq_model
    else:
        active_model = current.llm_provider
    logger.debug("Health check requested")
    return {
        "status": "ok",
        "llm_provider": current.llm_provider,
        "model": active_model,
        "mock_llm": current.mock_llm,
        "kb_loaded": kb.is_loaded,
        "kb_doc_types": kb.doc_types,
    }


@app.get("/schemas", response_model=List[SchemaSummary])
def list_schemas() -> List[SchemaSummary]:
    """List all supported document types and their field counts from the KB."""
    return get_kb().list_schemas()


@app.get("/schemas/{doc_type}", response_model=DocumentSchema)
def get_schema(doc_type: str) -> DocumentSchema:
    """Return the full schema definition for the given document type."""
    schema = get_kb().get_schema(doc_type)
    if schema is None:
        raise HTTPException(status_code=404, detail=f"Unknown document type: {doc_type}")
    return schema


@app.post("/kb/reindex")
def reindex_kb() -> Dict[str, Any]:
    """Rebuild ChromaDB collections idempotently from schemas/*.json."""
    counts = get_kb().reindex()
    return {"status": "reindexed", **counts}


@app.post("/extract", response_model=ExtractionResponse)
def extract_pdf(
    file: UploadFile = File(...),
    debug: bool = Query(False, description="Include prompts, retrieved fields, and raw LLM outputs."),
    use_vision_for_text_pages: Optional[bool] = Query(
        None, description="Optional override to also pass rendered page images on digital pages."
    ),
) -> Any:
    """Accept a multi-page PDF upload and return structured extracted JSON with citations."""
    request_id = uuid.uuid4().hex[:12]
    try:
        pdf_bytes = file.file.read()
        return run_pipeline(
            pdf_bytes=pdf_bytes,
            filename=file.filename or "upload.pdf",
            debug=debug,
            use_vision_for_text_pages=use_vision_for_text_pages,
            request_id=request_id,
        )
    except IngestError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"request_id": request_id, "detail": exc.detail},
        )
    except RateLimitQuotaError as exc:
        return JSONResponse(
            status_code=429,
            content={
                "request_id": request_id,
                "detail": f"{exc} Please retry after a brief pause.",
            },
        )
    except RequestTimeoutError as exc:
        logger.warning("request_id=%s timeout stage=%s", request_id, exc.stage)
        return JSONResponse(
            status_code=504,
            content={"request_id": request_id, "detail": str(exc)},
        )
    except LLMResponseError as exc:
        return JSONResponse(
            status_code=502,
            content={"request_id": request_id, "detail": str(exc)},
        )
    except Exception:
        logger.exception("request_id=%s unhandled error during /extract", request_id)
        return JSONResponse(
            status_code=500,
            content={"request_id": request_id, "detail": "Internal extraction error."},
        )


def mount_frontend_ui(fastapi_app: FastAPI, dist_dir: Path = Path("frontend/dist")) -> bool:
    """Serve the built React UI from FastAPI when frontend/dist/ exists."""
    index_html = dist_dir / "index.html"
    if not index_html.is_file():
        return False
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir() and not any(
        getattr(r, "path", None) == "/assets" for r in fastapi_app.routes
    ):
        fastapi_app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    if not any(getattr(r, "path", None) == "/" for r in fastapi_app.routes):
        @fastapi_app.get("/", include_in_schema=False)
        def serve_frontend_index() -> FileResponse:
            return FileResponse(index_html)

    return True


mount_frontend_ui(app)

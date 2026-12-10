"""FastAPI application entrypoint, health, and schema KB endpoints."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, List

from fastapi import FastAPI, HTTPException

from app.config import get_settings, setup_logging
from app.kb import get_kb
from app.models import DocumentSchema, SchemaSummary

settings = get_settings()
logger = setup_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize the schema knowledge base lazily at server startup."""
    kb = get_kb()
    kb.ensure_loaded()
    yield


app = FastAPI(
    title="IntelliDocs — Intelligent Multi-Document Extraction System",
    version="0.1.0",
    description="Extracts structured fields and citations from multi-page business PDFs.",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> Dict[str, Any]:
    """Return service health and non-secret configuration flags."""
    current = get_settings()
    kb = get_kb()
    kb.ensure_loaded()
    active_model = (
        current.gemini_model if current.llm_provider == "gemini" else current.llm_provider
    )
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

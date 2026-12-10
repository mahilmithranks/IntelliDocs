"""FastAPI application entrypoint and health endpoint."""

from typing import Any, Dict

from fastapi import FastAPI

from app.config import get_settings, setup_logging

settings = get_settings()
logger = setup_logging(settings.log_level)

app = FastAPI(
    title="IntelliDocs — Intelligent Multi-Document Extraction System",
    version="0.1.0",
    description="Extracts structured fields and citations from multi-page business PDFs.",
)


@app.get("/health")
def health() -> Dict[str, Any]:
    """Return service health and non-secret configuration flags."""
    current = get_settings()
    active_model = (
        current.gemini_model if current.llm_provider == "gemini" else current.llm_provider
    )
    logger.debug("Health check requested")
    return {
        "status": "ok",
        "llm_provider": current.llm_provider,
        "model": active_model,
        "mock_llm": current.mock_llm,
        "kb_loaded": False,
        "kb_doc_types": [],
    }


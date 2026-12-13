"""Application configuration and logging setup."""

from functools import lru_cache
import logging
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM settings
    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-2.5-flash"
    llm_provider: str = "gemini"
    groq_api_key: Optional[str] = None
    groq_model: str = "qwen/qwen3.8-27b"
    mock_llm: bool = False

    # Caching and storage
    cache_enabled: bool = True
    cache_dir: Path = Path(".cache/llm")
    chroma_dir: Path = Path(".chroma")

    # PDF ingest and rendering
    min_text_chars: int = 50
    use_vision_for_text_pages: bool = False
    column_ordering: bool = True
    max_pages: int = 30
    max_pages_per_llm_call: int = 6
    max_upload_mb: int = 20
    render_dpi: int = 200
    classify_dpi: int = 100

    # Confidence and grounding thresholds
    conf_ok: float = 0.80
    conf_low: float = 0.50
    grounding_min_value_score: float = 0.70

    # Latency and retry safety guards
    request_timeout_s: float = 300.0
    max_retry_backoff_s: float = 60.0
    warmup_on_startup: bool = True

    # Logging & optional split-origin CORS (comma-separated URLs)
    log_level: str = "INFO"
    cors_origins: str = ""


@lru_cache
def get_settings() -> Settings:
    """Return the cached Settings instance."""
    return Settings()


def setup_logging(level: Optional[str] = None) -> logging.Logger:
    """Configure root logging and return the application logger."""
    resolved_level = (level or get_settings().log_level).upper()
    logging.basicConfig(
        level=getattr(logging, resolved_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    return logging.getLogger("intellidocs")


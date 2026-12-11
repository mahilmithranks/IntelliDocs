"""Shared pytest fixtures for test isolation."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pytest


def _clear_chroma_system_cache() -> None:
    """Clear chromadb's in-process client registry so tmp_path dirs stay isolated."""
    try:
        from chromadb.api.client import SharedSystemClient

        SharedSystemClient.clear_system_cache()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def isolate_chroma_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point CHROMA_DIR to a temporary per-test folder so tests never touch .chroma."""
    from app.config import get_settings
    from app.kb import get_kb

    chroma_dir = tmp_path / "chroma"
    monkeypatch.setenv("CHROMA_DIR", str(chroma_dir))
    get_settings.cache_clear()
    get_kb.cache_clear()
    _clear_chroma_system_cache()

    yield chroma_dir

    get_kb.cache_clear()
    get_settings.cache_clear()
    _clear_chroma_system_cache()


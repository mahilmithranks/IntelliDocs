"""Shared pytest fixtures for test isolation and session-scoped Chroma KB reuse."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pytest

from app.kb import SchemaKB


def _clear_chroma_system_cache() -> None:
    """Clear chromadb's in-process client registry cleanly at session boundaries."""
    try:
        from chromadb.api.client import SharedSystemClient

        SharedSystemClient.clear_system_cache()
    except Exception:
        pass


@pytest.fixture(scope="session")
def session_chroma_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create a single temporary ChromaDB directory shared across the test session."""
    return tmp_path_factory.mktemp("session_chroma")


@pytest.fixture(scope="session", autouse=True)
def isolate_chroma_dir(session_chroma_dir: Path) -> Iterator[Path]:
    """Point CHROMA_DIR to the session temp directory so tests never touch .chroma."""
    from app.config import get_settings
    from app.kb import get_kb

    mpatch = pytest.MonkeyPatch()
    mpatch.setenv("CHROMA_DIR", str(session_chroma_dir))
    get_settings.cache_clear()
    get_kb.cache_clear()
    _clear_chroma_system_cache()

    yield session_chroma_dir

    get_kb.cache_clear()
    get_settings.cache_clear()
    _clear_chroma_system_cache()
    mpatch.undo()


@pytest.fixture(scope="session")
def session_kb(session_chroma_dir: Path, isolate_chroma_dir: Path) -> SchemaKB:
    """Build and load one temporary SchemaKB once per session for reuse across tests."""
    _ = isolate_chroma_dir
    kb = SchemaKB(schemas_dir=Path("schemas"), chroma_dir=session_chroma_dir)
    kb.ensure_loaded()
    return kb

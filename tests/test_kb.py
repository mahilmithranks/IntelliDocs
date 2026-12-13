"""Tests for the ChromaDB schema knowledge base and schema API endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.kb import SchemaKB
from app.main import app


ALL_DOC_TYPES = ["bill_of_exchange", "grn", "invoice", "purchase_order"]


def test_reindex_is_idempotent(tmp_path: Path) -> None:
    """Reindexing twice must not duplicate field definitions or profiles."""
    kb = SchemaKB(schemas_dir=Path("schemas"), chroma_dir=tmp_path / "chroma")
    first = kb.reindex()
    second = kb.reindex()

    assert first["doc_types"] == 4
    assert first == second
    assert first["field_definitions"] == sum(
        s.total_fields for s in kb.list_schemas()
    )
    assert first["doc_type_profiles"] == 4


def test_retrieve_returns_all_required_fields_for_all_doc_types(session_kb: SchemaKB) -> None:
    """Every required field of all four document types must be returned by retrieval."""
    kb = session_kb

    for doc_type in ALL_DOC_TYPES:
        schema = kb.get_schema(doc_type)
        assert schema is not None
        required_pairs = {
            (f.section.value, f.name) for f in schema.fields if f.required
        }
        assert len(required_pairs) >= 1

        # Even with an unrelated query and small n_results, all required fields must appear
        retrieved = kb.retrieve_fields(
            doc_type=doc_type,
            query_texts=["unrelated filler words xyz"],
            n_results=3,
        )
        retrieved_pairs = {(f.section.value, f.name) for f in retrieved}
        assert required_pairs.issubset(retrieved_pairs), (
            f"Missing required fields for {doc_type}: {required_pairs - retrieved_pairs}"
        )


def test_semantic_search_finds_expected_fields_and_doc_types(session_kb: SchemaKB) -> None:
    """Semantic search matches realistic synonyms to the right field and doc type."""
    kb = session_kb

    inv_hits = kb.search_fields("Inv No. 4521", n_results=5)
    assert any(h.doc_type == "invoice" and h.field.name == "invoice_number" for h in inv_hits)

    grn_hits = kb.search_fields("Received By", n_results=5)
    assert any(h.doc_type == "grn" and h.field.name == "received_by" for h in grn_hits)

    boe_hits = kb.search_fields("Drawee", n_results=5)
    assert any(h.doc_type == "bill_of_exchange" and h.field.name == "drawee" for h in boe_hits)


def test_schema_api_endpoints() -> None:
    """Verify /health, /schemas, /schemas/{doc_type}, and /kb/reindex via TestClient."""
    with TestClient(app) as client:
        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        health_data = health_resp.json()
        assert health_data["status"] == "ok"
        assert health_data["kb_loaded"] is True
        assert sorted(health_data["kb_doc_types"]) == ALL_DOC_TYPES

        schemas_resp = client.get("/schemas")
        assert schemas_resp.status_code == 200
        summaries = schemas_resp.json()
        assert len(summaries) == 4
        assert sorted(item["doc_type"] for item in summaries) == ALL_DOC_TYPES
        for item in summaries:
            assert item["total_fields"] > 0
            assert item["required_fields"] > 0

        grn_resp = client.get("/schemas/grn")
        assert grn_resp.status_code == 200
        grn_data = grn_resp.json()
        assert grn_data["doc_type"] == "grn"
        assert any(f["name"] == "grn_number" for f in grn_data["fields"])

        missing_resp = client.get("/schemas/unknown_type")
        assert missing_resp.status_code == 404

        reindex_resp = client.post("/kb/reindex")
        assert reindex_resp.status_code == 200
        assert reindex_resp.json()["status"] == "reindexed"
        assert reindex_resp.json()["doc_types"] == 4


def test_kb_recovers_from_empty_collection_and_hnsw_segment_error(
    tmp_path: Path, session_chroma_dir: Path, caplog: object
) -> None:
    """SchemaKB reloads empty collections and rebuilds once on HNSW segment InternalError."""
    import logging
    import shutil
    from chromadb import errors as chroma_errors
    import pytest

    # 1. Empty collections despite _loaded=True must auto-load from schemas/*.json before querying
    empty_dir = tmp_path / "empty_chroma"
    kb_empty = SchemaKB(schemas_dir=Path("schemas"), chroma_dir=empty_dir)
    kb_empty._init_collections()
    kb_empty._schemas = kb_empty._load_schema_files()
    kb_empty._loaded = True
    assert kb_empty._field_col.count() == 0  # type: ignore[union-attr]

    fields_after_empty = kb_empty.retrieve_fields("invoice", ["Invoice No"], n_results=5)
    assert any(f.name == "invoice_number" for f in fields_after_empty)
    assert kb_empty._field_col.count() > 0  # type: ignore[union-attr]

    # 2. Missing/half-written HNSW segment in a temporary copy triggers one rebuild + retry
    corrupt_copy = tmp_path / "corrupt_chroma"
    shutil.copytree(
        session_chroma_dir,
        corrupt_copy,
        ignore=shutil.ignore_patterns("*.bin", "*.pickle"),
    )
    assert list(corrupt_copy.rglob("*.bin")) == []

    kb_corrupt = SchemaKB(schemas_dir=Path("schemas"), chroma_dir=corrupt_copy)
    kb_corrupt.ensure_loaded()

    orig_col = kb_corrupt._field_col
    assert orig_col is not None
    orig_query = orig_col.query
    query_calls = {"count": 0}

    class _FaultySegmentOnce:
        def __init__(self, inner: object) -> None:
            self._inner = inner

        def __getattr__(self, name: str) -> object:
            return getattr(self._inner, name)

        def query(self, *args: object, **kwargs: object) -> object:
            query_calls["count"] += 1
            if query_calls["count"] == 1:
                raise chroma_errors.InternalError(
                    "Error creating hnsw segment reader: Nothing found on disk"
                )
            return orig_query(*args, **kwargs)

    kb_corrupt._field_col = _FaultySegmentOnce(orig_col)
    caplog.set_level(logging.WARNING, logger="intellidocs.kb")  # type: ignore[attr-defined]

    recovered_fields = kb_corrupt.retrieve_fields("invoice", ["Inv No"], n_results=5)
    assert query_calls["count"] == 1
    assert any(f.name == "invoice_number" for f in recovered_fields)
    assert any("rebuilding KB once" in rec.message for rec in caplog.records)  # type: ignore[attr-defined]
    assert len(list(corrupt_copy.rglob("*.bin"))) > 0

    # Same recovery path works for search_fields
    query_calls["count"] = 0
    kb_corrupt._field_col = _FaultySegmentOnce(kb_corrupt._field_col)
    hits = kb_corrupt.search_fields("Drawee", n_results=3)
    assert any(h.field.name == "drawee" for h in hits)

    # 3. Persistent InternalError must NOT loop more than once (1 initial + 1 retry = 2 calls)
    attempts = {"n": 0}

    def _always_fail(_col: object) -> object:
        attempts["n"] += 1
        raise chroma_errors.InternalError(
            "Error creating hnsw segment reader: Nothing found on disk"
        )

    with pytest.raises(chroma_errors.InternalError):
        kb_corrupt._query_with_recovery(lambda: kb_corrupt._field_col, _always_fail)
    assert attempts["n"] == 2


def test_app_lifespan_warmup_loads_kb_and_logs(
    session_kb: SchemaKB,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """FastAPI lifespan should run KB + OCR warm-up cleanly when enabled."""
    import logging
    import app.main as main_mod
    from app.config import get_settings

    monkeypatch.setattr(main_mod, "get_kb", lambda: session_kb)
    monkeypatch.setenv("WARMUP_ON_STARTUP", "true")
    get_settings.cache_clear()
    caplog.set_level(logging.INFO, logger="intellidocs")

    try:
        with TestClient(main_mod.app) as client:
            resp = client.get("/health")
            assert resp.status_code == 200
            assert session_kb.is_loaded is True
        assert any("Startup warm-up" in rec.message for rec in caplog.records)
    finally:
        get_settings.cache_clear()

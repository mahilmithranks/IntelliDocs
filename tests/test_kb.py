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


def test_retrieve_returns_all_required_fields_for_all_doc_types(tmp_path: Path) -> None:
    """Every required field of all four document types must be returned by retrieval."""
    kb = SchemaKB(schemas_dir=Path("schemas"), chroma_dir=tmp_path / "chroma")
    kb.ensure_loaded()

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


def test_semantic_search_finds_expected_fields_and_doc_types(tmp_path: Path) -> None:
    """Semantic search matches realistic synonyms to the right field and doc type."""
    kb = SchemaKB(schemas_dir=Path("schemas"), chroma_dir=tmp_path / "chroma")
    kb.ensure_loaded()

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

"""Tests for LLM client caching/retries, keyword scoring, classification, and page grouping."""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Sequence, Type

from google.genai import errors as genai_errors

from app.classify import classify_pages, compute_keyword_scores, group_classified_pages
from app.config import Settings
from app.kb import SchemaKB
from app.llm import GeminiClient, ImagePart, LLMClient, MockClient, PromptPart
from app.models import (
    ClassificationLabel,
    ClassificationResult,
    PageClassification,
    PageClassificationVotes,
    PageData,
    PageMode,
)


def _make_page(page_no: int, text: str, mode: PageMode = PageMode.text) -> PageData:
    """Construct a minimal PageData object for unit tests."""
    return PageData(page_no=page_no, mode=mode, text=text)


def test_keyword_scoring_picks_right_type_for_four_fixtures(session_kb: SchemaKB) -> None:
    """Keyword scoring must pick the right doc type for all 4 fixture texts."""
    kb = session_kb
    schemas = {dt: kb.get_schema(dt) for dt in kb.doc_types}  # type: ignore[misc]

    fixtures = {
        "invoice": "TAX INVOICE Invoice No: INV/26-1001 Invoice Date: 12/10/2026 Bill To: Alpha GSTIN: 27ABCDE1234F1Z5 Amount Due: 1000",
        "purchase_order": "PURCHASE ORDER PO Number: PO-2026-4455 Order Date: 05/01/2026 Ship To: Warehouse 1 Incoterms: FOB",
        "grn": "GOODS RECEIVED NOTE GRN No.: GRN-2026-301 Against PO: PO-2026-4455 Received By: John Inspection: Passed Accepted: 10 Rejected: 0",
        "bill_of_exchange": "BILL OF EXCHANGE At 90 days after sight pay to Bank Drawee: Beta Corp Drawer: Gamma Ltd Tenor: 90 days Maturity Date: 10/12/2026",
    }

    for expected_dt, text in fixtures.items():
        scores = compute_keyword_scores(text, schemas)  # type: ignore[arg-type]
        best_dt = max(scores, key=lambda k: scores[k])
        assert best_dt == expected_dt, f"Expected {expected_dt}, got {best_dt} ({scores})"
        assert scores[expected_dt] > 0.4


def test_grouping_splits_mixed_and_back_to_back_documents() -> None:
    """Grouping merges continuations and splits on type changes or starts_new_document."""
    pages = [
        _make_page(1, "Invoice page 1"),
        _make_page(2, "Invoice page 2 continuation"),
        _make_page(3, "Purchase Order page 3"),
        _make_page(4, "Purchase Order #2 page 4"),
        _make_page(5, "GRN page 5"),
    ]
    votes = [
        PageClassificationVotes(
            page=1, llm_type="invoice", llm_confidence=0.9, keyword_scores={}, embedding_scores={},
            combined_scores={"invoice": 0.9}, final_type="invoice", type_confidence=0.9, starts_new_document=True,
        ),
        PageClassificationVotes(
            page=2, llm_type="invoice", llm_confidence=0.85, keyword_scores={}, embedding_scores={},
            combined_scores={"invoice": 0.85}, final_type="invoice", type_confidence=0.85, starts_new_document=False,
        ),
        PageClassificationVotes(
            page=3, llm_type="purchase_order", llm_confidence=0.92, keyword_scores={}, embedding_scores={},
            combined_scores={"purchase_order": 0.92}, final_type="purchase_order", type_confidence=0.92, starts_new_document=True,
        ),
        PageClassificationVotes(
            page=4, llm_type="purchase_order", llm_confidence=0.91, keyword_scores={}, embedding_scores={},
            combined_scores={"purchase_order": 0.91}, final_type="purchase_order", type_confidence=0.91, starts_new_document=True,
        ),
        PageClassificationVotes(
            page=5, llm_type="grn", llm_confidence=0.88, keyword_scores={}, embedding_scores={},
            combined_scores={"grn": 0.88}, final_type="grn", type_confidence=0.88, starts_new_document=True,
        ),
    ]
    groups = group_classified_pages(pages, votes)
    assert [(g.doc_type, [p.page_no for p in g.pages]) for g in groups] == [
        ("invoice", [1, 2]),
        ("purchase_order", [3]),
        ("purchase_order", [4]),
        ("grn", [5]),
    ]


def test_classify_pages_offline_mock_mixed_and_unknown(
    tmp_path: Path, session_kb: SchemaKB
) -> None:
    """Offline MockClient ensemble classifies mixed docs and marks gibberish as unknown."""
    cfg = Settings(mock_llm=True, cache_enabled=True, cache_dir=tmp_path / "cache")
    kb = session_kb
    client = MockClient(settings=cfg)

    pages = [
        _make_page(1, "TAX INVOICE Tax Invoice #: INV/26-101 Invoice Date: 01/05/2026 Amount Due: 5000"),
        _make_page(2, "Invoice Line Items (Continued) Page 2 of 2 Subtotal: 4500 Total Amount: 5000"),
        _make_page(3, "GOODS RECEIVED NOTE GRN No.: GRN-2026-10 Against PO: PO-1 Received By: Alice"),
        _make_page(4, "lorem ipsum random meaningless words without any business cues"),
    ]
    groups = classify_pages(pages, kb=kb, llm_client=client, settings=cfg)
    assert [(g.doc_type, [p.page_no for p in g.pages]) for g in groups] == [
        ("invoice", [1, 2]),
        ("grn", [3]),
        ("unknown", [4]),
    ]


def test_llm_disk_cache_hits_on_repeat_call(tmp_path: Path) -> None:
    """Second identical generate_structured call must hit disk cache without calling provider."""

    class CountingClient(LLMClient):
        def __init__(self) -> None:
            super().__init__(
                provider_name="test",
                model_name="test-model",
                cache_enabled=True,
                cache_dir=tmp_path / "cache",
            )
            self.calls = 0

        def _call_uncached(self, system: str, parts: Sequence[PromptPart], response_model: Type[Any]) -> Any:
            self.calls += 1
            return ClassificationResult(
                pages=[
                    PageClassification(
                        page=1,
                        doc_type=ClassificationLabel.invoice,
                        confidence=0.95,
                        starts_new_document=True,
                        reason="test",
                    )
                ]
            )

    c = CountingClient()
    parts: List[PromptPart] = ["Page 1 text", ImagePart(data=b"fake-png-bytes")]
    r1 = c.generate_structured("sys", parts, ClassificationResult)
    assert c.calls == 1
    assert c.last_cache_hit is False

    r2 = c.generate_structured("sys", parts, ClassificationResult)
    assert c.calls == 1
    assert c.last_cache_hit is True
    assert r1 == r2


def test_gemini_client_repair_and_retry_logic(tmp_path: Path, monkeypatch: object) -> None:
    """GeminiClient retries on 503 and sends a repair prompt if JSON fails validation."""
    cfg = Settings(
        gemini_api_key="dummy-test-key-not-real",
        gemini_model="gemini-2.5-flash",
        cache_enabled=False,
        cache_dir=tmp_path / "cache",
    )
    client = GeminiClient(settings=cfg)

    attempts = {"count": 0}
    valid_json = ClassificationResult(
        pages=[
            PageClassification(
                page=1,
                doc_type=ClassificationLabel.grn,
                confidence=0.9,
                starts_new_document=True,
                reason="GRN header present",
            )
        ]
    ).model_dump_json()

    def _fake_generate(model: str, contents: Any, config: Any) -> Any:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise genai_errors.ServerError(503, {"error": {"message": "temporary unavailable"}}, None)
        if attempts["count"] == 2:
            # Invalid JSON missing required fields -> triggers repair retry
            return type("Resp", (), {"text": '{"pages": [{"page": 1}]}'})()
        return type("Resp", (), {"text": valid_json})()

    monkeypatch.setattr(client._client.models, "generate_content", _fake_generate)  # type: ignore[attr-defined]
    res = client.generate_structured("sys", ["=== PAGE 1 ===\nGRN"], ClassificationResult)
    assert attempts["count"] == 3
    assert res.pages[0].doc_type == ClassificationLabel.grn


def test_mock_never_shares_cache_with_gemini(tmp_path: Path, monkeypatch: object) -> None:
    """MockClient answer must never be returned to GeminiClient sharing the same cache_dir."""
    shared_cache_dir = tmp_path / "shared_cache"
    parts: List[PromptPart] = ["=== PAGE 1 ===\nTAX INVOICE Invoice No: INV-101"]

    mock_cfg = Settings(mock_llm=True, cache_enabled=True, cache_dir=shared_cache_dir)
    mock_client = MockClient(settings=mock_cfg)
    mock_res = mock_client.generate_structured("sys", parts, ClassificationResult)
    assert mock_client.cache_enabled is False
    assert mock_res.pages[0].doc_type == ClassificationLabel.invoice

    gemini_cfg = Settings(
        gemini_api_key="dummy-test-key-not-real",
        gemini_model="gemini-2.5-flash",
        cache_enabled=True,
        cache_dir=shared_cache_dir,
    )
    gemini_client = GeminiClient(settings=gemini_cfg)

    # Cache keys differ by provider/model/schema even for identical inputs
    assert mock_client._build_cache_key("sys", parts, ClassificationResult) != (
        gemini_client._build_cache_key("sys", parts, ClassificationResult)
    )
    other_model_cfg = Settings(
        gemini_api_key="dummy-test-key-not-real",
        gemini_model="gemini-3.5-flash",
        cache_enabled=True,
        cache_dir=shared_cache_dir,
    )
    other_gemini = GeminiClient(settings=other_model_cfg)
    assert gemini_client._build_cache_key("sys", parts, ClassificationResult) != (
        other_gemini._build_cache_key("sys", parts, ClassificationResult)
    )
    assert gemini_client._build_cache_key("sys", parts, ClassificationResult) != (
        gemini_client._build_cache_key("sys", parts, PageClassification)
    )

    # GeminiClient must actually invoke its own API call (not hit any mock cache entry)
    gemini_calls = {"count": 0}
    gemini_json = ClassificationResult(
        pages=[
            PageClassification(
                page=1,
                doc_type=ClassificationLabel.purchase_order,
                confidence=0.99,
                starts_new_document=True,
                reason="real gemini call",
            )
        ]
    ).model_dump_json()

    def _fake_gemini(model: str, contents: Any, config: Any) -> Any:
        gemini_calls["count"] += 1
        return type("Resp", (), {"text": gemini_json})()

    monkeypatch.setattr(gemini_client._client.models, "generate_content", _fake_gemini)  # type: ignore[attr-defined]
    res1 = gemini_client.generate_structured("sys", parts, ClassificationResult)
    assert gemini_calls["count"] == 1
    assert gemini_client.last_cache_hit is False
    assert res1.pages[0].doc_type == ClassificationLabel.purchase_order

    # Second GeminiClient call hits Gemini's own cache entry
    res2 = gemini_client.generate_structured("sys", parts, ClassificationResult)
    assert gemini_calls["count"] == 1
    assert gemini_client.last_cache_hit is True
    assert res2 == res1


def test_gemini_retry_backoff_cap_and_info_logging(
    tmp_path: Path, monkeypatch: Any, caplog: Any
) -> None:
    """GeminiClient logs retry waits at INFO and stops retrying once MAX_RETRY_BACKOFF_S is spent."""
    import logging
    import pytest
    from app.llm import LLMResponseError

    cfg = Settings(
        gemini_api_key="dummy-test-key-not-real",
        gemini_model="gemini-2.5-flash",
        cache_enabled=False,
        cache_dir=tmp_path / "cache",
        max_retry_backoff_s=5.0,
    )
    client = GeminiClient(settings=cfg)

    sleeps: List[float] = []
    monkeypatch.setattr("app.llm.time.sleep", lambda s: sleeps.append(float(s)))

    def _always_503(model: str, contents: Any, config: Any) -> Any:
        raise genai_errors.ServerError(503, {"error": {"message": "service unavailable"}}, None)

    monkeypatch.setattr(client._client.models, "generate_content", _always_503)  # type: ignore[attr-defined]
    caplog.set_level(logging.INFO, logger="intellidocs.llm")

    with pytest.raises(LLMResponseError):
        client.generate_structured("sys", ["=== PAGE 1 ===\nINV"], ClassificationResult)

    # Exponential sleeps (2.0 + 3.0 capped from 4.0) must never exceed max_retry_backoff_s=5.0
    assert sleeps == [2.0, 3.0]
    assert sum(sleeps) <= 5.0
    info_msgs = [r.message for r in caplog.records if r.levelno == logging.INFO]
    assert any("Gemini retry attempt 1/5" in m for m in info_msgs)
    assert any("backoff cap" in m for m in info_msgs)

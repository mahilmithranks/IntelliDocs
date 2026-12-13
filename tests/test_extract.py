"""Tests for extraction chunking/merging, pipeline orchestration, and POST /extract."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence, Type

from fastapi.testclient import TestClient

from app.config import Settings
from app.extract import extract_documents
from app.kb import SchemaKB
from app.llm import LLMClient, PromptPart
from app.main import app
from app.models import (
    DocumentGroup,
    ExtractionResponse,
    LLMCell,
    LLMExtraction,
    LLMField,
    LLMLineItem,
    PageData,
    PageMode,
)


def test_chunking_merges_headers_by_confidence_and_concatenates_lines(
    session_kb: SchemaKB,
) -> None:
    """Multi-page chunking keeps highest-confidence headers, merges collisions, and concats rows."""

    class TwoChunkStubClient(LLMClient):
        def __init__(self) -> None:
            super().__init__("stub", "stub-1", cache_enabled=False)
            self.calls = 0

        def _call_uncached(self, system: str, parts: Sequence[PromptPart], response_model: Type[Any]) -> Any:
            self.calls += 1
            if self.calls == 1:
                return LLMExtraction(
                    fields=[
                        LLMField(name="invoice_number", value="INV-100", page=1, evidence="Inv No: INV-100", confidence=0.95),
                        LLMField(name="total_amount", value=None, page=None, evidence=None, confidence=0.0),
                    ],
                    discovered_fields=[
                        LLMField(name="salesperson", value="Alice", page=1, evidence="Salesperson: Alice", confidence=0.90),
                    ],
                    line_items=[
                        LLMLineItem(
                            page=1,
                            evidence="Widget A 2 100.00 200.00",
                            confidence=0.92,
                            cells=[LLMCell(name="description", value="Widget A"), LLMCell(name="amount", value="200.00")],
                        )
                    ],
                )
            return LLMExtraction(
                fields=[
                    LLMField(name="invoice_number", value="INV-100-LOW", page=2, evidence="INV-100-LOW", confidence=0.40),
                    LLMField(name="total_amount", value="500.00", page=2, evidence="Total Amount: 500.00", confidence=0.93),
                ],
                discovered_fields=[
                    # Collides with canonical header field currency -> should merge into schema field
                    LLMField(name="currency", value="USD", page=2, evidence="Currency: USD", confidence=0.88),
                ],
                line_items=[
                    LLMLineItem(
                        page=2,
                        evidence="Widget B 3 100.00 300.00",
                        confidence=0.91,
                        cells=[LLMCell(name="description", value="Widget B"), LLMCell(name="amount", value="300.00")],
                    )
                ],
            )

    cfg = Settings(max_pages_per_llm_call=1, conf_ok=0.80)
    kb = session_kb
    group = DocumentGroup(
        doc_index=0,
        doc_type="invoice",
        type_confidence=0.93,
        pages=[
            PageData(page_no=1, mode=PageMode.text, text="Inv No: INV-100 Salesperson: Alice"),
            PageData(page_no=2, mode=PageMode.text, text="Currency: USD Total Amount: 500.00"),
        ],
    )
    stub = TwoChunkStubClient()
    artifacts = extract_documents([group], kb=kb, llm_client=stub, settings=cfg, debug=True)

    assert stub.calls == 2
    doc = artifacts.documents[0]
    assert doc.fields["invoice_number"].value == "INV-100"
    assert doc.fields["total_amount"].value == "500.00"
    assert doc.fields["total_amount"].page == 2
    assert doc.fields["currency"].value == "USD"
    assert "currency" not in doc.discovered_fields
    assert doc.discovered_fields["salesperson"].value == "Alice"
    assert [li.row for li in doc.line_items] == [1, 2]
    assert [li.cells["description"] for li in doc.line_items] == ["Widget A", "Widget B"]
    assert len(artifacts.prompts_debug) == 2


def test_unknown_document_group_skips_extraction(session_kb: SchemaKB) -> None:
    """Unknown document groups return empty fields and needs_review=True."""
    cfg = Settings(mock_llm=True)
    kb = session_kb
    stub = LLMClient  # not called
    _ = stub
    from app.llm import MockClient

    group = DocumentGroup(
        doc_index=0,
        doc_type="unknown",
        type_confidence=0.20,
        pages=[PageData(page_no=1, mode=PageMode.text, text="random gibberish")],
    )
    artifacts = extract_documents([group], kb=kb, llm_client=MockClient(settings=cfg), settings=cfg)
    doc = artifacts.documents[0]
    assert doc.document_type == "unknown"
    assert doc.needs_review is True
    assert doc.fields == {}
    assert any("unknown" in w.lower() for w in doc.warnings)


def test_post_extract_endpoint_offline_and_errors(monkeypatch: Any) -> None:
    """POST /extract works offline with MOCK_LLM=true and returns 400 with request_id on bad file."""
    monkeypatch.setenv("MOCK_LLM", "true")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            sample_bytes = Path("eval/dataset/pdfs/inv_clean_01.pdf").read_bytes()
            resp = client.post(
                "/extract?debug=true",
                files={"file": ("inv_clean_01.pdf", sample_bytes, "application/pdf")},
            )
            assert resp.status_code == 200
            body = resp.json()
            parsed = ExtractionResponse.model_validate(body)
            assert parsed.filename == "inv_clean_01.pdf"
            assert parsed.num_pages == 1
            assert parsed.request_id
            assert len(parsed.documents) == 1
            doc = parsed.documents[0]
            assert doc.document_type == "invoice"
            assert "invoice_number" in doc.fields
            assert doc.fields["invoice_number"].value is not None
            assert doc.fields["invoice_number"].page == 1
            assert parsed.debug is not None
            assert 0 in parsed.debug.retrieved_fields
            assert len(parsed.debug.prompts) >= 1

            bad_resp = client.post(
                "/extract",
                files={"file": ("bad.txt", b"hello not a pdf", "text/plain")},
            )
            assert bad_resp.status_code == 400
            bad_json = bad_resp.json()
            assert "request_id" in bad_json and bad_json["request_id"]
    finally:
        get_settings.cache_clear()


def test_empty_line_items_are_dropped_during_merge(session_kb: SchemaKB) -> None:
    """Line-item rows with no cells or only empty/whitespace values must be dropped."""

    class EmptyRowsStubClient(LLMClient):
        def __init__(self) -> None:
            super().__init__("stub", "stub-empty-rows", cache_enabled=False)

        def _call_uncached(self, system: str, parts: Sequence[PromptPart], response_model: Type[Any]) -> Any:
            return LLMExtraction(
                fields=[
                    LLMField(name="invoice_number", value="INV-77", page=1, evidence="INV-77", confidence=0.95),
                ],
                discovered_fields=[],
                line_items=[
                    LLMLineItem(page=1, evidence="empty cells list", cells=[], confidence=0.9),
                    LLMLineItem(
                        page=1,
                        evidence="only whitespace cells",
                        cells=[LLMCell(name="description", value="   "), LLMCell(name="amount", value=None)],
                        confidence=0.9,
                    ),
                    LLMLineItem(
                        page=1,
                        evidence="Widget X 2 50.00 100.00",
                        cells=[LLMCell(name="description", value="Widget X"), LLMCell(name="amount", value="100.00")],
                        confidence=0.92,
                    ),
                ],
            )

    cfg = Settings(conf_ok=0.80)
    kb = session_kb
    group = DocumentGroup(
        doc_index=0,
        doc_type="invoice",
        type_confidence=0.95,
        pages=[PageData(page_no=1, mode=PageMode.text, text="INV-77 Widget X 2 50.00 100.00")],
    )
    artifacts = extract_documents([group], kb=kb, llm_client=EmptyRowsStubClient(), settings=cfg)
    items = artifacts.documents[0].line_items
    assert len(items) == 1
    assert items[0].row == 1
    assert items[0].cells["description"] == "Widget X"


def test_debug_output_never_contains_api_key(monkeypatch: Any) -> None:
    """Serialized debug output must never leak GEMINI_API_KEY or GROQ_API_KEY."""
    secret_gemini = "AIzaSySecretTestKey987654321DoNotLeak"
    secret_groq = "gsk_SecretGroqTestKey987654321DoNotLeak"
    monkeypatch.setenv("MOCK_LLM", "true")
    monkeypatch.setenv("GEMINI_API_KEY", secret_gemini)
    monkeypatch.setenv("GROQ_API_KEY", secret_groq)
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            sample_bytes = Path("eval/dataset/pdfs/inv_clean_01.pdf").read_bytes()
            resp = client.post(
                "/extract?debug=true",
                files={"file": ("inv_clean_01.pdf", sample_bytes, "application/pdf")},
            )
            assert resp.status_code == 200
            raw_text = resp.text
            assert secret_gemini not in raw_text
            assert secret_groq not in raw_text
    finally:
        get_settings.cache_clear()


def test_empty_line_items_trigger_one_repair_retry(session_kb: SchemaKB) -> None:
    """When line_items include empty-cell rows, extract_documents performs one repair retry."""

    class RepairStubClient(LLMClient):
        def __init__(self) -> None:
            super().__init__("stub", "stub-repair", cache_enabled=False)
            self.calls = 0

        def _call_uncached(self, system: str, parts: Sequence[PromptPart], response_model: Type[Any]) -> Any:
            self.calls += 1
            if self.calls == 1:
                return LLMExtraction(
                    fields=[LLMField(name="invoice_number", value="INV-90", page=1, evidence="INV-90", confidence=0.95)],
                    line_items=[
                        LLMLineItem(page=1, evidence="Pump 2 500.00 1000.00", cells=[], confidence=0.8),
                    ],
                )
            return LLMExtraction(
                fields=[LLMField(name="invoice_number", value="INV-90", page=1, evidence="INV-90", confidence=0.95)],
                line_items=[
                    LLMLineItem(
                        page=1,
                        evidence="Pump 2 500.00 1000.00",
                        cells=[
                            LLMCell(name="description", value="Pump"),
                            LLMCell(name="quantity", value="2"),
                            LLMCell(name="unit_price", value="500.00"),
                            LLMCell(name="amount", value="1000.00"),
                        ],
                        confidence=0.92,
                    ),
                ],
            )

    cfg = Settings(conf_ok=0.80)
    kb = session_kb
    group = DocumentGroup(
        doc_index=0,
        doc_type="invoice",
        type_confidence=0.95,
        pages=[PageData(page_no=1, mode=PageMode.text, text="INV-90 Pump 2 500.00 1000.00")],
    )
    stub = RepairStubClient()
    artifacts = extract_documents([group], kb=kb, llm_client=stub, settings=cfg)
    assert stub.calls == 2
    items = artifacts.documents[0].line_items
    assert len(items) == 1
    assert items[0].cells["description"] == "Pump"
    assert items[0].cells["amount"] == "1000.00"


def test_request_timeout_returns_504_with_request_id(monkeypatch: Any) -> None:
    """POST /extract returns HTTP 504 with request_id when REQUEST_TIMEOUT_S is exceeded."""
    monkeypatch.setenv("MOCK_LLM", "true")
    monkeypatch.setenv("REQUEST_TIMEOUT_S", "0.001")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        import time

        real_classify = __import__("app.pipeline", fromlist=["classify_pages"]).classify_pages

        def _slow_classify(*args: Any, **kwargs: Any) -> Any:
            time.sleep(0.02)
            return real_classify(*args, **kwargs)

        monkeypatch.setattr("app.pipeline.classify_pages", _slow_classify)
        with TestClient(app) as client:
            sample_bytes = Path("eval/dataset/pdfs/inv_clean_01.pdf").read_bytes()
            resp = client.post(
                "/extract",
                files={"file": ("inv_clean_01.pdf", sample_bytes, "application/pdf")},
            )
            assert resp.status_code == 504
            payload = resp.json()
            assert payload.get("request_id")
            assert "REQUEST_TIMEOUT_S" in payload.get("detail", "")
    finally:
        get_settings.cache_clear()


def test_fragmented_rows_consolidated_when_consecutive_and_complementary(session_kb: SchemaKB) -> None:
    """Fragmented 2-line rows merge when complementary and consecutive, never when both have description."""

    class FragmentedStubClient(LLMClient):
        def __init__(self) -> None:
            super().__init__("stub", "stub-frag", cache_enabled=False)

        def _call_uncached(self, system: str, parts: Sequence[PromptPart], response_model: Type[Any]) -> Any:
            return LLMExtraction(
                fields=[LLMField(name="invoice_number", value="INV-50", page=1, evidence="INV-50", confidence=0.95)],
                line_items=[
                    # Item 1 fragmented across 2 consecutive lines on page 1 (second lacks description/amount)
                    LLMLineItem(
                        page=1,
                        evidence="1. Brass Valve EUR 400.00",
                        cells=[
                            LLMCell(name="description", value="Brass Valve"),
                            LLMCell(name="amount", value="EUR 400.00"),
                        ],
                        confidence=0.9,
                    ),
                    LLMLineItem(
                        page=1,
                        evidence="101-12-9000   4 pcs   EUR 100.00",
                        cells=[
                            LLMCell(name="item_code", value="101-12-9000"),
                            LLMCell(name="quantity", value="4"),
                            LLMCell(name="unit", value="pcs"),
                            LLMCell(name="unit_price", value="EUR 100.00"),
                        ],
                        confidence=0.9,
                    ),
                    # Two separate rows BOTH having descriptions must NEVER merge even if adjacent
                    LLMLineItem(
                        page=1,
                        evidence="2. Copper Pipe EUR 200.00",
                        cells=[
                            LLMCell(name="description", value="Copper Pipe"),
                            LLMCell(name="amount", value="EUR 200.00"),
                        ],
                        confidence=0.9,
                    ),
                    LLMLineItem(
                        page=1,
                        evidence="3. Steel Bolt EUR 50.00",
                        cells=[
                            LLMCell(name="description", value="Steel Bolt"),
                            LLMCell(name="amount", value="EUR 50.00"),
                        ],
                        confidence=0.9,
                    ),
                ],
            )

    cfg = Settings(conf_ok=0.80)
    group = DocumentGroup(
        doc_index=0,
        doc_type="invoice",
        type_confidence=0.95,
        pages=[
            PageData(
                page_no=1,
                mode=PageMode.text,
                text=(
                    "INV-50\n"
                    "1. Brass Valve EUR 400.00\n"
                    "101-12-9000   4 pcs   EUR 100.00\n"
                    "2. Copper Pipe EUR 200.00\n"
                    "3. Steel Bolt EUR 50.00"
                ),
            )
        ],
    )
    artifacts = extract_documents([group], kb=session_kb, llm_client=FragmentedStubClient(), settings=cfg)
    items = artifacts.documents[0].line_items
    assert len(items) == 3
    assert items[0].cells["description"] == "Brass Valve"
    assert items[0].cells["quantity"] == "4"
    assert items[0].cells["unit_price"] == "EUR 100.00"
    assert items[0].cells["amount"] == "EUR 400.00"
    assert items[1].cells["description"] == "Copper Pipe"
    assert items[2].cells["description"] == "Steel Bolt"


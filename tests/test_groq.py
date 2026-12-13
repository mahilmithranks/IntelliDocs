"""Offline tests for GroqClient using stubbed httpx.MockTransport."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List

import fitz
from fastapi.testclient import TestClient
import httpx
from PIL import Image, ImageDraw
import pytest

from app.config import Settings, get_settings
from app.kb import SchemaKB
from app.llm import (
    GeminiClient,
    GroqClient,
    ImagePart,
    LLMResponseError,
    PromptPart,
    RateLimitQuotaError,
    get_llm_client,
)
from app.models import (
    ClassificationLabel,
    ClassificationResult,
    LLMCell,
    LLMExtraction,
    LLMField,
    LLMLineItem,
    PageClassification,
)
from app.pipeline import run_pipeline


def _make_scanned_invoice_pdf(out_path: Path) -> Path:
    """Create a minimal upright image-only invoice PDF for offline pipeline fallback tests."""
    img = Image.new("RGB", (900, 500), color="white")
    draw = ImageDraw.Draw(img)
    lines = [
        "TAX INVOICE",
        "Invoice No: INV-GRQ-101",
        "Invoice Date: 2026-03-14",
        "Vendor: Northwind Supplies Ltd",
        "Buyer: Contoso Retail Inc",
        "Currency: USD",
        "Total Amount: USD 500.00",
    ]
    y = 40
    for ln in lines:
        draw.text((40, y), ln, fill="black")
        y += 45

    img_bytes = out_path.with_suffix(".png")
    img.save(img_bytes)
    doc = fitz.open()
    page = doc.new_page(width=600, height=340)
    page.insert_image(fitz.Rect(0, 0, 600, 340), filename=str(img_bytes))
    doc.save(str(out_path))
    doc.close()
    return out_path


def test_get_llm_client_selects_groq_and_requires_key(tmp_path: Path) -> None:
    """LLM_PROVIDER=groq selects GroqClient and fails fast if GROQ_API_KEY is missing."""
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        get_llm_client(
            Settings(llm_provider="groq", groq_api_key=None, mock_llm=False, cache_enabled=False)
        )

    client = get_llm_client(
        Settings(
            llm_provider="groq",
            groq_api_key="gsk_test_dummy_key_0001",
            groq_model="openai/gpt-oss-120b",
            mock_llm=False,
            cache_dir=tmp_path / "cache",
        )
    )
    assert isinstance(client, GroqClient)
    assert client.provider_name == "groq"
    assert client.model_name == "openai/gpt-oss-120b"
    assert client.supports_vision is False


def test_health_reports_groq_model_when_selected(
    session_kb: SchemaKB,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /health returns active Groq model name when LLM_PROVIDER=groq."""
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "get_kb", lambda: session_kb)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("MOCK_LLM", "false")
    monkeypatch.setenv("WARMUP_ON_STARTUP", "false")
    get_settings.cache_clear()
    try:
        with TestClient(main_mod.app) as client:
            resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["llm_provider"] == "groq"
        assert body["model"] == "openai/gpt-oss-120b"
    finally:
        get_settings.cache_clear()


def test_groq_cache_key_isolation_and_hits(tmp_path: Path) -> None:
    """Groq cache keys isolate by provider and model, and repeat calls hit diskcache."""
    shared_cache = tmp_path / "shared_cache"
    parts: List[PromptPart] = ["=== PAGE 1 ===\nTAX INVOICE # 123"]

    groq_qwen = GroqClient(
        settings=Settings(
            llm_provider="groq",
            groq_api_key="gsk_test_cache_0001",
            groq_model="qwen/qwen3.8-27b",
            cache_enabled=True,
            cache_dir=shared_cache,
        ),
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "content": ClassificationResult(
                                        pages=[
                                            PageClassification(
                                                page=1,
                                                doc_type=ClassificationLabel.invoice,
                                                confidence=0.91,
                                                starts_new_document=True,
                                                reason="Invoice header",
                                            )
                                        ]
                                    ).model_dump_json()
                                }
                            }
                        ]
                    },
                )
            )
        ),
    )

    calls = {"n": 0}

    def _counting_handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": ClassificationResult(
                                pages=[
                                    PageClassification(
                                        page=1,
                                        doc_type=ClassificationLabel.invoice,
                                        confidence=0.92,
                                        starts_new_document=True,
                                        reason="Groq oss",
                                    )
                                ]
                            ).model_dump_json()
                        }
                    }
                ]
            },
        )

    groq_oss = GroqClient(
        settings=Settings(
            llm_provider="groq",
            groq_api_key="gsk_test_cache_0002",
            groq_model="openai/gpt-oss-120b",
            cache_enabled=True,
            cache_dir=shared_cache,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_counting_handler)),
    )
    gemini_client = GeminiClient(
        settings=Settings(
            gemini_api_key="dummy-gemini-key",
            gemini_model="gemini-2.5-flash",
            cache_enabled=True,
            cache_dir=shared_cache,
        )
    )

    k_qwen = groq_qwen._build_cache_key("sys", parts, ClassificationResult)
    k_oss = groq_oss._build_cache_key("sys", parts, ClassificationResult)
    k_gem = gemini_client._build_cache_key("sys", parts, ClassificationResult)
    assert len({k_qwen, k_oss, k_gem}) == 3

    r1 = groq_oss.generate_structured("sys", parts, ClassificationResult)
    assert calls["n"] == 1
    assert groq_oss.last_cache_hit is False

    r2 = groq_oss.generate_structured("sys", parts, ClassificationResult)
    assert calls["n"] == 1
    assert groq_oss.last_cache_hit is True
    assert r1 == r2


def test_groq_retry_repair_and_key_redaction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """GroqClient retries 503/429, sends JSON repair prompts, and never leaks GROQ_API_KEY."""
    secret = "gsk_super_secret_token_987654321"
    monkeypatch.setattr("app.llm.time.sleep", lambda _s: None)

    attempts = {"n": 0}
    valid_json = ClassificationResult(
        pages=[
            PageClassification(
                page=1,
                doc_type=ClassificationLabel.grn,
                confidence=0.9,
                starts_new_document=True,
                reason="GRN detected",
            )
        ]
    ).model_dump_json()

    def _retry_then_repair(req: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        assert req.headers.get("authorization") == f"Bearer {secret}"
        if attempts["n"] == 1:
            return httpx.Response(503, text=f"Upstream error for {secret}")
        if attempts["n"] == 2:
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"pages": [{"page": 1}]}'}}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": valid_json}}]})

    caplog.set_level(logging.INFO, logger="intellidocs.llm")
    client = GroqClient(
        settings=Settings(
            llm_provider="groq",
            groq_api_key=secret,
            groq_model="openai/gpt-oss-120b",
            cache_enabled=False,
            max_retry_backoff_s=10.0,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_retry_then_repair)),
    )
    res = client.generate_structured("sys", ["=== PAGE 1 ===\nGRN"], ClassificationResult)
    assert attempts["n"] == 3
    assert res.pages[0].doc_type == ClassificationLabel.grn
    assert not any(secret in rec.getMessage() for rec in caplog.records)

    # Persistent 429 must hit backoff cap, raise RateLimitQuotaError, and redact secret
    always_429_client = GroqClient(
        settings=Settings(
            llm_provider="groq",
            groq_api_key=secret,
            groq_model="openai/gpt-oss-120b",
            cache_enabled=False,
            max_retry_backoff_s=2.0,
        ),
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(429, text=f"Rate limit exceeded for Bearer {secret}")
            )
        ),
    )
    with pytest.raises(RateLimitQuotaError) as exc_info:
        always_429_client.generate_structured("sys", ["=== PAGE 1 ===\nGRN"], ClassificationResult)
    assert secret not in str(exc_info.value)
    assert not any(secret in rec.getMessage() for rec in caplog.records)

    # Persistent 400 non-retryable raises LLMResponseError with key redacted
    bad_req_client = GroqClient(
        settings=Settings(
            llm_provider="groq",
            groq_api_key=secret,
            groq_model="openai/gpt-oss-120b",
            cache_enabled=False,
        ),
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(400, text=f"Invalid key {secret}")
            )
        ),
    )
    with pytest.raises(LLMResponseError) as bad_exc:
        bad_req_client.generate_structured("sys", ["=== PAGE 1 ===\nGRN"], ClassificationResult)
    assert secret not in str(bad_exc.value)
    assert "[REDACTED]" in str(bad_exc.value)


def test_groq_vision_unsupported_falls_back_to_ocr_and_warns(
    tmp_path: Path,
    session_kb: SchemaKB,
) -> None:
    """When Groq model rejects or lacks vision, client drops images and pipeline warns."""
    seen_payloads: List[Dict[str, Any]] = []

    def _text_only_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        seen_payloads.append(body)
        # First call expects image_url -> simulate runtime rejection on vision model
        user_content = body["messages"][1]["content"]
        if isinstance(user_content, list):
            return httpx.Response(
                400,
                json={"error": {"message": "messages[1].content must be a string", "type": "invalid_request_error"}},
            )
        schema_name = body["response_format"]["json_schema"]["name"]
        if schema_name == "ClassificationResult":
            out = ClassificationResult(
                pages=[
                    PageClassification(
                        page=1,
                        doc_type=ClassificationLabel.invoice,
                        confidence=0.90,
                        starts_new_document=True,
                        reason="Invoice OCR text",
                    )
                ]
            ).model_dump_json()
        else:
            out = LLMExtraction(
                fields=[
                    LLMField(name="invoice_number", value="INV-GRQ-101", page=1, evidence="Invoice No: INV-GRQ-101", confidence=0.95),
                    LLMField(name="total_amount", value="500.00", page=1, evidence="Total Amount: USD 500.00", confidence=0.95),
                ],
                discovered_fields=[],
                line_items=[],
            ).model_dump_json()
        return httpx.Response(200, json={"choices": [{"message": {"content": out}}]})

    groq = GroqClient(
        settings=Settings(
            llm_provider="groq",
            groq_api_key="gsk_test_vision_fallback",
            groq_model="qwen/qwen3.8-27b",
            cache_enabled=False,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_text_only_handler)),
    )

    pdf_path = _make_scanned_invoice_pdf(tmp_path / "scanned_fallback.pdf")
    resp = run_pipeline(
        pdf_bytes=pdf_path.read_bytes(),
        filename=pdf_path.name,
        kb=session_kb,
        llm_client=groq,
        settings=Settings(llm_provider="groq", groq_api_key="gsk_test_vision_fallback", groq_model="qwen/qwen3.8-27b", cache_enabled=False),
    )

    assert len(seen_payloads) >= 2
    assert groq.supports_vision is False
    assert groq.used_ocr_fallback is True
    assert any("fell back to text and OCR only" in w for w in resp.warnings)
    assert len(resp.documents) == 1
    assert resp.documents[0].document_type == "invoice"
    assert any("fell back to text and OCR only" in w for w in resp.documents[0].warnings)
    assert any(
        isinstance(b["messages"][1]["content"], str) for b in seen_payloads
    )


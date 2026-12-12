"""Unit and integration tests for PDF ingestion and page triage."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest

from app.config import Settings
from app.ingest import IngestError, ingest_pdf, is_text_page
from app.models import PageMode


def _make_blank_pdf_bytes(num_pages: int, text_per_page: str = "") -> bytes:
    """Create an in-memory PDF with num_pages pages and optional text."""
    doc = pymupdf.open()
    try:
        for i in range(num_pages):
            page = doc.new_page(width=595, height=842)
            if text_per_page:
                page.insert_text((50, 72), f"{text_per_page} (page {i + 1})")
        return doc.tobytes()
    finally:
        doc.close()


def _make_image_only_pdf_bytes(text: str = "INVOICE NO INV-999 TOTAL 1200.00") -> bytes:
    """Create a 1-page image-only PDF by rendering text onto a NumPy canvas."""
    canvas = np.full((600, 900, 3), 255, dtype=np.uint8)
    cv2.putText(canvas, text, (40, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
    ok, enc = cv2.imencode(".png", canvas)
    assert ok
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=400)
        page.insert_image(page.rect, stream=enc.tobytes())
        return doc.tobytes()
    finally:
        doc.close()


def test_non_pdf_rejected_with_400() -> None:
    """Non-PDF uploads must be rejected with status_code 400."""
    with pytest.raises(IngestError) as exc_info:
        ingest_pdf(b"not a pdf file at all")
    assert exc_info.value.status_code == 400


def test_corrupt_pdf_rejected_with_400() -> None:
    """Bytes starting with %PDF but otherwise corrupt must raise 400."""
    with pytest.raises(IngestError) as exc_info:
        ingest_pdf(b"%PDF-1.7\nthis is corrupted garbage")
    assert exc_info.value.status_code == 400


def test_oversized_upload_rejected_with_413() -> None:
    """Payloads larger than max_upload_mb must raise status_code 413."""
    cfg = Settings(max_upload_mb=1)
    big_bytes = b"%PDF-1.4\n" + (b"0" * (1024 * 1024 + 100))
    with pytest.raises(IngestError) as exc_info:
        ingest_pdf(big_bytes, settings=cfg)
    assert exc_info.value.status_code == 413


def test_page_count_cap_rejected_with_400() -> None:
    """PDFs exceeding max_pages must be rejected with status_code 400."""
    cfg = Settings(max_pages=3)
    pdf_bytes = _make_blank_pdf_bytes(4, text_per_page="Sample invoice content for testing page cap.")
    with pytest.raises(IngestError) as exc_info:
        ingest_pdf(pdf_bytes, settings=cfg)
    assert exc_info.value.status_code == 400


def test_triage_text_vs_garbage_vs_image() -> None:
    """Garbage non-alphanumeric text layers must fall back to image mode."""
    ok_text, _ = is_text_page("Invoice No: INV-2026-001 Vendor: Acme Corp Total Amount: 5000.00", 50)
    assert ok_text is True

    short_text, _ = is_text_page("Short", 50)
    assert short_text is False

    garbage = "!@#$%^&*()_+=-[]{}|;':\",./<>? " * 5
    garbage_ok, _ = is_text_page(garbage, 50)
    assert garbage_ok is False


@pytest.mark.slow
def test_ingest_text_and_image_pages() -> None:
    """Clean digital PDFs stay in text mode while image-only PDFs run OCR."""
    clean_bytes = _make_blank_pdf_bytes(
        1,
        text_per_page="TAX INVOICE Invoice No: INV-101 Buyer: Alpha Traders Total: 2500.00",
    )
    text_pages = ingest_pdf(clean_bytes)
    assert len(text_pages) == 1
    assert text_pages[0].mode == PageMode.text
    assert "INV-101" in text_pages[0].text
    assert len(text_pages[0].words) > 0
    assert text_pages[0].image_png is None

    img_bytes = _make_image_only_pdf_bytes("INVOICE NO INV-999 TOTAL 1200")
    img_pages = ingest_pdf(img_bytes)
    assert len(img_pages) == 1
    assert img_pages[0].mode == PageMode.image
    assert img_pages[0].image_png is not None
    assert "INV" in img_pages[0].text.upper() or "1200" in img_pages[0].text


def test_ingest_sample_clean_pdf() -> None:
    """Clean sample PDF inv_clean_01.pdf must triage as text mode."""
    sample = Path("eval/dataset/pdfs/inv_clean_01.pdf")
    pages = ingest_pdf(sample.read_bytes())
    assert len(pages) == 1
    assert pages[0].mode == PageMode.text
    assert "TAX INVOICE" in pages[0].text


def test_column_ordered_text_separates_two_column_blocks() -> None:
    """Side-by-side 2-column blocks on a digital PDF read left column then right column."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    # Two-column block placed horizontally side-by-side at matching y coordinates
    page.insert_text((45, 120), "Customer:", fontsize=10)
    page.insert_text((310, 120), "Supplier:", fontsize=10)
    page.insert_text((45, 136), "Alpha Buyers Ltd", fontsize=10)
    page.insert_text((310, 136), "Omega Vendors Inc", fontsize=10)
    page.insert_text((45, 152), "10 West Street, NY", fontsize=10)
    page.insert_text((310, 152), "99 East Road, TX", fontsize=10)
    # Footer note to exceed min_text_chars=50 reliably
    page.insert_text((45, 220), "Payment Terms: Net 30 Days Invoice Total USD 500.00", fontsize=10)
    pdf_bytes = doc.tobytes()
    doc.close()

    pages = ingest_pdf(pdf_bytes)
    txt = pages[0].text
    idx_cust = txt.index("Customer:")
    idx_alpha = txt.index("Alpha Buyers Ltd")
    idx_supp = txt.index("Supplier:")
    idx_omega = txt.index("Omega Vendors Inc")
    assert idx_cust < idx_alpha < idx_supp < idx_omega



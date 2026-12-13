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


def test_column_ordering_preserves_multiline_table_rows_and_respects_flag() -> None:
    """Column ordering stops at table headers, keeps 2-line rows intact, and honors COLUMN_ORDERING."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    # Header parties side-by-side (spaced tightly)
    page.insert_text((45, 70), "Buyer:", fontsize=10)
    page.insert_text((310, 70), "Supplier:", fontsize=10)
    page.insert_text((45, 82), "Northwind Co", fontsize=10)
    page.insert_text((310, 82), "Contoso Supply", fontsize=10)
    page.insert_text((45, 94), "10 Oak Rd", fontsize=10)
    page.insert_text((310, 94), "20 Pine Ave", fontsize=10)

    # Table header with 3+ column header words
    page.insert_text((45, 140), "Item / Description", fontsize=9)
    page.insert_text((260, 140), "Quantity", fontsize=9)
    page.insert_text((350, 140), "Unit Price", fontsize=9)
    page.insert_text((480, 140), "Amount", fontsize=9)

    # Row 1 (two lines: description + right-aligned amount, then qty + unit price)
    page.insert_text((45, 162), "Widget Alpha", fontsize=9)
    page.insert_text((480, 162), "$200.00", fontsize=9)
    page.insert_text((55, 174), "Qty: 2  Unit Price: $100.00", fontsize=8.5)

    # Row 2 (two lines)
    page.insert_text((45, 194), "Widget Beta", fontsize=9)
    page.insert_text((480, 194), "$300.00", fontsize=9)
    page.insert_text((55, 206), "Qty: 3  Unit Price: $100.00", fontsize=8.5)
    pdf_bytes = doc.tobytes()
    doc.close()

    # With COLUMN_ORDERING=True: parties split cleanly, table rows stay interleaved in row order
    pages_on = ingest_pdf(pdf_bytes, settings=Settings(column_ordering=True))
    txt_on = pages_on[0].text
    assert txt_on.index("Northwind Co") < txt_on.index("10 Oak Rd") < txt_on.index("Supplier:")
    assert (
        txt_on.index("Widget Alpha")
        < txt_on.index("$200.00")
        < txt_on.index("Qty: 2")
        < txt_on.index("Widget Beta")
        < txt_on.index("$300.00")
        < txt_on.index("Qty: 3")
    )

    # With COLUMN_ORDERING=False: even header stays strictly row-major
    pages_off = ingest_pdf(pdf_bytes, settings=Settings(column_ordering=False))
    txt_off = pages_off[0].text
    assert txt_off.index("Buyer: Supplier:") < txt_off.index("Northwind Co Contoso Supply")


def test_column_ordering_preserves_right_aligned_two_line_money_column() -> None:
    """Two-line numbered items with right-aligned Amount [EUR] stay interleaved per row."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 60), "Supplier:", fontsize=9)
    page.insert_text((315, 60), "Buyer:", fontsize=9)
    page.insert_text((50, 74), "Redwood Supply GmbH", fontsize=9)
    page.insert_text((315, 74), "Bluebay Retail AG", fontsize=9)

    # Table header with right-aligned Amount [EUR]
    page.insert_text((50, 125), "# Product", fontsize=9)
    page.insert_text((275, 125), "Qty / Unit", fontsize=9)
    page.insert_text((485, 125), "Amount [EUR]", fontsize=9)

    rows = [
        ("1. Gear Pump Unit", "EUR 250.00", "101-22-3344   5 pcs", "EUR 50.00"),
        ("2. Check Valve Brass", "EUR 180.00", "204-55-8891   6 pcs", "EUR 30.00"),
        ("3. Pressure Gauge", "EUR 120.00", "309-11-4420   4 nos", "EUR 30.00"),
    ]
    y = 150
    for title, total_s, meta, unit_s in rows:
        page.insert_text((50, y), title, fontsize=9)
        page.insert_text((485, y), total_s, fontsize=9)
        y += 13
        page.insert_text((64, y), meta, fontsize=8.5)
        page.insert_text((485, y), unit_s, fontsize=8.5)
        y += 22

    pdf_bytes = doc.tobytes()
    doc.close()

    pages = ingest_pdf(pdf_bytes)
    txt = pages[0].text

    # Header buyer/supplier still separated vertically
    assert txt.index("Redwood Supply GmbH") < txt.index("Buyer:")
    # Every row keeps its own description, line total, code/qty, and unit price together
    assert (
        txt.index("1. Gear Pump Unit")
        < txt.index("EUR 250.00")
        < txt.index("101-22-3344")
        < txt.index("EUR 50.00")
        < txt.index("2. Check Valve Brass")
        < txt.index("EUR 180.00")
        < txt.index("204-55-8891")
        < txt.index("EUR 30.00")
        < txt.index("3. Pressure Gauge")
        < txt.index("EUR 120.00")
        < txt.index("309-11-4420")
    )




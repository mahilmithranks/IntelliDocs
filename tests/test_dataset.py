"""Phase 1 acceptance tests for the 12-document synthetic dataset."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path

import pymupdf


PDF_DIR = Path("eval/dataset/pdfs")
GT_DIR = Path("eval/dataset/ground_truth")

EXPECTED_FILES = [
    "inv_clean_01.pdf",
    "inv_clean_02.pdf",
    "po_clean_01.pdf",
    "grn_clean_01.pdf",
    "boe_clean_01.pdf",
    "mixed_clean_01.pdf",
    "inv_noisy_01.pdf",
    "po_noisy_01.pdf",
    "grn_noisy_01.pdf",
    "boe_noisy_01.pdf",
    "mixed_noisy_01.pdf",
    "inv_noisy_multipage_01.pdf",
]


def test_all_12_pdfs_and_ground_truth_exist() -> None:
    """Confirm all 12 expected PDFs and matching ground-truth JSONs exist."""
    for name in EXPECTED_FILES:
        pdf_path = PDF_DIR / name
        gt_path = GT_DIR / f"{Path(name).stem}.json"
        assert pdf_path.exists(), f"Missing PDF: {pdf_path}"
        assert gt_path.exists(), f"Missing ground truth: {gt_path}"


def test_ground_truth_schema_and_null_fields() -> None:
    """Validate Section 11.1 structure and presence of intentional null fields."""
    has_null_field = False
    for name in EXPECTED_FILES:
        gt_path = GT_DIR / f"{Path(name).stem}.json"
        data = json.loads(gt_path.read_text(encoding="utf-8"))
        assert data["file"] == name
        assert data["condition"] in {"clean", "noisy"}
        assert isinstance(data["documents"], list) and len(data["documents"]) >= 1

        for doc in data["documents"]:
            assert doc["document_type"] in {
                "invoice",
                "purchase_order",
                "grn",
                "bill_of_exchange",
            }
            assert isinstance(doc["pages"], list) and len(doc["pages"]) >= 1
            assert isinstance(doc["fields"], dict) and len(doc["fields"]) >= 1
            assert isinstance(doc["line_items"], list)
            if any(v is None for v in doc["fields"].values()):
                has_null_field = True

            if doc["document_type"] in {"invoice", "purchase_order"}:
                items_sum = sum(Decimal(it["amount"]) for it in doc["line_items"])
                assert abs(items_sum - Decimal(doc["fields"]["subtotal"])) <= Decimal("0.01")
            if doc["document_type"] == "grn":
                for it in doc["line_items"]:
                    rec = int(it["received_quantity"])
                    acc = int(it["accepted_quantity"])
                    rej = int(it["rejected_quantity"])
                    assert acc + rej == rec

    assert has_null_field, "Expected at least one intentionally absent (null) field"


def test_clean_has_text_and_noisy_is_image_only() -> None:
    """Verify clean PDFs have native text layers and noisy PDFs have empty text."""
    expected_page_counts = {
        "mixed_clean_01.pdf": 4,
        "mixed_noisy_01.pdf": 5,
        "inv_noisy_multipage_01.pdf": 2,
    }
    for name in EXPECTED_FILES:
        pdf_path = PDF_DIR / name
        doc = pymupdf.open(str(pdf_path))
        try:
            if name in expected_page_counts:
                assert doc.page_count == expected_page_counts[name]
            is_noisy = "noisy" in name
            for page in doc:
                text = page.get_text().strip()
                if is_noisy:
                    assert text == "", f"Noisy PDF {name} should have no text layer"
                else:
                    assert len(text) > 50, f"Clean PDF {name} should contain native text"
        finally:
            doc.close()

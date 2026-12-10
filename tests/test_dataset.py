"""Phase 1 acceptance tests for the 12-document synthetic dataset."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import warnings

import pymupdf

import scripts.generate_samples as gen_samples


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
    "inv_hybrid_multipage_01.pdf",
]


def test_all_12_pdfs_and_ground_truth_exist() -> None:
    """Confirm exactly 12 expected PDFs and 12 matching ground-truth JSONs exist."""
    pdf_files = sorted(p.name for p in PDF_DIR.glob("*.pdf"))
    gt_files = sorted(p.name for p in GT_DIR.glob("*.json"))
    assert len(pdf_files) == 12
    assert len(gt_files) == 12
    assert sorted(EXPECTED_FILES) == pdf_files
    for name in EXPECTED_FILES:
        assert (PDF_DIR / name).exists()
        assert (GT_DIR / f"{Path(name).stem}.json").exists()


def test_ground_truth_schema_discovered_and_null_fields() -> None:
    """Validate Section 11.1 structure, discovered_fields, arithmetic, and null fields."""
    has_null_field = False
    for name in EXPECTED_FILES:
        gt_path = GT_DIR / f"{Path(name).stem}.json"
        raw_bytes = gt_path.read_bytes()
        assert b"\r\n" not in raw_bytes, f"{gt_path} must use LF line endings"
        assert raw_bytes.endswith(b"\n") and not raw_bytes.endswith(b"\n\n")

        data = json.loads(raw_bytes.decode("utf-8"))
        assert data["file"] == name
        assert data["condition"] in {"clean", "noisy", "hybrid"}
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

            discovered = doc.get("discovered_fields")
            assert isinstance(discovered, dict) and 2 <= len(discovered) <= 4
            for dk, dv in discovered.items():
                assert dk not in doc["fields"], f"Discovered key {dk} overlaps schema"
                assert isinstance(dv, str) and len(dv.strip()) > 0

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


def test_field_pages_present_and_accurate_for_multipage() -> None:
    """Verify field_pages exists for every document and tracks multi-page positions."""
    for name in EXPECTED_FILES:
        gt_path = GT_DIR / f"{Path(name).stem}.json"
        data = json.loads(gt_path.read_text(encoding="utf-8"))
        for doc in data["documents"]:
            field_pages = doc.get("field_pages")
            assert isinstance(field_pages, dict)
            assert set(field_pages.keys()) == set(doc["fields"].keys())
            doc_pages = set(doc["pages"])
            for k, val in doc["fields"].items():
                if val is None:
                    assert field_pages[k] is None
                else:
                    assert field_pages[k] in doc_pages

            if len(doc["pages"]) > 1:
                used_pages = {p for p in field_pages.values() if p is not None}
                assert len(used_pages) > 1, f"Expected multi-page citations in {name}"
                if doc["document_type"] == "invoice":
                    assert field_pages["invoice_number"] == doc["pages"][0]
                    assert field_pages["total_amount"] == doc["pages"][1]
                elif doc["document_type"] == "purchase_order":
                    assert field_pages["po_number"] == doc["pages"][0]
                    assert field_pages["total_amount"] == doc["pages"][1]


def test_clean_hybrid_and_noisy_text_layers() -> None:
    """Verify clean has text, noisy has none, and hybrid has page 1 text / page 2 none."""
    expected_page_counts = {
        "mixed_clean_01.pdf": 4,
        "mixed_noisy_01.pdf": 5,
        "inv_hybrid_multipage_01.pdf": 2,
    }
    for name in EXPECTED_FILES:
        pdf_path = PDF_DIR / name
        doc = pymupdf.open(str(pdf_path))
        try:
            if name in expected_page_counts:
                assert doc.page_count == expected_page_counts[name]

            if name == "inv_hybrid_multipage_01.pdf":
                assert len(doc[0].get_text().strip()) > 50
                assert doc[1].get_text().strip() == ""
            elif "noisy" in name:
                for page in doc:
                    assert page.get_text().strip() == ""
            else:
                for page in doc:
                    assert len(page.get_text().strip()) > 50
        finally:
            doc.close()


def test_font_fallback_warns_without_crashing(monkeypatch: object) -> None:
    """If Segoe UI TTF is missing, _init_fonts falls back to Helvetica with a warning."""
    orig_exists = Path.exists

    def _fake_exists(self: Path) -> bool:
        if self.name in {"segoeui.ttf", "segoeuib.ttf"}:
            return False
        return orig_exists(self)

    monkeypatch.setattr(Path, "exists", _fake_exists)  # type: ignore[attr-defined]
    monkeypatch.setattr(gen_samples, "_FONT_WARNED", False)  # type: ignore[attr-defined]
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            gen_samples._init_fonts()
            assert gen_samples._FONT_REG == "Helvetica"
            assert gen_samples._FONT_BOLD == "Helvetica-Bold"
            assert any("Segoe UI" in str(w.message) for w in caught)
    finally:
        monkeypatch.undo()  # type: ignore[attr-defined]
        gen_samples._init_fonts()

"""Verify whether ground-truth header values appear in ingested/OCR page text."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

from app.ingest import ingest_pdf
from app.utils import Timer


PDF_DIR = Path("eval/dataset/pdfs")
GT_DIR = Path("eval/dataset/ground_truth")


def _norm_alnum(text: str) -> str:
    """Strip whitespace and punctuation and lowercase text for comparison."""
    return "".join(ch.lower() for ch in text if ch.isalnum())


def check_file(pdf_path: Path, gt_path: Path) -> Tuple[str, str, int, int, List[str]]:
    """Run ingest/preprocessing on one PDF and count matched non-null header fields."""
    gt = json.loads(gt_path.read_text(encoding="utf-8"))
    condition = str(gt.get("condition", "unknown"))
    pages = ingest_pdf(pdf_path.read_bytes(), debug=False, request_id=f"ocrchk_{pdf_path.stem}")
    page_norm: Dict[int, str] = {p.page_no: _norm_alnum(p.text) for p in pages}

    found = 0
    total = 0
    missed: List[str] = []

    for doc in gt["documents"]:
        field_pages = doc.get("field_pages", {})
        doc_text_fallback = "".join(page_norm.get(pno, "") for pno in doc["pages"])
        for field_name, val in doc["fields"].items():
            if val is None:
                continue
            total += 1
            needle = _norm_alnum(str(val))
            pno = field_pages.get(field_name)
            haystack = page_norm.get(pno, "") if isinstance(pno, int) else doc_text_fallback
            if needle and needle in haystack:
                found += 1
            else:
                missed.append(f"{doc['document_type']}.{field_name}={val}")

    return pdf_path.name, condition, found, total, missed


def main() -> None:
    """Run OCR ground-truth coverage check across all 12 sample PDFs."""
    pdf_paths = sorted(PDF_DIR.glob("*.pdf"))
    rows: List[Tuple[str, str, int, int, List[str]]] = []

    with Timer("ocr_check_all", request_id="ocr_check") as total_timer:
        for pdf_path in pdf_paths:
            gt_path = GT_DIR / f"{pdf_path.stem}.json"
            rows.append(check_file(pdf_path, gt_path))

    print("\nOCR / Ingest Header Value Ground-Truth Check (whitespace/case/punctuation removed)")
    print("-" * 76)
    print(f"{'File':<30} | {'Cond':<7} | {'Found':>5} | {'Total':>5} | {'Match %':>7}")
    print("-" * 76)

    clean_found = clean_total = 0
    noisy_found = noisy_total = 0
    hybrid_found = hybrid_total = 0

    for fname, cond, found, total, _missed in rows:
        pct = (100.0 * found / total) if total else 0.0
        print(f"{fname:<30} | {cond:<7} | {found:>5} | {total:>5} | {pct:>6.1f}%")
        if cond == "clean":
            clean_found += found
            clean_total += total
        elif cond == "noisy":
            noisy_found += found
            noisy_total += total
        else:
            hybrid_found += found
            hybrid_total += total

    print("-" * 76)
    clean_pct = (100.0 * clean_found / clean_total) if clean_total else 0.0
    noisy_pct = (100.0 * noisy_found / noisy_total) if noisy_total else 0.0
    hybrid_pct = (100.0 * hybrid_found / hybrid_total) if hybrid_total else 0.0
    nh_found = noisy_found + hybrid_found
    nh_total = noisy_total + hybrid_total
    nh_pct = (100.0 * nh_found / nh_total) if nh_total else 0.0

    print(f"Overall Clean  (6 files): {clean_found:>3} / {clean_total:<3} ({clean_pct:.1f}%)")
    print(f"Overall Noisy  (5 files): {noisy_found:>3} / {noisy_total:<3} ({noisy_pct:.1f}%)")
    print(f"Overall Hybrid (1 file) : {hybrid_found:>3} / {hybrid_total:<3} ({hybrid_pct:.1f}%)")
    print(f"Noisy + Hybrid (6 files): {nh_found:>3} / {nh_total:<3} ({nh_pct:.1f}%)")
    print(f"Elapsed: {total_timer.elapsed_ms / 1000.0:.1f}s")


if __name__ == "__main__":
    main()

"""Informal extraction demo comparing pipeline outputs against ground truth."""

from __future__ import annotations

import argparse
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from app.config import get_settings
from app.models import DocumentExtraction, ExtractionResponse
from app.pipeline import run_pipeline


GT_DIR = Path("eval/dataset/ground_truth")
PDF_DIR = Path("eval/dataset/pdfs")


def _try_parse_date(val: str) -> Optional[str]:
    """Parse common date formats into YYYY-MM-DD for informal comparison."""
    s = val.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _try_parse_amount(val: str) -> Optional[Decimal]:
    """Parse printed monetary amounts (including Indian lakh commas) into Decimal."""
    cleaned = re.sub(r"[₹$€£,\s]|INR|USD|EUR|GBP|Rs\.?", "", val, flags=re.IGNORECASE).strip()
    if not cleaned:
        return None
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _norm_bool(val: str) -> Optional[str]:
    """Normalize common boolean strings."""
    low = val.strip().lower()
    if low in {"true", "yes", "signed", "present", "1"}:
        return "true"
    if low in {"false", "no", "unsigned", "absent", "0"}:
        return "false"
    return None


def _norm_text(val: str) -> str:
    """Collapse whitespace and lowercase text for informal comparison."""
    return " ".join(val.strip().lower().split())


def _compare_values(field_name: str, extracted: Optional[str], gt: Optional[str]) -> str:
    """Return NULL-OK, MATCH, or DIFF for one extracted vs ground-truth field."""
    if gt is None and extracted is None:
        return "NULL-OK"
    if gt is None or extracted is None:
        return "DIFF"

    ext_s = str(extracted).strip()
    gt_s = str(gt).strip()
    if _norm_text(ext_s) == _norm_text(gt_s):
        return "MATCH"

    # Date comparison
    d_ext = _try_parse_date(ext_s)
    d_gt = _try_parse_date(gt_s)
    if d_ext is not None and d_gt is not None:
        return "MATCH" if d_ext == d_gt else "DIFF"

    # Boolean comparison
    b_ext = _norm_bool(ext_s)
    b_gt = _norm_bool(gt_s)
    if b_ext is not None and b_gt is not None:
        return "MATCH" if b_ext == b_gt else "DIFF"

    # Numeric/amount comparison
    if any(tok in field_name for tok in ("amount", "subtotal", "tax_total", "discount", "shipping", "price", "quantity")) or re.match(
        r"^[₹$€£\d,.\-\sINRUSD EUR]+$", ext_s
    ):
        a_ext = _try_parse_amount(ext_s)
        a_gt = _try_parse_amount(gt_s)
        if a_ext is not None and a_gt is not None:
            return "MATCH" if abs(a_ext - a_gt) <= Decimal("0.01") else "DIFF"

    # Currency symbols
    sym_map = {"₹": "INR", "RS": "INR", "RS.": "INR", "$": "USD", "€": "EUR", "£": "GBP"}
    if field_name == "currency":
        c_ext = sym_map.get(ext_s.upper(), ext_s.upper())
        c_gt = sym_map.get(gt_s.upper(), gt_s.upper())
        return "MATCH" if c_ext == c_gt else "DIFF"

    return "DIFF"


def _match_gt_doc(
    pred: DocumentExtraction, gt_docs: List[Dict[str, Any]], used_indices: set[int]
) -> Optional[Dict[str, Any]]:
    """Match a predicted document to the best ground-truth document by page overlap."""
    pred_pages = set(pred.pages)
    best_idx: Optional[int] = None
    best_overlap = 0
    for idx, gdoc in enumerate(gt_docs):
        if idx in used_indices:
            continue
        overlap = len(pred_pages & set(gdoc.get("pages", [])))
        if overlap > best_overlap:
            best_overlap = overlap
            best_idx = idx
    if best_idx is not None:
        used_indices.add(best_idx)
        return gt_docs[best_idx]
    return None


def inspect_extraction(pdf_path: Path) -> Dict[str, Any]:
    """Run the pipeline on pdf_path and print field/line/discovered comparisons vs GT."""
    if not pdf_path.exists():
        print(f"Error: file not found: {pdf_path}", file=sys.stderr)
        sys.exit(1)

    settings = get_settings()
    resp: ExtractionResponse = run_pipeline(
        pdf_path.read_bytes(), filename=pdf_path.name, settings=settings
    )

    gt_path = GT_DIR / f"{pdf_path.stem}.json"
    gt_docs: List[Dict[str, Any]] = []
    if gt_path.exists():
        gt_docs = json.loads(gt_path.read_text(encoding="utf-8")).get("documents", [])

    print(f"\n=== {pdf_path.name} (pages={resp.num_pages}, processing_ms={resp.processing_ms}, timings={resp.timings_ms}) ===")
    used_gt: set[int] = set()
    total_match = total_null_ok = total_diff = 0
    doc_summaries: List[Dict[str, Any]] = []

    for doc in resp.documents:
        gt_doc = _match_gt_doc(doc, gt_docs, used_gt)
        gt_fields: Dict[str, Any] = gt_doc.get("fields", {}) if gt_doc else {}
        gt_items: List[Dict[str, Any]] = gt_doc.get("line_items", []) if gt_doc else []
        gt_disc: Dict[str, str] = gt_doc.get("discovered_fields", {}) if gt_doc else {}

        print(
            f"\n-- Document #{doc.document_index}: predicted={doc.document_type} (conf={doc.type_confidence:.2f}, pages={doc.pages}) "
            f"| GT={gt_doc.get('document_type') if gt_doc else 'N/A'} (pages={gt_doc.get('pages') if gt_doc else 'N/A'}) --"
        )
        print(f"{'Field':<28} | {'Extracted':<32} | {'Ground Truth':<32} | {'Status'}")
        print("-" * 108)

        diffs: List[Tuple[str, Optional[str], Optional[str]]] = []
        all_keys = list(gt_fields.keys()) if gt_fields else list(doc.fields.keys())
        for k in all_keys:
            ext_f = doc.fields.get(k)
            ext_val = ext_f.value if ext_f else None
            gt_val = gt_fields.get(k) if gt_fields else None
            marker = _compare_values(k, ext_val, gt_val) if gt_fields else "N/A"
            if marker == "MATCH":
                total_match += 1
            elif marker == "NULL-OK":
                total_null_ok += 1
            elif marker == "DIFF":
                total_diff += 1
                diffs.append((k, ext_val, gt_val))

            ext_disp = ("null" if ext_val is None else str(ext_val).replace("\n", " "))[:32]
            gt_disp = ("null" if gt_val is None else str(gt_val).replace("\n", " "))[:32]
            print(f"{k:<28} | {ext_disp:<32} | {gt_disp:<32} | {marker}")

        ext_disc = {k: v.value for k, v in doc.discovered_fields.items()}
        print(f"Line items: extracted={len(doc.line_items)} vs GT={len(gt_items)}")
        print(f"Discovered extracted: {ext_disc}")
        print(f"Discovered planted  : {gt_disc}")

        doc_summaries.append(
            {
                "doc_index": doc.document_index,
                "doc_type": doc.document_type,
                "ext_items": len(doc.line_items),
                "gt_items": len(gt_items),
                "ext_disc_count": len(ext_disc),
                "gt_disc_count": len(gt_disc),
                "diffs": diffs,
            }
        )

    return {
        "file": pdf_path.name,
        "timings_ms": resp.timings_ms,
        "processing_ms": resp.processing_ms,
        "match": total_match,
        "null_ok": total_null_ok,
        "diff": total_diff,
        "docs": doc_summaries,
    }


def main() -> None:
    """Parse CLI arguments and run extraction comparison."""
    parser = argparse.ArgumentParser(description="Run extraction and compare against ground truth.")
    parser.add_argument("pdf", nargs="?", type=Path, help="Path to a PDF file.")
    parser.add_argument("--all", action="store_true", help="Run on all 12 sample PDFs.")
    args = parser.parse_args()

    targets = sorted(PDF_DIR.glob("*.pdf")) if args.all else ([args.pdf] if args.pdf else [])
    if not targets:
        parser.error("Provide a <pdf> path or pass --all.")

    summaries = [inspect_extraction(p) for p in targets]
    if len(summaries) > 1:
        print("\n=== OVERALL SUMMARY ===")
        print(f"{'File':<28} | {'Match':>5} | {'NullOK':>6} | {'Diff':>4} | {'Items (Ext/GT)':<14} | {'Disc (Ext/GT)':<13} | {'ms':>7}")
        print("-" * 96)
        for s in summaries:
            ext_it = sum(d["ext_items"] for d in s["docs"])
            gt_it = sum(d["gt_items"] for d in s["docs"])
            ext_dc = sum(d["ext_disc_count"] for d in s["docs"])
            gt_dc = sum(d["gt_disc_count"] for d in s["docs"])
            print(
                f"{s['file']:<28} | {s['match']:>5} | {s['null_ok']:>6} | {s['diff']:>4} | "
                f"{f'{ext_it}/{gt_it}':<14} | {f'{ext_dc}/{gt_dc}':<13} | {s['processing_ms']:>7}"
            )


if __name__ == "__main__":
    main()

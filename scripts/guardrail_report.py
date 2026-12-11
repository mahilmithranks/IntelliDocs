"""Real-model guardrail audit report across all 12 sample PDFs against ground truth.

Usage:
    python -m scripts.guardrail_report --all
    python -m scripts.guardrail_report eval/dataset/pdfs/po_clean_01.pdf
"""

from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from app.config import get_settings
from app.ingest import ingest_pdf
from app.models import DocumentExtraction, ExtractionResponse, FieldStatus
from app.pipeline import run_pipeline
from app.utils import (
    collapse_ws,
    format_normalized_amount,
    normalize_boolean,
    normalize_currency,
    parse_amount,
    parse_date_with_ambiguity,
    strip_ws,
)

GT_DIR = Path("eval/dataset/ground_truth")
PDF_DIR = Path("eval/dataset/pdfs")
DATE_FIELDS = {
    "invoice_date",
    "due_date",
    "po_date",
    "delivery_date",
    "grn_date",
    "issue_date",
    "maturity_date",
}


def _configure_utf8() -> None:
    """Ensure UTF-8 output on Windows consoles."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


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


def _norm_for_gt_compare(field_name: str, val: Optional[Any], is_gt: bool = False) -> Optional[str]:
    """Normalize extracted or ground-truth value into comparable canonical form."""
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None

    if field_name in DATE_FIELDS:
        iso, ok, amb = parse_date_with_ambiguity(s, None if not is_gt else True)
        if ok and not amb and iso:
            return iso
        return collapse_ws(s)

    if field_name == "currency":
        c = normalize_currency(s)
        return c if c is not None else s.upper()

    if field_name == "acceptor_signature_present":
        b = normalize_boolean(s)
        return b if b is not None else collapse_ws(s)

    if any(
        tok in field_name
        for tok in ("amount", "subtotal", "tax_total", "discount", "shipping", "price", "quantity")
    ):
        num = parse_amount(s)
        if num is not None:
            return format_normalized_amount(num)

    # Collapse whitespace + punctuation-spacing noise for prose/addresses
    return collapse_ws(re.sub(r"\s*,\s*", ", ", s))


def _values_equal_after_norm(
    field_name: str, candidate_norm: Optional[str], candidate_raw: Optional[str], gt_val: Optional[Any]
) -> bool:
    """Return True if candidate value matches ground truth after normalization."""
    gt_norm = _norm_for_gt_compare(field_name, gt_val, is_gt=True)
    ext_primary = _norm_for_gt_compare(field_name, candidate_norm if candidate_norm is not None else candidate_raw)
    if gt_norm is None and ext_primary is None:
        return True
    if gt_norm is None or ext_primary is None:
        return False
    if ext_primary == gt_norm:
        return True

    # Fallback numeric tolerance for decimals/amounts
    try:
        d1, d2 = Decimal(ext_primary), Decimal(gt_norm)
        if abs(d1 - d2) <= Decimal("0.02"):
            return True
    except (InvalidOperation, ValueError):
        pass

    return False


def _find_ocr_snippet(page_text: str, value: Optional[str]) -> str:
    """Return the first line or nearby snippet in page_text mentioning value."""
    if not page_text or not value:
        return "(no page text)"
    val_ws = strip_ws(value)
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    for i, ln in enumerate(lines):
        if val_ws and val_ws in strip_ws(ln):
            lo, hi = max(0, i - 1), min(len(lines), i + 2)
            return " | ".join(lines[lo:hi])[:140]
    return " | ".join(lines[:3])[:140]


def run_audit(pdf_paths: List[Path]) -> None:
    """Run real-model extraction + guardrails across pdf_paths and print the audit report."""
    settings = get_settings()
    if settings.mock_llm:
        print("WARNING: MOCK_LLM=true is active; real-model audit should run with MOCK_LLM=false.")

    false_rejections: List[Dict[str, Any]] = []
    uncaught_errors: List[Dict[str, Any]] = []
    date_matches = 0
    date_mismatches: List[Dict[str, Any]] = []
    ambiguous_date_warnings: List[Tuple[str, str]] = []
    skipped_label_fields: Dict[str, List[str]] = {}
    po_clean_diag: Optional[Dict[str, Any]] = None

    print("=== PER-DOCUMENT GUARDRAIL SUMMARY ===")
    for pdf_path in pdf_paths:
        pdf_bytes = pdf_path.read_bytes()
        resp: ExtractionResponse = run_pipeline(
            pdf_bytes=pdf_bytes, filename=pdf_path.name, settings=settings
        )
        pages = ingest_pdf(pdf_bytes, settings=settings)
        page_text_by_no = {p.page_no: p.text for p in pages}

        gt_path = GT_DIR / f"{pdf_path.stem}.json"
        gt_docs: List[Dict[str, Any]] = []
        if gt_path.exists():
            gt_docs = json.loads(gt_path.read_text(encoding="utf-8")).get("documents", [])

        print(
            f"\n[{pdf_path.name}] total={resp.processing_ms}ms "
            f"timings={resp.timings_ms}"
        )
        if resp.warnings:
            print(f"  Top warnings: {resp.warnings}")

        used_gt: set[int] = set()
        for doc in resp.documents:
            counts = {st.value: 0 for st in FieldStatus}
            for fld in doc.fields.values():
                counts[fld.status.value] = counts.get(fld.status.value, 0) + 1

            print(
                f"  Doc {doc.document_index} ({doc.document_type}, pages={doc.pages}, "
                f"type_conf={doc.type_confidence:.2f}): "
                f"ok={counts['ok']}, low_conf={counts['low_confidence']}, "
                f"missing={counts['missing']}, rejected={counts['rejected_ungrounded']} "
                f"| needs_review={doc.needs_review}"
            )
            print(f"    warnings: {doc.warnings}")
            for w in doc.warnings:
                if "ambiguous_date" in w:
                    ambiguous_date_warnings.append((pdf_path.name, w))

            if doc.validation.checks:
                chk_str = "; ".join(
                    f"{c.name}={c.passed} ({c.detail})" for c in doc.validation.checks
                )
                print(f"    checks:   {chk_str}")
            else:
                print("    checks:   (none)")

            gt_doc = _match_gt_doc(doc, gt_docs, used_gt)
            gt_fields: Dict[str, Any] = gt_doc.get("fields", {}) if gt_doc else {}

            # Track skipped label-consistency checks
            for fname, fld in doc.fields.items():
                if fld.value is not None and "label_consistent" not in fld.checks:
                    skipped_label_fields.setdefault(fname, []).append(
                        f"{pdf_path.name}#doc{doc.document_index}"
                    )

            # Collect po_clean_01 buyer/supplier diagnostic
            if pdf_path.name == "po_clean_01.pdf" and doc.document_index == 0:
                po_clean_diag = {
                    "page_text": page_text_by_no.get(1, ""),
                    "gt_buyer": gt_fields.get("buyer_name"),
                    "gt_supplier": gt_fields.get("supplier_name"),
                    "buyer": doc.fields.get("buyer_name"),
                    "supplier": doc.fields.get("supplier_name"),
                }

            if not gt_fields:
                continue

            rejected_map = {r.name: r for r in doc.rejected_fields}
            for fname, gt_val in gt_fields.items():
                fld = doc.fields.get(fname)
                if fld is None:
                    continue

                # (a) False rejections: rejected or grounding-driven low_confidence whose LLM value == GT
                if fld.status == FieldStatus.rejected_ungrounded:
                    rej = rejected_map.get(fname)
                    raw_val = rej.raw_llm_value if rej else None
                    if raw_val is not None and gt_val is not None and _values_equal_after_norm(
                        fname, None, raw_val, gt_val
                    ):
                        pg_txt = page_text_by_no.get(fld.page or doc.pages[0], "")
                        false_rejections.append(
                            {
                                "file": pdf_path.name,
                                "field": fname,
                                "status": fld.status.value,
                                "value": raw_val,
                                "snippet": _find_ocr_snippet(pg_txt, raw_val),
                                "value_score": fld.checks.get("value_score"),
                            }
                        )
                elif fld.status == FieldStatus.low_confidence:
                    vscore = fld.checks.get("value_score")
                    gscore = fld.checks.get("grounding")
                    is_grounding_low = (vscore is not None and vscore < 0.85) or (
                        gscore is not None and gscore < 0.75
                    )
                    if is_grounding_low and gt_val is not None and _values_equal_after_norm(
                        fname, fld.normalized_value, fld.value, gt_val
                    ):
                        pg_txt = page_text_by_no.get(fld.page or doc.pages[0], "")
                        false_rejections.append(
                            {
                                "file": pdf_path.name,
                                "field": fname,
                                "status": fld.status.value,
                                "value": fld.value,
                                "snippet": _find_ocr_snippet(pg_txt, fld.value),
                                "value_score": vscore,
                            }
                        )

                # (b) Uncaught errors: status == ok yet value differs from GT after normalization
                if fld.status == FieldStatus.ok:
                    if not _values_equal_after_norm(
                        fname, fld.normalized_value, fld.value, gt_val
                    ):
                        uncaught_errors.append(
                            {
                                "file": pdf_path.name,
                                "doc_type": doc.document_type,
                                "field": fname,
                                "extracted": fld.normalized_value if fld.normalized_value is not None else fld.value,
                                "expected": gt_val,
                                "confidence": fld.confidence,
                                "evidence": fld.evidence,
                            }
                        )

                # Date ISO audit for all non-null date fields
                if fname in DATE_FIELDS and gt_val is not None and fld.value is not None:
                    norm_str = str(fld.normalized_value) if fld.normalized_value is not None else ""
                    if norm_str == str(gt_val):
                        date_matches += 1
                    else:
                        date_mismatches.append(
                            {
                                "file": pdf_path.name,
                                "field": fname,
                                "raw": fld.value,
                                "normalized": fld.normalized_value,
                                "gt_iso": gt_val,
                                "ambiguous": bool(fld.checks.get("ambiguous_date")),
                            }
                        )

    print("\n=== (a) FALSE REJECTIONS (rejected/grounding-low but matched GT) ===")
    if not false_rejections:
        print("None (0 false rejections across all files).")
    else:
        for item in false_rejections:
            print(
                f"  - {item['file']} | {item['field']} ({item['status']}) | "
                f"val={item['value']!r} | value_score={item['value_score']} | ocr={item['snippet']!r}"
            )

    print("\n=== (b) UNCAUGHT ERRORS (status=ok but differed from GT after normalization) ===")
    if not uncaught_errors:
        print("None (0 uncaught errors across all files).")
    else:
        for item in uncaught_errors:
            ev_disp = repr(item["evidence"])
            print(
                f"  - {item['file']} ({item['doc_type']}) | {item['field']} | "
                f"extracted={item['extracted']!r} vs expected={item['expected']!r} | "
                f"conf={item['confidence']:.2f} | evidence={ev_disp}"
            )

    print("\n=== DATE NORMALIZATION & AMBIGUOUS_DATE AUDIT ===")
    print(f"Non-null date fields matching GT ISO exactly: {date_matches}")
    print(f"Non-null date fields NOT yet ISO == GT:      {len(date_mismatches)}")
    for dm in date_mismatches:
        print(
            f"  - {dm['file']} | {dm['field']}: raw={dm['raw']!r} -> norm={dm['normalized']!r} "
            f"(gt={dm['gt_iso']!r}, ambiguous={dm['ambiguous']})"
        )
    print(f"Total ambiguous_date warnings: {len(ambiguous_date_warnings)}")
    for fn, w in ambiguous_date_warnings:
        print(f"  - {fn}: {w}")

    print("\n=== FIELDS SKIPPING LABEL-CONSISTENCY CHECK (no ':' label prefix in evidence) ===")
    if not skipped_label_fields:
        print("None.")
    else:
        for fname in sorted(skipped_label_fields):
            refs = skipped_label_fields[fname]
            print(f"  - {fname} ({len(refs)} occurrence(s)): {', '.join(refs)}")

    if po_clean_diag is not None:
        print("\n=== PO_CLEAN_01 BUYER / SUPPLIER SWAP DIAGNOSTIC ===")
        print(f"GT buyer_name:    {po_clean_diag['gt_buyer']!r}")
        print(f"GT supplier_name: {po_clean_diag['gt_supplier']!r}")
        for role_key in ("buyer", "supplier"):
            fld = po_clean_diag[role_key]
            if fld is not None:
                print(
                    f"Extracted {role_key}_name: val={fld.value!r} | status={fld.status.value} | "
                    f"conf={fld.confidence:.2f} | checks={fld.checks} | evidence={fld.evidence!r}"
                )
        lines = po_clean_diag["page_text"].splitlines()
        party_lines = [
            ln
            for ln in lines
            if any(
                kw in ln
                for kw in ("Buyer:", "Supplier / Vendor:", "Bryant", "Williams", "Ship To:", "Bill To:")
            )
        ]
        print("Surrounding page text lines:")
        for ln in lines:
            if ln in party_lines or any(ch.isdigit() and ("Murray" in ln or "Valencia" in ln) for ch in ln):
                print(f"    {ln!r}")


def main() -> None:
    """Parse CLI arguments and run guardrail report."""
    _configure_utf8()
    parser = argparse.ArgumentParser(description="Audit Phase 6 guardrails against ground truth.")
    parser.add_argument("pdf", nargs="?", type=Path, help="Optional single PDF path.")
    parser.add_argument("--all", action="store_true", help="Run on all 12 PDFs in eval/dataset/pdfs.")
    args = parser.parse_args()

    targets = sorted(PDF_DIR.glob("*.pdf")) if args.all else ([args.pdf] if args.pdf else [])
    if not targets:
        parser.error("Provide a <pdf> path or pass --all.")
    run_audit(targets)


if __name__ == "__main__":
    main()

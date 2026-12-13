"""End-to-end evaluation harness for IntelliDocs (Phase 7, Section 11).

Usage:
    python -m eval.run_eval
    python -m eval.run_eval --dataset path/to/dataset --save-baseline
"""

from __future__ import annotations

import argparse
import csv
from decimal import Decimal
import json
from pathlib import Path
import re
from statistics import median
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from rapidfuzz import fuzz

from app.config import Settings, get_settings
from app.kb import SchemaKB, get_kb
from app.models import (
    DocumentExtraction,
    ExtractedField,
    ExtractedLineItem,
    ExtractionResponse,
    FieldSection,
    FieldStatus,
    ValueType,
)
from app.pipeline import run_pipeline
from app.utils import (
    collapse_ws,
    map_ocr_lookalikes,
    normalize_boolean,
    normalize_currency,
    parse_amount,
    parse_date_with_ambiguity,
)

DEFAULT_DATASET_DIR = Path("eval/dataset")
DEFAULT_RESULTS_DIR = Path("eval/results")
DEFAULT_REPORT_PATH = Path("docs/EVALUATION_REPORT.md")

GEN_START = "<!-- GENERATED_EVAL_TABLES_START -->"
GEN_END = "<!-- GENERATED_EVAL_TABLES_END -->"

ID_FIELD_NAMES = {
    "invoice_number",
    "po_number",
    "grn_number",
    "bill_number",
    "vendor_tax_id",
    "buyer_tax_id",
    "po_reference",
    "supplier_invoice_number",
    "delivery_note_number",
    "requisition_number",
    "vehicle_number",
    "drawn_under_reference",
    "incoterms",
    "item_code",
    "hsn_sac_code",
    "uom",
    "unit",
}

FUZZY_TEXT_FIELDS = {
    "vendor_name",
    "buyer_name",
    "supplier_name",
    "vendor_address",
    "buyer_address",
    "supplier_address",
    "bill_to",
    "ship_to",
    "drawer",
    "drawee",
    "payee",
    "received_by",
    "approved_by",
    "bank_details",
    "amount_words",
    "remarks",
    "endorsements",
    "description",
}


def _configure_utf8() -> None:
    """Configure UTF-8 console output on Windows."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _safe_div(num: float, den: float) -> Optional[float]:
    """Return rounded ratio or None when denominator is zero."""
    if den == 0:
        return None
    return round(num / den, 4)


def _norm_id(value: str) -> str:
    """Reduce IDs to casefolded alphanumerics with OCR look-alike normalization."""
    mapped = map_ocr_lookalikes(value).casefold()
    return re.sub(r"[^a-z0-9]", "", mapped)


def _norm_fuzzy_text(value: str) -> str:
    """Normalize names, addresses, and descriptions for fuzzy comparison."""
    s = collapse_ws(value)
    return re.sub(r"\s*,\s*", ", ", s)


def _parse_iso_date(value: Optional[Any]) -> Optional[str]:
    """Parse strict or unambiguous date string to YYYY-MM-DD, returning None if unresolved."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    iso, ok, amb = parse_date_with_ambiguity(s, None)
    if ok and not amb and iso and re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso):
        return iso
    return None


def compare_field_values(
    field_name: str,
    predicted_raw: Optional[Any],
    gt_raw: Optional[Any],
    value_type: Optional[ValueType] = None,
) -> bool:
    """Compare one predicted value against ground truth using Section 11.2 rules."""
    if gt_raw is None and predicted_raw is None:
        return True
    if gt_raw is None or predicted_raw is None:
        return False

    pred_s = str(predicted_raw).strip()
    gt_s = str(gt_raw).strip()
    if not pred_s and not gt_s:
        return True
    if not pred_s or not gt_s:
        return False

    # Infer effective type if caller did not supply a SchemaField
    vt = value_type
    if vt is None:
        if field_name.endswith("_date") or field_name in {"due_date", "maturity_date"}:
            vt = ValueType.date
        elif field_name == "currency":
            vt = ValueType.currency
        elif field_name == "acceptor_signature_present":
            vt = ValueType.boolean
        elif any(
            tok in field_name
            for tok in ("amount", "subtotal", "tax_total", "discount", "shipping", "price", "quantity", "qty")
        ):
            vt = ValueType.amount
        elif field_name == "tax_rate":
            vt = ValueType.percent

    if vt in {ValueType.amount, ValueType.decimal, ValueType.integer, ValueType.percent}:
        p_clean = pred_s.replace("%", "").strip() if vt == ValueType.percent else pred_s
        g_clean = gt_s.replace("%", "").strip() if vt == ValueType.percent else gt_s
        p_num = parse_amount(p_clean)
        g_num = parse_amount(g_clean)
        if p_num is None or g_num is None:
            return False
        diff = abs(Decimal(str(round(p_num, 4))) - Decimal(str(round(g_num, 4))))
        return diff <= Decimal("0.01")

    if vt == ValueType.date:
        p_date = _parse_iso_date(pred_s)
        g_date = _parse_iso_date(gt_s)
        if p_date is None or g_date is None:
            return False
        return p_date == g_date

    if vt == ValueType.currency:
        p_curr = normalize_currency(pred_s)
        g_curr = normalize_currency(gt_s)
        if p_curr and g_curr:
            return p_curr == g_curr
        return pred_s.casefold() == gt_s.casefold()

    if vt == ValueType.boolean:
        p_bool = normalize_boolean(pred_s)
        g_bool = normalize_boolean(gt_s)
        if p_bool and g_bool:
            return p_bool == g_bool
        return pred_s.casefold() == gt_s.casefold()

    if field_name in ID_FIELD_NAMES:
        return _norm_id(pred_s) == _norm_id(gt_s)

    if field_name in FUZZY_TEXT_FIELDS or vt == ValueType.text:
        return fuzz.ratio(_norm_fuzzy_text(pred_s), _norm_fuzzy_text(gt_s)) >= 90.0

    return collapse_ws(pred_s).casefold() == collapse_ws(gt_s).casefold()


def page_jaccard(pages_a: Sequence[int], pages_b: Sequence[int]) -> float:
    """Compute Jaccard similarity between two page index sequences."""
    sa, sb = set(pages_a), set(pages_b)
    if not sa and not sb:
        return 1.0
    union = sa | sb
    if not union:
        return 0.0
    return len(sa & sb) / len(union)


def match_documents_by_jaccard(
    pred_docs: Sequence[DocumentExtraction],
    gt_docs: Sequence[Dict[str, Any]],
    threshold: float = 0.5,
) -> Tuple[List[Tuple[int, int, float]], List[int], List[int]]:
    """Match predicted docs to GT docs one-to-one by maximum page-set Jaccard >= threshold."""
    candidates: List[Tuple[float, int, int]] = []
    for p_idx, pdoc in enumerate(pred_docs):
        for g_idx, gdoc in enumerate(gt_docs):
            j = page_jaccard(pdoc.pages, gdoc.get("pages", []))
            if j >= threshold:
                candidates.append((j, p_idx, g_idx))

    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    used_pred: Set[int] = set()
    used_gt: Set[int] = set()
    matches: List[Tuple[int, int, float]] = []

    for j, p_idx, g_idx in candidates:
        if p_idx not in used_pred and g_idx not in used_gt:
            used_pred.add(p_idx)
            used_gt.add(g_idx)
            matches.append((p_idx, g_idx, round(j, 4)))

    unmatched_pred = [i for i in range(len(pred_docs)) if i not in used_pred]
    unmatched_gt = [i for i in range(len(gt_docs)) if i not in used_gt]
    return matches, unmatched_pred, unmatched_gt


def _row_desc(cells: Dict[str, Any]) -> str:
    """Return string description from line-item cell dictionary."""
    val = cells.get("description")
    return str(val).strip() if val is not None else ""


def match_line_items(
    pred_items: Sequence[ExtractedLineItem],
    gt_items: Sequence[Dict[str, Any]],
    line_field_types: Optional[Dict[str, ValueType]] = None,
) -> Dict[str, Any]:
    """Match extracted line items to GT rows by fuzzy description + amount/received_qty."""
    pred_count = len(pred_items)
    gt_count = len(gt_items)
    line_field_types = line_field_types or {}

    pair_scores: List[Tuple[float, int, int]] = []
    for pi, pitem in enumerate(pred_items):
        p_desc = _norm_fuzzy_text(_row_desc(pitem.cells))
        p_amt = parse_amount(pitem.cells.get("amount"))
        p_rec = parse_amount(pitem.cells.get("received_quantity"))

        for gi, gitem in enumerate(gt_items):
            g_desc = _norm_fuzzy_text(_row_desc(gitem))
            desc_sim = fuzz.ratio(p_desc, g_desc) if (p_desc or g_desc) else 0.0
            if desc_sim < 75.0:
                continue

            g_amt = parse_amount(gitem.get("amount"))
            g_rec = parse_amount(gitem.get("received_quantity"))

            if g_amt is not None:
                if p_amt is None or abs(Decimal(str(round(p_amt, 4))) - Decimal(str(round(g_amt, 4)))) > Decimal("0.01"):
                    continue
            elif g_rec is not None:
                if p_rec is None or abs(Decimal(str(round(p_rec, 4))) - Decimal(str(round(g_rec, 4)))) > Decimal("0.01"):
                    continue

            pair_scores.append((desc_sim, pi, gi))

    pair_scores.sort(key=lambda t: (-t[0], t[1], t[2]))
    used_p: Set[int] = set()
    used_g: Set[int] = set()
    matched_pairs: List[Tuple[int, int]] = []
    for _sim, pi, gi in pair_scores:
        if pi not in used_p and gi not in used_g:
            used_p.add(pi)
            used_g.add(gi)
            matched_pairs.append((pi, gi))

    cell_total = 0
    cell_correct = 0
    for pi, gi in matched_pairs:
        p_cells = pred_items[pi].cells
        g_row = gt_items[gi]
        for cell_key, g_val in g_row.items():
            if g_val is None:
                continue
            cell_total += 1
            p_val = p_cells.get(cell_key)
            if compare_field_values(cell_key, p_val, g_val, line_field_types.get(cell_key)):
                cell_correct += 1

    return {
        "pred_count": pred_count,
        "gt_count": gt_count,
        "matched": len(matched_pairs),
        "fp": pred_count - len(matched_pairs),
        "fn": gt_count - len(matched_pairs),
        "cell_total": cell_total,
        "cell_correct": cell_correct,
    }


def _norm_key_for_discovery(key: str) -> str:
    """Normalize discovered field keys so e_way_bill_no / eway_bill_no match cleanly."""
    clean = re.sub(r"[^a-z0-9]+", "", key.casefold())
    if clean.endswith("no"):
        clean = clean[:-2] + "number"
    return clean


def match_discovered_fields(
    pred_discovered: Dict[str, ExtractedField],
    gt_discovered: Dict[str, Any],
) -> Dict[str, int]:
    """Compare extracted discovered_fields against planted GT discovered_fields."""
    if not gt_discovered and not pred_discovered:
        return {"pred_count": 0, "gt_count": 0, "tp": 0, "fp": 0, "fn": 0}

    gt_by_norm: Dict[str, Tuple[str, Any]] = {
        _norm_key_for_discovery(k): (k, v) for k, v in gt_discovered.items() if v is not None
    }
    matched_gt_keys: Set[str] = set()
    tp = 0
    fp = 0

    for pk, pfld in pred_discovered.items():
        if pfld.value is None:
            continue
        p_norm_key = _norm_key_for_discovery(pk)
        matched_key: Optional[str] = None
        if p_norm_key in gt_by_norm:
            matched_key = p_norm_key
        else:
            best_sim = 0.0
            for gk_norm in gt_by_norm:
                if gk_norm in matched_gt_keys:
                    continue
                sim = fuzz.ratio(p_norm_key, gk_norm)
                if sim >= 85.0 and sim > best_sim:
                    best_sim = sim
                    matched_key = gk_norm

        p_val = pfld.normalized_value if pfld.normalized_value is not None else pfld.value
        if matched_key is not None and matched_key not in matched_gt_keys:
            orig_gk, g_val = gt_by_norm[matched_key]
            matched_gt_keys.add(matched_key)
            if compare_field_values(orig_gk, p_val, g_val):
                tp += 1
            else:
                fp += 1
        else:
            fp += 1

    fn = len(gt_by_norm) - tp
    return {
        "pred_count": sum(1 for v in pred_discovered.values() if v.value is not None),
        "gt_count": len(gt_by_norm),
        "tp": tp,
        "fp": fp,
        "fn": max(0, fn),
    }


def _classify_warning(msg: str) -> str:
    """Group free-text warning strings into canonical counter categories."""
    low = msg.lower()
    if "line_items_rows_without_cells" in low:
        return "line_items_rows_without_cells"
    if "line_items_fragmented" in low:
        return "line_items_fragmented"
    if "line_item_row_inconsistent" in low:
        return "line_item_row_inconsistent"
    if "ambiguous_currency_symbol" in low:
        return "ambiguous_currency_symbol"
    if "ambiguous_date" in low:
        return "ambiguous_date"
    if "label_consistent=false" in low:
        return "label_inconsistent"
    if "duplicate_citation:" in low:
        return "duplicate_citation"
    if "page_corrected" in low:
        return "page_corrected"
    if "possible_prompt_injection" in low:
        return "possible_prompt_injection"
    if "rejected ungrounded" in low:
        return "rejected_ungrounded"
    if "arithmetic check failed" in low or "date order check failed" in low:
        return "arithmetic_or_date_check_failed"
    if "rotated" in low:
        return "page_rotated"
    if "deskewed" in low:
        return "page_deskewed"
    if "unknown" in low:
        return "unknown_document_type"
    return "other"


def _compute_prf(tp: int, fp: int, fn: int) -> Dict[str, Optional[float]]:
    """Return precision, recall, and F1 from TP/FP/FN counts."""
    prec = _safe_div(tp, tp + fp)
    rec = _safe_div(tp, tp + fn)
    f1: Optional[float] = None
    if prec is not None and rec is not None and (prec + rec) > 0:
        f1 = round(2 * prec * rec / (prec + rec), 4)
    elif prec == 0.0 and rec == 0.0:
        f1 = 0.0
    return {"precision": prec, "recall": rec, "f1": f1}


def evaluate_predictions(
    records: Sequence[Tuple[Path, Dict[str, Any], ExtractionResponse]],
    schema_types_by_doc: Optional[Dict[str, Dict[str, Dict[str, ValueType]]]] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Compute all Section 11.3 evaluation metrics and error CSV rows over pipeline runs."""
    schema_types_by_doc = schema_types_by_doc or {}

    # Counters
    doc_total = 0
    doc_type_correct = 0
    page_total = 0
    page_correct = 0
    split_total_pdfs = 0
    split_correct_pdfs = 0
    mixed_total_pdfs = 0
    mixed_split_correct_pdfs = 0

    confusion: Dict[str, Dict[str, int]] = {}

    overall_total_slots = 0
    overall_correct_slots = 0
    tp = fp = fn = 0
    gt_null_total = 0
    abstention_count = 0

    by_doc_type: Dict[str, Dict[str, int]] = {}
    by_field: Dict[str, Dict[str, int]] = {}
    by_condition: Dict[str, Dict[str, int]] = {}

    li_pred = li_gt = li_matched = li_fp = li_fn = li_cell_total = li_cell_correct = 0
    disc_pred = disc_gt = disc_tp = disc_fp = disc_fn = 0

    page_cite_total = 0
    page_cite_correct = 0

    rej_total = 0
    rej_raw_wrong = 0
    rej_raw_right = 0

    buckets: Dict[str, Dict[str, int]] = {
        "[0,0.5)": {"count": 0, "correct": 0},
        "[0.5,0.8)": {"count": 0, "correct": 0},
        "[0.8,1.0]": {"count": 0, "correct": 0},
    }
    ok_total_nonnull = 0
    wrong_nonnull_total = 0
    wrong_but_ok_count = 0

    flagged_review_total = 0
    flagged_review_true_err = 0
    docs_with_true_err = 0

    warning_counts: Dict[str, int] = {}
    total_warnings = 0

    latency_records: List[Dict[str, Any]] = []
    per_file_summary: List[Dict[str, Any]] = []
    errors_rows: List[Dict[str, Any]] = []

    def _inc(table: Dict[str, Dict[str, int]], key: str, slot_ok: bool, is_tp: bool, is_fp: bool, is_fn: bool) -> None:
        entry = table.setdefault(key, {"total": 0, "correct": 0, "tp": 0, "fp": 0, "fn": 0})
        entry["total"] += 1
        if slot_ok:
            entry["correct"] += 1
        if is_tp:
            entry["tp"] += 1
        if is_fp:
            entry["fp"] += 1
        if is_fn:
            entry["fn"] += 1

    for pdf_path, gt_payload, resp in records:
        fname = pdf_path.name
        condition = str(gt_payload.get("condition", "unknown"))
        gt_docs: List[Dict[str, Any]] = list(gt_payload.get("documents", []))

        # Page-level classification accuracy using debug votes when present
        gt_page_types: Dict[int, str] = {}
        for gd in gt_docs:
            for pno in gd.get("pages", []):
                gt_page_types[int(pno)] = str(gd.get("document_type", "unknown"))

        if resp.debug and resp.debug.classification_votes:
            for vote in resp.debug.classification_votes:
                if vote.page in gt_page_types:
                    page_total += 1
                    if vote.final_type == gt_page_types[vote.page]:
                        page_correct += 1
        else:
            # Derive page types from grouped DocumentExtraction pages if debug votes omitted
            pred_page_map: Dict[int, str] = {}
            for pdoc in resp.documents:
                for pno in pdoc.pages:
                    pred_page_map[int(pno)] = pdoc.document_type
            for pno, g_dt in gt_page_types.items():
                page_total += 1
                if pred_page_map.get(pno) == g_dt:
                    page_correct += 1

        # Document boundary / split accuracy
        split_total_pdfs += 1
        pred_splits = [sorted(set(d.pages)) for d in resp.documents]
        gt_splits = [sorted(set(gd.get("pages", []))) for gd in gt_docs]
        split_ok = pred_splits == gt_splits
        if split_ok:
            split_correct_pdfs += 1
        if len(gt_docs) > 1:
            mixed_total_pdfs += 1
            if split_ok:
                mixed_split_correct_pdfs += 1

        # Warning aggregation across doc warnings + prompt-injection top warnings
        seen_top_inj = [w for w in resp.warnings if "possible_prompt_injection" in w]
        for w in seen_top_inj:
            cat = _classify_warning(w)
            warning_counts[cat] = warning_counts.get(cat, 0) + 1
            total_warnings += 1
        for pdoc in resp.documents:
            for w in pdoc.warnings:
                cat = _classify_warning(w)
                warning_counts[cat] = warning_counts.get(cat, 0) + 1
                total_warnings += 1

        # Timing breakdown
        ocr_ms = resp.timings_ms.get("ingest", 0) + resp.timings_ms.get("preprocess", 0)
        classify_ms = resp.timings_ms.get("classify", 0)
        extract_ms = resp.timings_ms.get("extract", 0)
        guardrails_ms = resp.timings_ms.get("guardrails", 0)
        num_docs_in_pdf = max(1, len(gt_docs))
        num_pages_in_pdf = max(1, resp.num_pages)
        latency_records.append(
            {
                "file": fname,
                "condition": condition,
                "pages": num_pages_in_pdf,
                "docs": num_docs_in_pdf,
                "total_s": resp.processing_ms / 1000.0,
                "ocr_s": ocr_ms / 1000.0,
                "classify_s": classify_ms / 1000.0,
                "extract_s": extract_ms / 1000.0,
                "guardrails_s": guardrails_ms / 1000.0,
            }
        )

        # Document matching (Jaccard >= 0.5)
        matches, unmatched_pred_idxs, unmatched_gt_idxs = match_documents_by_jaccard(
            resp.documents, gt_docs, threshold=0.5
        )
        for _pi in unmatched_pred_idxs:
            pdoc = resp.documents[_pi]
            confusion.setdefault("none", {})[pdoc.document_type] = (
                confusion.get("none", {}).get(pdoc.document_type, 0) + 1
            )

        file_tp = file_fp = file_fn = file_slots = file_correct = 0

        for g_idx in unmatched_gt_idxs:
            gdoc = gt_docs[g_idx]
            g_dt = str(gdoc.get("document_type", "unknown"))
            doc_total += 1
            confusion.setdefault(g_dt, {})["missed"] = (
                confusion.get(g_dt, {}).get("missed", 0) + 1
            )
            g_fields = gdoc.get("fields", {})
            for field_name, g_val in g_fields.items():
                overall_total_slots += 1
                file_slots += 1
                if g_val is None:
                    gt_null_total += 1
                    abstention_count += 1
                    overall_correct_slots += 1
                    file_correct += 1
                    _inc(by_doc_type, g_dt, True, False, False, False)
                    _inc(by_field, field_name, True, False, False, False)
                    _inc(by_condition, condition, True, False, False, False)
                else:
                    fn += 1
                    file_fn += 1
                    _inc(by_doc_type, g_dt, False, False, False, True)
                    _inc(by_field, field_name, False, False, False, True)
                    _inc(by_condition, condition, False, False, False, True)
                    errors_rows.append(
                        {
                            "file": fname,
                            "doc_type": g_dt,
                            "field": field_name,
                            "expected": str(g_val),
                            "predicted": None,
                            "confidence": 0.0,
                            "status": "missing_doc",
                            "evidence": "",
                        }
                    )

        for p_idx, g_idx, _j in matches:
            pdoc = resp.documents[p_idx]
            gdoc = gt_docs[g_idx]
            g_dt = str(gdoc.get("document_type", "unknown"))
            p_dt = pdoc.document_type

            doc_total += 1
            if p_dt == g_dt:
                doc_type_correct += 1
            confusion.setdefault(g_dt, {})[p_dt] = confusion.get(g_dt, {}).get(p_dt, 0) + 1

            doc_schemas = schema_types_by_doc.get(g_dt, {})
            hdr_types = doc_schemas.get("header", {})
            line_types = doc_schemas.get("line_item", {})

            gt_fields: Dict[str, Any] = gdoc.get("fields", {})
            gt_field_pages: Dict[str, Optional[int]] = gdoc.get("field_pages", {})
            rejected_by_name = {r.name: r for r in pdoc.rejected_fields}

            doc_has_error = p_dt != g_dt

            for field_name, gt_val in gt_fields.items():
                overall_total_slots += 1
                file_slots += 1
                pfld = pdoc.fields.get(field_name)
                vtype = hdr_types.get(field_name)

                pred_is_present = pfld is not None and pfld.value is not None
                pred_val_cmp = (
                    (pfld.normalized_value if pfld.normalized_value is not None else pfld.value)
                    if pred_is_present and pfld is not None
                    else None
                )
                conf = pfld.confidence if pfld is not None else 0.0
                status_str = pfld.status.value if pfld is not None else "missing"
                evidence_str = pfld.evidence if (pfld is not None and pfld.evidence) else ""

                # Guardrail rejection accounting
                if status_str == FieldStatus.rejected_ungrounded.value or field_name in rejected_by_name:
                    rej = rejected_by_name.get(field_name)
                    if rej is not None:
                        rej_total += 1
                        if gt_val is None:
                            rej_raw_wrong += 1
                        else:
                            raw_ok = compare_field_values(field_name, rej.raw_llm_value, gt_val, vtype)
                            if raw_ok:
                                rej_raw_right += 1
                            else:
                                rej_raw_wrong += 1

                if gt_val is None:
                    gt_null_total += 1
                    if not pred_is_present:
                        abstention_count += 1
                        overall_correct_slots += 1
                        file_correct += 1
                        _inc(by_doc_type, g_dt, True, False, False, False)
                        _inc(by_field, field_name, True, False, False, False)
                        _inc(by_condition, condition, True, False, False, False)
                    else:
                        # Spurious hallucination on GT null
                        fp += 1
                        file_fp += 1
                        doc_has_error = True
                        wrong_nonnull_total += 1
                        if status_str == FieldStatus.ok.value:
                            ok_total_nonnull += 1
                            wrong_but_ok_count += 1
                        bkey = "[0,0.5)" if conf < 0.5 else ("[0.5,0.8)" if conf < 0.8 else "[0.8,1.0]")
                        buckets[bkey]["count"] += 1
                        _inc(by_doc_type, g_dt, False, False, True, False)
                        _inc(by_field, field_name, False, False, True, False)
                        _inc(by_condition, condition, False, False, True, False)
                        errors_rows.append(
                            {
                                "file": fname,
                                "doc_type": g_dt,
                                "field": field_name,
                                "expected": None,
                                "predicted": str(pred_val_cmp),
                                "confidence": conf,
                                "status": status_str,
                                "evidence": evidence_str,
                            }
                        )
                else:
                    # Non-null GT field
                    if not pred_is_present:
                        fn += 1
                        file_fn += 1
                        doc_has_error = True
                        _inc(by_doc_type, g_dt, False, False, False, True)
                        _inc(by_field, field_name, False, False, False, True)
                        _inc(by_condition, condition, False, False, False, True)
                        rej = rejected_by_name.get(field_name)
                        pred_disp = f"None (raw: {rej.raw_llm_value})" if rej else None
                        errors_rows.append(
                            {
                                "file": fname,
                                "doc_type": g_dt,
                                "field": field_name,
                                "expected": str(gt_val),
                                "predicted": pred_disp,
                                "confidence": conf,
                                "status": status_str,
                                "evidence": evidence_str,
                            }
                        )
                    else:
                        is_match = compare_field_values(field_name, pred_val_cmp, gt_val, vtype)
                        bkey = "[0,0.5)" if conf < 0.5 else ("[0.5,0.8)" if conf < 0.8 else "[0.8,1.0]")
                        buckets[bkey]["count"] += 1
                        if status_str == FieldStatus.ok.value:
                            ok_total_nonnull += 1

                        if is_match:
                            tp += 1
                            file_tp += 1
                            overall_correct_slots += 1
                            file_correct += 1
                            buckets[bkey]["correct"] += 1
                            _inc(by_doc_type, g_dt, True, True, False, False)
                            _inc(by_field, field_name, True, True, False, False)
                            _inc(by_condition, condition, True, True, False, False)

                            gt_pg = gt_field_pages.get(field_name)
                            if gt_pg is not None and pfld is not None:
                                page_cite_total += 1
                                if pfld.page == gt_pg:
                                    page_cite_correct += 1
                        else:
                            fp += 1
                            fn += 1
                            file_fp += 1
                            file_fn += 1
                            doc_has_error = True
                            wrong_nonnull_total += 1
                            if status_str == FieldStatus.ok.value:
                                wrong_but_ok_count += 1
                            _inc(by_doc_type, g_dt, False, False, True, True)
                            _inc(by_field, field_name, False, False, True, True)
                            _inc(by_condition, condition, False, False, True, True)
                            errors_rows.append(
                                {
                                    "file": fname,
                                    "doc_type": g_dt,
                                    "field": field_name,
                                    "expected": str(gt_val),
                                    "predicted": str(pred_val_cmp),
                                    "confidence": conf,
                                    "status": status_str,
                                    "evidence": evidence_str,
                                }
                            )

            # Also record rejected discovered fields if any
            for r in pdoc.rejected_fields:
                if r.name.startswith("discovered."):
                    rej_total += 1
                    rej_raw_wrong += 1

            # Line items
            gt_items = list(gdoc.get("line_items", []))
            li_stats = match_line_items(pdoc.line_items, gt_items, line_types)
            li_pred += li_stats["pred_count"]
            li_gt += li_stats["gt_count"]
            li_matched += li_stats["matched"]
            li_fp += li_stats["fp"]
            li_fn += li_stats["fn"]
            li_cell_total += li_stats["cell_total"]
            li_cell_correct += li_stats["cell_correct"]
            if li_stats["fp"] > 0 or li_stats["fn"] > 0 or li_stats["cell_correct"] < li_stats["cell_total"]:
                doc_has_error = True

            # Discovered fields
            gt_disc = gdoc.get("discovered_fields", {})
            d_stats = match_discovered_fields(pdoc.discovered_fields, gt_disc)
            disc_pred += d_stats["pred_count"]
            disc_gt += d_stats["gt_count"]
            disc_tp += d_stats["tp"]
            disc_fp += d_stats["fp"]
            disc_fn += d_stats["fn"]

            if doc_has_error:
                docs_with_true_err += 1
            if pdoc.needs_review:
                flagged_review_total += 1
                if doc_has_error:
                    flagged_review_true_err += 1

        file_prf = _compute_prf(file_tp, file_fp, file_fn)
        per_file_summary.append(
            {
                "file": fname,
                "condition": condition,
                "pages": resp.num_pages,
                "docs_gt": len(gt_docs),
                "docs_pred": len(resp.documents),
                "split_correct": split_ok,
                "field_accuracy": _safe_div(file_correct, file_slots),
                "precision": file_prf["precision"],
                "recall": file_prf["recall"],
                "f1": file_prf["f1"],
                "processing_s": round(resp.processing_ms / 1000.0, 4),
            }
        )

    # Aggregate breakdown dictionaries
    def _finalize_breakdown(raw: Dict[str, Dict[str, int]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k in sorted(raw):
            v = raw[k]
            prf = _compute_prf(v["tp"], v["fp"], v["fn"])
            out[k] = {
                "total_slots": v["total"],
                "correct_slots": v["correct"],
                "accuracy": _safe_div(v["correct"], v["total"]),
                "tp": v["tp"],
                "fp": v["fp"],
                "fn": v["fn"],
                **prf,
            }
        return out

    # Latency summaries
    def _latency_group(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        if not items:
            return {"files": 0}
        tot_s = sum(i["total_s"] for i in items)
        docs_n = sum(i["docs"] for i in items)
        pages_n = sum(i["pages"] for i in items)
        per_doc_vals = [i["total_s"] / i["docs"] for i in items]
        per_page_vals = [i["total_s"] / i["pages"] for i in items]
        return {
            "files": len(items),
            "docs": docs_n,
            "pages": pages_n,
            "mean_s_per_doc": round(tot_s / docs_n, 4),
            "median_s_per_doc": round(median(per_doc_vals), 4),
            "mean_s_per_page": round(tot_s / pages_n, 4),
            "median_s_per_page": round(median(per_page_vals), 4),
            "stage_mean_s_per_page": {
                "ocr_ingest_preprocess": round(sum(i["ocr_s"] for i in items) / pages_n, 4),
                "classify": round(sum(i["classify_s"] for i in items) / pages_n, 4),
                "extract": round(sum(i["extract_s"] for i in items) / pages_n, 4),
                "guardrails": round(sum(i["guardrails_s"] for i in items) / pages_n, 4),
            },
        }

    overall_prf = _compute_prf(tp, fp, fn)
    line_prf = _compute_prf(li_matched, li_fp, li_fn)
    disc_prf = _compute_prf(disc_tp, disc_fp, disc_fn)

    calibration_out: Dict[str, Any] = {}
    for bkey, bval in buckets.items():
        calibration_out[bkey] = {
            "count": bval["count"],
            "correct": bval["correct"],
            "accuracy": _safe_div(bval["correct"], bval["count"]),
        }

    results: Dict[str, Any] = {
        "classification_and_splitting": {
            "document_count_gt": doc_total,
            "document_type_correct": doc_type_correct,
            "document_type_accuracy": _safe_div(doc_type_correct, doc_total),
            "page_count_gt": page_total,
            "page_classification_correct": page_correct,
            "page_classification_accuracy": _safe_div(page_correct, page_total),
            "pdfs_total": split_total_pdfs,
            "document_split_correct": split_correct_pdfs,
            "document_split_accuracy": _safe_div(split_correct_pdfs, split_total_pdfs),
            "mixed_pdfs_total": mixed_total_pdfs,
            "mixed_split_correct": mixed_split_correct_pdfs,
            "mixed_split_accuracy": _safe_div(mixed_split_correct_pdfs, mixed_total_pdfs),
            "confusion_matrix": confusion,
        },
        "fields": {
            "overall_slots": overall_total_slots,
            "overall_correct_slots": overall_correct_slots,
            "accuracy_overall": _safe_div(overall_correct_slots, overall_total_slots),
            "tp": tp,
            "fp": fp,
            "fn": fn,
            **overall_prf,
            "gt_null_total": gt_null_total,
            "abstention_count": abstention_count,
            "abstention_accuracy": _safe_div(abstention_count, gt_null_total),
            "hallucination_count": gt_null_total - abstention_count,
            "hallucination_rate": _safe_div(gt_null_total - abstention_count, gt_null_total),
            "by_doc_type": _finalize_breakdown(by_doc_type),
            "by_condition": _finalize_breakdown(by_condition),
            "by_field": _finalize_breakdown(by_field),
        },
        "line_items": {
            "pred_rows": li_pred,
            "gt_rows": li_gt,
            "matched_rows": li_matched,
            "fp_rows": li_fp,
            "fn_rows": li_fn,
            **line_prf,
            "cell_total": li_cell_total,
            "cell_correct": li_cell_correct,
            "cell_accuracy": _safe_div(li_cell_correct, li_cell_total),
        },
        "discovery": {
            "pred_count": disc_pred,
            "gt_count": disc_gt,
            "tp": disc_tp,
            "fp": disc_fp,
            "fn": disc_fn,
            **disc_prf,
        },
        "page_citation": {
            "total_evaluated": page_cite_total,
            "correct": page_cite_correct,
            "accuracy": _safe_div(page_cite_correct, page_cite_total),
        },
        "guardrails_and_calibration": {
            "rejected_ungrounded_count": rej_total,
            "rejected_raw_wrong_count": rej_raw_wrong,
            "rejected_raw_right_count": rej_raw_right,
            "rejection_precision": _safe_div(rej_raw_wrong, rej_total),
            "confidence_buckets": calibration_out,
            "ok_nonnull_count": ok_total_nonnull,
            "wrong_nonnull_count": wrong_nonnull_total,
            "wrong_but_ok_count": wrong_but_ok_count,
            "wrong_share_within_ok": _safe_div(wrong_but_ok_count, ok_total_nonnull),
            "ok_share_within_wrong": _safe_div(wrong_but_ok_count, wrong_nonnull_total),
            "needs_review_flagged": flagged_review_total,
            "needs_review_true_errors": flagged_review_true_err,
            "docs_with_errors": docs_with_true_err,
            "needs_review_precision": _safe_div(flagged_review_true_err, flagged_review_total),
            "needs_review_recall": _safe_div(flagged_review_true_err, docs_with_true_err),
        },
        "warnings": {
            "total_warnings": total_warnings,
            "by_category": dict(sorted(warning_counts.items())),
        },
        "latency": {
            "overall": _latency_group(latency_records),
            "by_condition": {
                cond: _latency_group([r for r in latency_records if r["condition"] == cond])
                for cond in sorted({r["condition"] for r in latency_records})
            },
        },
        "per_file": per_file_summary,
    }

    return results, errors_rows


def _fmt_pct(val: Optional[float]) -> str:
    """Format a [0,1] metric as XX.XX% or N/A."""
    return "N/A" if val is None else f"{val * 100:.2f}%"


def _fmt_num(val: Optional[float], digits: int = 3) -> str:
    """Format a float or N/A cleanly."""
    return "N/A" if val is None else f"{val:.{digits}f}"


def render_markdown_tables(results: Dict[str, Any]) -> str:
    """Render Markdown summary tables from results dict."""
    cs = results["classification_and_splitting"]
    flds = results["fields"]
    li = results["line_items"]
    disc = results["discovery"]
    pg = results["page_citation"]
    gr = results["guardrails_and_calibration"]
    warns = results["warnings"]
    lat = results["latency"]

    lines: List[str] = [
        "### Headline Metrics",
        "",
        "| Metric | Value | Detail |",
        "|---|---|---|",
        f"| Document-type accuracy | {_fmt_pct(cs['document_type_accuracy'])} | {cs['document_type_correct']}/{cs['document_count_gt']} docs |",
        f"| Page classification accuracy | {_fmt_pct(cs['page_classification_accuracy'])} | {cs['page_classification_correct']}/{cs['page_count_gt']} pages |",
        f"| Document split accuracy (all / mixed) | {_fmt_pct(cs['document_split_accuracy'])} / {_fmt_pct(cs['mixed_split_accuracy'])} | {cs['document_split_correct']}/{cs['pdfs_total']} all; {cs['mixed_split_correct']}/{cs['mixed_pdfs_total']} mixed |",
        f"| Field accuracy (all slots incl. nulls) | {_fmt_pct(flds['accuracy_overall'])} | {flds['overall_correct_slots']}/{flds['overall_slots']} slots |",
        f"| Field Precision / Recall / F1 | {_fmt_pct(flds['precision'])} / {_fmt_pct(flds['recall'])} / {_fmt_pct(flds['f1'])} | TP={flds['tp']}, FP={flds['fp']}, FN={flds['fn']} |",
        f"| Abstention accuracy (GT null) | {_fmt_pct(flds['abstention_accuracy'])} | {flds['abstention_count']}/{flds['gt_null_total']} null fields |",
        f"| Hallucination rate (GT null) | {_fmt_pct(flds['hallucination_rate'])} | {flds['hallucination_count']}/{flds['gt_null_total']} null fields |",
        f"| Line-item row P / R / F1 | {_fmt_pct(li['precision'])} / {_fmt_pct(li['recall'])} / {_fmt_pct(li['f1'])} | {li['matched_rows']}/{li['gt_rows']} GT rows (pred {li['pred_rows']}) |",
        f"| Line-item cell accuracy | {_fmt_pct(li['cell_accuracy'])} | {li['cell_correct']}/{li['cell_total']} cells in matched rows |",
        f"| Discovery Precision / Recall / F1 | {_fmt_pct(disc['precision'])} / {_fmt_pct(disc['recall'])} / {_fmt_pct(disc['f1'])} | TP={disc['tp']}/{disc['gt_count']} planted (pred {disc['pred_count']}) |",
        f"| Page-citation accuracy | {_fmt_pct(pg['accuracy'])} | {pg['correct']}/{pg['total_evaluated']} correct non-null fields |",
        f"| Guardrail rejections (true catches) | {gr['rejected_ungrounded_count']} ({gr['rejected_raw_wrong_count']} raw wrong) | False rejections={gr['rejected_raw_right_count']} |",
        f"| Wrong values with `status=ok` | {gr['wrong_but_ok_count']} | {_fmt_pct(gr['wrong_share_within_ok'])} of `ok` ({gr['wrong_but_ok_count']}/{gr['ok_nonnull_count']}); {_fmt_pct(gr['ok_share_within_wrong'])} of wrong ({gr['wrong_but_ok_count']}/{gr['wrong_nonnull_count']}) |",
        f"| `needs_review` precision / recall | {_fmt_pct(gr['needs_review_precision'])} / {_fmt_pct(gr['needs_review_recall'])} | flagged={gr['needs_review_flagged']}, with_error={gr['docs_with_errors']} |",
        "",
        "### Breakdown by Document Type",
        "",
        "| Document Type | Slots | Accuracy | Precision | Recall | F1 |",
        "|---|---|---|---|---|---|",
    ]
    for dt, row in flds["by_doc_type"].items():
        lines.append(
            f"| `{dt}` | {row['correct_slots']}/{row['total_slots']} | {_fmt_pct(row['accuracy'])} | "
            f"{_fmt_pct(row['precision'])} | {_fmt_pct(row['recall'])} | {_fmt_pct(row['f1'])} |"
        )

    lines += [
        "",
        "### Breakdown by PDF Condition (Clean vs Noisy vs Hybrid)",
        "",
        "| Condition | Slots | Accuracy | Precision | Recall | F1 | Mean s/doc | Mean s/page | OCR s/page | Classify s/page | Extract s/page |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for cond, row in flds["by_condition"].items():
        lcond = lat["by_condition"].get(cond, {})
        st = lcond.get("stage_mean_s_per_page", {})
        lines.append(
            f"| `{cond}` | {row['correct_slots']}/{row['total_slots']} | {_fmt_pct(row['accuracy'])} | "
            f"{_fmt_pct(row['precision'])} | {_fmt_pct(row['recall'])} | {_fmt_pct(row['f1'])} | "
            f"{_fmt_num(lcond.get('mean_s_per_doc'))} | {_fmt_num(lcond.get('mean_s_per_page'))} | "
            f"{_fmt_num(st.get('ocr_ingest_preprocess'))} | {_fmt_num(st.get('classify'))} | {_fmt_num(st.get('extract'))} |"
        )

    ov_lat = lat["overall"]
    ov_st = ov_lat.get("stage_mean_s_per_page", {})
    lines += [
        f"| **overall** | {flds['overall_correct_slots']}/{flds['overall_slots']} | {_fmt_pct(flds['accuracy_overall'])} | "
        f"{_fmt_pct(flds['precision'])} | {_fmt_pct(flds['recall'])} | {_fmt_pct(flds['f1'])} | "
        f"{_fmt_num(ov_lat.get('mean_s_per_doc'))} (med {_fmt_num(ov_lat.get('median_s_per_doc'))}) | "
        f"{_fmt_num(ov_lat.get('mean_s_per_page'))} (med {_fmt_num(ov_lat.get('median_s_per_page'))}) | "
        f"{_fmt_num(ov_st.get('ocr_ingest_preprocess'))} | {_fmt_num(ov_st.get('classify'))} | {_fmt_num(ov_st.get('extract'))} |",
        "",
        "### Confidence Calibration Buckets",
        "",
        "| Confidence Bucket | Count | Correct | Accuracy |",
        "|---|---|---|---|",
    ]
    for bkey, bval in gr["confidence_buckets"].items():
        lines.append(
            f"| `{bkey}` | {bval['count']} | {bval['correct']} | {_fmt_pct(bval['accuracy'])} |"
        )

    lines += [
        "",
        "### Document-Type Confusion Matrix (Actual rows vs Predicted cols)",
        "",
    ]
    all_preds = sorted({p for row in cs["confusion_matrix"].values() for p in row})
    lines.append("| Actual \\\\ Predicted | " + " | ".join(f"`{p}`" for p in all_preds) + " |")
    lines.append("|---|" + "|".join("---" for _ in all_preds) + "|")
    for actual in sorted(cs["confusion_matrix"]):
        row_map = cs["confusion_matrix"][actual]
        cells = [str(row_map.get(p, 0)) for p in all_preds]
        lines.append(f"| `{actual}` | " + " | ".join(cells) + " |")

    lines += [
        "",
        "### Per-Field Accuracy",
        "",
        "| Field | Correct / Total | Accuracy | TP | FP | FN | F1 |",
        "|---|---|---|---|---|---|---|",
    ]
    for fname, row in flds["by_field"].items():
        lines.append(
            f"| `{fname}` | {row['correct_slots']}/{row['total_slots']} | {_fmt_pct(row['accuracy'])} | "
            f"{row['tp']} | {row['fp']} | {row['fn']} | {_fmt_pct(row['f1'])} |"
        )

    lines += [
        "",
        "### Per-File Summary & Warning Counts",
        "",
        "| File | Condition | Pages | Docs (Pred/GT) | Split OK | Field Acc | F1 | Time (s) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for pf in results["per_file"]:
        lines.append(
            f"| `{pf['file']}` | {pf['condition']} | {pf['pages']} | "
            f"{pf['docs_pred']}/{pf['docs_gt']} | {pf['split_correct']} | "
            f"{_fmt_pct(pf['field_accuracy'])} | {_fmt_pct(pf['f1'])} | {pf['processing_s']:.3f} |"
        )

    lines += [
        "",
        f"**Total warnings emitted:** {warns['total_warnings']}",
        "",
        "| Warning Category | Count |",
        "|---|---|",
    ]
    for cat, cnt in warns["by_category"].items():
        lines.append(f"| `{cat}` | {cnt} |")

    return "\n".join(lines)


def write_evaluation_report(report_path: Path, results: Dict[str, Any]) -> None:
    """Update the generated tables block in EVALUATION_REPORT.md while preserving prose."""
    tables_md = f"{GEN_START}\n{render_markdown_tables(results)}\n{GEN_END}"
    report_path.parent.mkdir(parents=True, exist_ok=True)

    if report_path.exists():
        existing = report_path.read_text(encoding="utf-8")
        if GEN_START in existing and GEN_END in existing:
            pre, rest = existing.split(GEN_START, 1)
            _mid, post = rest.split(GEN_END, 1)
            new_text = f"{pre}{tables_md}{post}"
            report_path.write_text(new_text.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
            return

    skeleton = (
        "# IntelliDocs Evaluation Report\n\n"
        f"{tables_md}\n\n"
        "## Failure Modes (from `eval/results/errors.csv`)\n\n"
        "_Pending failure-mode analysis._\n\n"
        "## Limitations\n\n"
        "_Pending limitations note._\n"
    )
    report_path.write_text(skeleton, encoding="utf-8", newline="\n")


def load_schema_type_lookup(kb: SchemaKB) -> Dict[str, Dict[str, Dict[str, ValueType]]]:
    """Build {doc_type: {'header': {name: ValueType}, 'line_item': {name: ValueType}}} from KB."""
    kb.ensure_loaded()
    lookup: Dict[str, Dict[str, Dict[str, ValueType]]] = {}
    for dt in kb.doc_types:
        schema = kb.get_schema(dt)
        if schema is None:
            continue
        hdr = {f.name: f.value_type for f in schema.fields if f.section == FieldSection.header}
        li = {f.name: f.value_type for f in schema.fields if f.section == FieldSection.line_item}
        lookup[dt] = {"header": hdr, "line_item": li}
    return lookup


def run_evaluation(
    dataset_dir: Path = DEFAULT_DATASET_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    report_path: Path = DEFAULT_REPORT_PATH,
    save_baseline: bool = False,
    settings: Optional[Settings] = None,
    kb: Optional[SchemaKB] = None,
    pipeline_fn: Callable[..., ExtractionResponse] = run_pipeline,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Run pipeline over dataset_dir, write JSON/CSV/Markdown outputs, and return metrics."""
    cfg = settings or get_settings()
    resolved_kb = kb or get_kb()
    resolved_kb.ensure_loaded()

    pdfs_dir = dataset_dir / "pdfs"
    gt_dir = dataset_dir / "ground_truth"
    if not pdfs_dir.exists() or not gt_dir.exists():
        raise FileNotFoundError(
            f"Expected 'pdfs/' and 'ground_truth/' under dataset directory: {dataset_dir}"
        )

    pdf_files = sorted(pdfs_dir.glob("*.pdf"))
    if not pdf_files:
        raise ValueError(f"No PDF files found in {pdfs_dir}")

    records: List[Tuple[Path, Dict[str, Any], ExtractionResponse]] = []
    for pdf_path in pdf_files:
        gt_path = gt_dir / f"{pdf_path.stem}.json"
        if not gt_path.exists():
            raise FileNotFoundError(f"Missing ground-truth file for {pdf_path.name}: {gt_path}")
        gt_payload = json.loads(gt_path.read_text(encoding="utf-8"))
        resp = pipeline_fn(
            pdf_bytes=pdf_path.read_bytes(),
            filename=pdf_path.name,
            debug=True,
            settings=cfg,
            kb=resolved_kb,
        )
        records.append((pdf_path, gt_payload, resp))

    schema_lookup = load_schema_type_lookup(resolved_kb)
    results, errors_rows = evaluate_predictions(records, schema_lookup)

    results_dir.mkdir(parents=True, exist_ok=True)
    results_json_path = results_dir / "results.json"
    results_json_path.write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    errors_csv_path = results_dir / "errors.csv"
    fieldnames = [
        "file",
        "doc_type",
        "field",
        "expected",
        "predicted",
        "confidence",
        "status",
        "evidence",
    ]
    with errors_csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in errors_rows:
            writer.writerow(row)

    write_evaluation_report(report_path, results)

    if save_baseline:
        baseline_json_path = results_dir / "baseline_results.json"
        baseline_json_path.write_text(
            json.dumps(results, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    return results, errors_rows


def main() -> None:
    """CLI entry point for python -m eval.run_eval."""
    _configure_utf8()
    parser = argparse.ArgumentParser(description="Run IntelliDocs end-to-end evaluation harness.")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET_DIR,
        help="Dataset root containing pdfs/ and ground_truth/ (default: eval/dataset).",
    )
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=DEFAULT_RESULTS_DIR,
        help="Output folder for results.json and errors.csv (default: eval/results).",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Output Markdown evaluation report (default: docs/EVALUATION_REPORT.md).",
    )
    parser.add_argument(
        "--save-baseline",
        action="store_true",
        help="Also save results.json to eval/results/baseline_results.json.",
    )
    args = parser.parse_args()

    cfg = get_settings()
    if cfg.mock_llm:
        print("WARNING: MOCK_LLM=true is set; results reflect offline mock rather than real Gemini.")

    results, errors_rows = run_evaluation(
        dataset_dir=args.dataset,
        results_dir=args.results_dir,
        report_path=args.report_path,
        save_baseline=args.save_baseline,
        settings=cfg,
    )

    cs = results["classification_and_splitting"]
    flds = results["fields"]
    li = results["line_items"]
    disc = results["discovery"]
    pg = results["page_citation"]
    gr = results["guardrails_and_calibration"]

    print("=== IntelliDocs Evaluation Complete ===")
    print(f"Dataset: {args.dataset} ({cs['pdfs_total']} PDFs, {cs['document_count_gt']} GT docs)")
    print(f"Doc Type Acc:    {_fmt_pct(cs['document_type_accuracy'])} ({cs['document_type_correct']}/{cs['document_count_gt']})")
    print(f"Page Class Acc:  {_fmt_pct(cs['page_classification_accuracy'])} ({cs['page_classification_correct']}/{cs['page_count_gt']})")
    print(f"Split Acc:       {_fmt_pct(cs['document_split_accuracy'])} (mixed: {_fmt_pct(cs['mixed_split_accuracy'])})")
    print(f"Field Acc / F1:  {_fmt_pct(flds['accuracy_overall'])} / {_fmt_pct(flds['f1'])} (P={_fmt_pct(flds['precision'])}, R={_fmt_pct(flds['recall'])})")
    print(f"Abstain / Halluc:{_fmt_pct(flds['abstention_accuracy'])} / {_fmt_pct(flds['hallucination_rate'])}")
    print(f"Line-Item F1:    {_fmt_pct(li['f1'])} | Cell Acc: {_fmt_pct(li['cell_accuracy'])}")
    print(f"Discovery P/R/F1:{_fmt_pct(disc['precision'])} / {_fmt_pct(disc['recall'])} / {_fmt_pct(disc['f1'])}")
    print(f"Page Cite Acc:   {_fmt_pct(pg['accuracy'])}")
    print(f"Wrong w/ ok:     {gr['wrong_but_ok_count']}/{gr['ok_nonnull_count']} ok | needs_review P={_fmt_pct(gr['needs_review_precision'])}")
    print(f"Errors written:  {len(errors_rows)} rows -> {args.results_dir / 'errors.csv'}")
    print(f"Results written: {args.results_dir / 'results.json'}")
    print(f"Report updated:  {args.report_path}")


if __name__ == "__main__":
    main()

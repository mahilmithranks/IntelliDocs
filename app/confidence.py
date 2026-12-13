"""Phase 6 confidence scoring, field status assignment, and review-flag logic."""

from __future__ import annotations

from typing import Dict, Optional, Sequence, Tuple

from app.config import Settings
from app.models import DocumentExtraction, ExtractedField, FieldStatus, ValidationCheck
from app.utils import collapse_ws

_BENIGN_SHARED_VALUE_PAIRS = {
    frozenset({"total_amount", "amount_due"}),
    frozenset({"buyer_address", "bill_to"}),
    frozenset({"buyer_address", "ship_to"}),
    frozenset({"bill_to", "ship_to"}),
}

_PARTY_NAME_FIELDS = frozenset({
    "vendor_name",
    "buyer_name",
    "supplier_name",
    "drawer",
    "drawee",
    "payee",
})

_PARTY_ADDRESS_FIELDS = frozenset({
    "vendor_address",
    "buyer_address",
    "supplier_address",
    "bill_to",
    "ship_to",
})


def _same_party_field_kind(k1: str, k2: str) -> bool:
    """Return True if both fields are party names or both are party addresses."""
    return (
        (k1 in _PARTY_NAME_FIELDS and k2 in _PARTY_NAME_FIELDS)
        or (k1 in _PARTY_ADDRESS_FIELDS and k2 in _PARTY_ADDRESS_FIELDS)
    )


def find_duplicate_evidence_or_bbox_pairs(
    fields: Dict[str, ExtractedField],
) -> list[Tuple[str, str, str]]:
    """Detect same-kind party fields citing the exact same evidence span or narrow bbox."""
    collisions: list[Tuple[str, str, str]] = []
    items = [
        (k, f)
        for k, f in sorted(fields.items())
        if f.value is not None and str(f.value).strip() != ""
    ]
    for i in range(len(items)):
        k1, f1 = items[i]
        v1 = collapse_ws(str(f1.value))
        ev1 = collapse_ws(f1.evidence or "")
        for j in range(i + 1, len(items)):
            k2, f2 = items[j]
            if not _same_party_field_kind(k1, k2):
                continue
            v2 = collapse_ws(str(f2.value))
            ev2 = collapse_ws(f2.evidence or "")
            if v1 == v2 and frozenset({k1, k2}) in _BENIGN_SHARED_VALUE_PAIRS:
                continue
            if f1.page != f2.page:
                continue
            same_ev = bool(ev1 and ev2 and len(ev1) >= 8 and ev1 == ev2)
            same_bbox = bool(
                f1.bbox is not None
                and f2.bbox is not None
                and f1.bbox == f2.bbox
                and (f1.bbox[2] - f1.bbox[0]) <= 0.45
            )
            if same_ev or (same_bbox and v1 != v2):
                kind = "evidence" if same_ev else "bbox"
                collisions.append((k1, k2, kind))
    return collisions


def clamp01(value: float) -> float:
    """Clamp a floating-point score to the closed [0.0, 1.0] interval."""
    return round(max(0.0, min(1.0, float(value))), 4)


def compute_field_confidence(
    llm_confidence: float,
    grounding: float,
    format_valid: Optional[bool],
    arithmetic_failed: bool = False,
    label_consistent: Optional[bool] = True,
    ambiguous_date: bool = False,
) -> float:
    """Compute field confidence per Section 8.3 plus guardrail penalties."""
    validation_score = 1.0 if (format_valid is None or format_valid) else 0.4
    score = (
        0.40 * clamp01(llm_confidence)
        + 0.40 * clamp01(grounding)
        + 0.20 * validation_score
    )
    if arithmetic_failed:
        score -= 0.15
    if label_consistent is False:
        score -= 0.30
    if ambiguous_date:
        score -= 0.08
    return clamp01(score)


def assign_field_status(
    value: Optional[str],
    confidence: float,
    settings: Settings,
    rejected: bool = False,
    label_consistent: Optional[bool] = True,
) -> FieldStatus:
    """Assign FieldStatus (ok, low_confidence, missing, rejected_ungrounded)."""
    if rejected:
        return FieldStatus.rejected_ungrounded
    if value is None or str(value).strip() == "":
        return FieldStatus.missing
    if label_consistent is False:
        return FieldStatus.low_confidence
    if confidence >= settings.conf_ok:
        return FieldStatus.ok
    return FieldStatus.low_confidence


def compute_needs_review(
    doc: DocumentExtraction,
    checks: Sequence[ValidationCheck],
    settings: Optional[Settings] = None,
) -> bool:
    """Determine document-level needs_review from Section 8.3 and general review triggers."""
    _ = settings
    if doc.document_type == "unknown" or doc.type_confidence < 0.6:
        return True
    if doc.missing_required_fields or doc.low_confidence_fields or doc.rejected_fields:
        return True
    if any(chk.passed is False for chk in checks):
        return True
    if any(
        chk.passed is None and "line items" in chk.detail.lower()
        for chk in checks
    ):
        return True
    if any(
        "line_items_rows_without_cells:" in w
        or "line_item_row_inconsistent:" in w
        or "line_items_fragmented:" in w
        or "ambiguous_date" in w
        or "duplicate_citation:" in w
        for w in doc.warnings
    ):
        return True
    if any(li.checks.get("row_cell_misaligned") is True for li in doc.line_items):
        return True
    if any(f.checks.get("ambiguous_date") is True for f in doc.fields.values()):
        return True
    if find_duplicate_evidence_or_bbox_pairs(doc.fields):
        return True
    return False

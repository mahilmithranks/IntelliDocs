"""Tests for Phase 6 confidence scoring, status assignment, and review flags."""

from __future__ import annotations

import pytest

from app.confidence import (
    assign_field_status,
    compute_field_confidence,
    compute_needs_review,
    find_duplicate_evidence_or_bbox_pairs,
)
from app.config import Settings
from app.models import (
    DocumentExtraction,
    ExtractedField,
    FieldStatus,
    RejectedField,
    ValidationCheck,
)


def test_confidence_formula_and_penalties() -> None:
    """Confidence follows 0.4*llm + 0.4*grounding + 0.2*validation with exact penalties."""
    # Clean high scores
    sc_ok = compute_field_confidence(
        llm_confidence=0.95, grounding=1.0, format_valid=True
    )
    assert sc_ok == pytest.approx(0.98, abs=1e-4)

    # Invalid format drops validation_score from 1.0 to 0.4 (delta = -0.12)
    sc_bad_fmt = compute_field_confidence(
        llm_confidence=0.95, grounding=1.0, format_valid=False
    )
    assert sc_bad_fmt == pytest.approx(0.86, abs=1e-4)

    # Arithmetic failure subtracts 0.15
    sc_arith = compute_field_confidence(
        llm_confidence=0.95, grounding=1.0, format_valid=True, arithmetic_failed=True
    )
    assert sc_arith == pytest.approx(0.83, abs=1e-4)

    # Label inconsistency subtracts 0.30
    sc_label = compute_field_confidence(
        llm_confidence=0.95, grounding=1.0, format_valid=True, label_consistent=False
    )
    assert sc_label == pytest.approx(0.68, abs=1e-4)

    # Ambiguous date lowers confidence slightly (-0.08)
    sc_amb = compute_field_confidence(
        llm_confidence=0.95, grounding=1.0, format_valid=True, ambiguous_date=True
    )
    assert sc_amb == pytest.approx(0.90, abs=1e-4)

    # Clamped at [0.0, 1.0]
    assert (
        compute_field_confidence(
            llm_confidence=0.0,
            grounding=0.0,
            format_valid=False,
            arithmetic_failed=True,
            label_consistent=False,
        )
        == 0.0
    )


def test_assign_field_status_all_states() -> None:
    """Field status transitions cover ok, low_confidence, missing, and rejected_ungrounded."""
    cfg = Settings(conf_ok=0.80, conf_low=0.50)

    assert assign_field_status("INV-1", 0.90, cfg) == FieldStatus.ok
    assert assign_field_status("INV-1", 0.79, cfg) == FieldStatus.low_confidence
    assert assign_field_status("INV-1", 0.20, cfg) == FieldStatus.low_confidence
    assert assign_field_status(None, 0.90, cfg) == FieldStatus.missing
    assert assign_field_status("  ", 0.90, cfg) == FieldStatus.missing
    assert assign_field_status("FAKE", 0.0, cfg, rejected=True) == FieldStatus.rejected_ungrounded
    assert (
        assign_field_status("Supplier Co", 0.95, cfg, label_consistent=False)
        == FieldStatus.low_confidence
    )


def test_compute_needs_review_conditions() -> None:
    """Document needs_review triggers on missing req, low conf, rejected, failed check, or low type conf."""
    cfg = Settings()
    base = DocumentExtraction(
        document_index=0,
        document_type="invoice",
        type_confidence=0.92,
        pages=[1],
    )
    assert compute_needs_review(base, [ValidationCheck(name="t", passed=True)], cfg) is False

    # Type confidence < 0.6
    low_type = base.model_copy(update={"type_confidence": 0.55})
    assert compute_needs_review(low_type, [], cfg) is True

    # Missing required field
    miss_req = base.model_copy(update={"missing_required_fields": ["invoice_number"]})
    assert compute_needs_review(miss_req, [], cfg) is True

    # Low confidence field
    low_fld = base.model_copy(update={"low_confidence_fields": ["buyer_name"]})
    assert compute_needs_review(low_fld, [], cfg) is True

    # Rejected field
    rej_fld = base.model_copy(
        update={
            "rejected_fields": [
                RejectedField(name="total_amount", raw_llm_value="999", reason="ungrounded")
            ]
        }
    )
    assert compute_needs_review(rej_fld, [], cfg) is True

    # Failed arithmetic check triggers review; passed=None does not fail by itself
    assert compute_needs_review(base, [ValidationCheck(name="c", passed=False)], cfg) is True
    assert compute_needs_review(base, [ValidationCheck(name="c", passed=None)], cfg) is False

    # Step 3 review triggers
    # 1. Rows dropped for empty cells
    dropped_doc = base.model_copy(update={"warnings": ["line_items_rows_without_cells: 2"]})
    assert compute_needs_review(dropped_doc, [], cfg) is True

    # 2. Arithmetic check null because line items are missing
    missing_li_chk = ValidationCheck(
        name="line_items_sum_matches_subtotal",
        passed=None,
        detail="Line items missing; cannot compare sum.",
    )
    assert compute_needs_review(base, [missing_li_chk], cfg) is True

    # 3. Ambiguous date warning / check flag
    amb_doc = base.model_copy(
        update={
            "fields": {
                "invoice_date": ExtractedField(
                    value="07/01/2026",
                    normalized_value="07/01/2026",
                    confidence=0.92,
                    status=FieldStatus.ok,
                    page=1,
                    evidence="Date: 07/01/2026",
                    checks={"ambiguous_date": True},
                )
            }
        }
    )
    assert compute_needs_review(amb_doc, [], cfg) is True

    # 4. Duplicate citation / swap signature (different values sharing exact evidence/bbox)
    dup_doc = base.model_copy(
        update={
            "fields": {
                "buyer_name": ExtractedField(
                    value="Alpha Ltd",
                    confidence=0.95,
                    status=FieldStatus.ok,
                    page=1,
                    evidence="Buyer: Alpha Ltd / Supplier: Omega Inc",
                    bbox=[0.1, 0.2, 0.4, 0.25],
                ),
                "supplier_name": ExtractedField(
                    value="Omega Inc",
                    confidence=0.95,
                    status=FieldStatus.ok,
                    page=1,
                    evidence="Buyer: Alpha Ltd / Supplier: Omega Inc",
                    bbox=[0.1, 0.2, 0.4, 0.25],
                ),
            }
        }
    )
    assert compute_needs_review(dup_doc, [], cfg) is True


def test_duplicate_citation_restricted_to_same_party_kind() -> None:
    """duplicate_citation triggers for same-kind party fields, not unrelated pairs like amount_due+currency."""
    cfg = Settings()
    base = DocumentExtraction(
        document_index=0,
        document_type="invoice",
        type_confidence=0.92,
        pages=[1],
    )

    # Different-kind fields sharing one span/bbox ("$93.50") must NOT trigger duplicate_citation
    shared_money_doc = base.model_copy(
        update={
            "fields": {
                "amount_due": ExtractedField(
                    value="$93.50",
                    normalized_value="93.50",
                    confidence=0.96,
                    status=FieldStatus.ok,
                    page=1,
                    evidence="Total Due: $93.50",
                    bbox=[0.7, 0.8, 0.85, 0.82],
                ),
                "currency": ExtractedField(
                    value="$",
                    normalized_value="USD",
                    confidence=0.95,
                    status=FieldStatus.ok,
                    page=1,
                    evidence="Total Due: $93.50",
                    bbox=[0.7, 0.8, 0.85, 0.82],
                ),
            }
        }
    )
    assert find_duplicate_evidence_or_bbox_pairs(shared_money_doc.fields) == []
    assert compute_needs_review(shared_money_doc, [], cfg) is False

    # Same-kind party addresses with distinct values sharing evidence/bbox MUST trigger
    addr_swap_doc = base.model_copy(
        update={
            "fields": {
                "buyer_address": ExtractedField(
                    value="12 Buyer Rd",
                    confidence=0.95,
                    status=FieldStatus.ok,
                    page=1,
                    evidence="12 Buyer Rd / 99 Vendor Ave",
                    bbox=[0.1, 0.25, 0.4, 0.30],
                ),
                "vendor_address": ExtractedField(
                    value="99 Vendor Ave",
                    confidence=0.95,
                    status=FieldStatus.ok,
                    page=1,
                    evidence="12 Buyer Rd / 99 Vendor Ave",
                    bbox=[0.1, 0.25, 0.4, 0.30],
                ),
            }
        }
    )
    pairs = find_duplicate_evidence_or_bbox_pairs(addr_swap_doc.fields)
    assert len(pairs) == 1
    assert compute_needs_review(addr_swap_doc, [], cfg) is True



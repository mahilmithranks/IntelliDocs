"""Phase 6 confidence scoring, field status assignment, and review-flag logic."""

from __future__ import annotations

from typing import Optional, Sequence

from app.config import Settings
from app.models import DocumentExtraction, FieldStatus, ValidationCheck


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
    """Determine document-level needs_review per Section 8.3."""
    _ = settings
    if doc.document_type == "unknown" or doc.type_confidence < 0.6:
        return True
    if doc.missing_required_fields or doc.low_confidence_fields or doc.rejected_fields:
        return True
    if any(chk.passed is False for chk in checks):
        return True
    return False

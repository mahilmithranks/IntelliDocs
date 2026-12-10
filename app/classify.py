"""Three-signal document page classifier (LLM + keywords + Chroma profiles) and grouper."""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional, Sequence

from app.config import Settings, get_settings
from app.kb import SchemaKB, get_kb
from app.llm import LLMClient, get_llm_client
from app.models import (
    ClassificationResult,
    DocumentGroup,
    DocumentSchema,
    PageClassification,
    PageClassificationVotes,
    PageData,
)
from app.prompts import CLASSIFICATION_SYSTEM_PROMPT, build_classification_parts

logger = logging.getLogger("intellidocs.classify")

KNOWN_DOC_TYPES = ("bill_of_exchange", "grn", "invoice", "purchase_order")
UNKNOWN_THRESHOLD = 0.40


def compute_keyword_scores(
    text: str,
    schemas: Dict[str, DocumentSchema],
) -> Dict[str, float]:
    """Compute normalized [0, 1] keyword match scores per document type from schemas."""
    clean_text = " ".join(text.lower().split())
    compact_text = re.sub(r"[^a-z0-9]", "", text.lower())
    scores: Dict[str, float] = {}

    for doc_type in sorted(schemas.keys()):
        schema = schemas[doc_type]
        matched_weight = 0.0
        for kw, weight in schema.classification_keywords:
            kw_clean = " ".join(kw.lower().split())
            kw_compact = re.sub(r"[^a-z0-9]", "", kw_clean)
            if kw_clean in clean_text or (len(kw_compact) >= 4 and kw_compact in compact_text):
                matched_weight += float(weight)
        scores[doc_type] = round(min(1.0, matched_weight / 7.0), 4)

    return scores


def group_classified_pages(
    pages: Sequence[PageData],
    votes: Sequence[PageClassificationVotes],
) -> List[DocumentGroup]:
    """Group consecutive classified pages into logical DocumentGroup entries."""
    groups: List[DocumentGroup] = []
    cur_pages: List[PageData] = []
    cur_votes: List[PageClassificationVotes] = []
    cur_type: Optional[str] = None

    def _flush() -> None:
        if not cur_pages or cur_type is None:
            return
        mean_conf = round(
            sum(v.type_confidence for v in cur_votes) / float(len(cur_votes)), 4
        )
        groups.append(
            DocumentGroup(
                doc_index=len(groups),
                doc_type=cur_type,
                type_confidence=mean_conf,
                pages=list(cur_pages),
                votes=list(cur_votes),
            )
        )

    for page, vote in zip(pages, votes):
        starts_new = False
        if cur_type is None:
            starts_new = True
        elif vote.final_type != cur_type:
            starts_new = True
        elif vote.starts_new_document and vote.final_type != "unknown":
            starts_new = True

        if starts_new and cur_pages:
            _flush()
            cur_pages = []
            cur_votes = []

        cur_type = vote.final_type
        cur_pages.append(page)
        cur_votes.append(vote)

    _flush()
    return groups


def classify_pages(
    pages: Sequence[PageData],
    kb: Optional[SchemaKB] = None,
    llm_client: Optional[LLMClient] = None,
    settings: Optional[Settings] = None,
) -> List[DocumentGroup]:
    """Classify every page using LLM + keywords + Chroma profiles and group into documents."""
    if not pages:
        return []

    cfg = settings or get_settings()
    resolved_kb = kb or get_kb()
    resolved_kb.ensure_loaded()
    resolved_llm = llm_client or get_llm_client(cfg)

    schemas = {
        dt: resolved_kb.get_schema(dt)
        for dt in resolved_kb.doc_types
        if resolved_kb.get_schema(dt) is not None
    }
    doc_types = sorted(schemas.keys()) or list(KNOWN_DOC_TYPES)

    # Signal 1: Single multimodal LLM call for all pages
    parts = build_classification_parts(pages, classify_dpi=cfg.classify_dpi)
    llm_result = resolved_llm.generate_structured(
        system=CLASSIFICATION_SYSTEM_PROMPT,
        parts=parts,
        response_model=ClassificationResult,
    )
    llm_by_page: Dict[int, PageClassification] = {p.page: p for p in llm_result.pages}

    votes: List[PageClassificationVotes] = []
    for page in pages:
        llm_pred = llm_by_page.get(page.page_no)
        llm_type = llm_pred.doc_type.value if llm_pred else "other"
        llm_conf = max(0.0, min(1.0, float(llm_pred.confidence))) if llm_pred else 0.0
        starts_new = llm_pred.starts_new_document if llm_pred else True
        reason = llm_pred.reason if llm_pred else "No LLM prediction returned for page."

        llm_scores: Dict[str, float] = {dt: 0.0 for dt in doc_types}
        if llm_type in llm_scores:
            llm_scores[llm_type] = llm_conf

        # Signal 2: Weighted keyword score
        kw_scores = compute_keyword_scores(page.text, schemas)  # type: ignore[arg-type]

        # Signal 3: Chroma doc_type_profiles embedding similarity
        emb_scores = resolved_kb.query_doc_type_profiles(page.text)

        combined: Dict[str, float] = {}
        for dt in doc_types:
            score = (
                0.60 * llm_scores.get(dt, 0.0)
                + 0.25 * kw_scores.get(dt, 0.0)
                + 0.15 * emb_scores.get(dt, 0.0)
            )
            combined[dt] = round(score, 4)

        best_dt = max(combined, key=lambda d: combined[d])
        best_score = combined[best_dt]
        final_type = best_dt if best_score >= UNKNOWN_THRESHOLD else "unknown"

        votes.append(
            PageClassificationVotes(
                page=page.page_no,
                llm_type=llm_type,
                llm_confidence=round(llm_conf, 4),
                keyword_scores=kw_scores,
                embedding_scores=emb_scores,
                combined_scores=combined,
                final_type=final_type,
                type_confidence=round(best_score, 4),
                starts_new_document=starts_new,
                reason=reason,
            )
        )

    return group_classified_pages(pages, votes)

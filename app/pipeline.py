"""End-to-end PDF extraction pipeline orchestrating ingest, classify, and extract."""

from __future__ import annotations

import logging
from pathlib import Path
import time
from typing import Dict, List, Optional
import uuid

from app.classify import classify_pages
from app.config import Settings, get_settings
from app.extract import extract_documents
from app.guardrails import apply_guardrails
from app.ingest import ingest_pdf
from app.kb import SchemaKB, get_kb
from app.llm import LLMClient, get_llm_client
from app.models import (
    DebugInfo,
    ExtractionResponse,
    PageClassificationVotes,
    PageSummary,
)
from app.prompts import sanitize_untrusted_text
from app.utils import Timer, check_deadline

logger = logging.getLogger("intellidocs.pipeline")


def run_pipeline(
    pdf_bytes: bytes,
    filename: str = "upload.pdf",
    debug: bool = False,
    use_vision_for_text_pages: Optional[bool] = None,
    settings: Optional[Settings] = None,
    kb: Optional[SchemaKB] = None,
    llm_client: Optional[LLMClient] = None,
    request_id: Optional[str] = None,
) -> ExtractionResponse:
    """Run the full PDF ingestion, classification, and extraction pipeline."""
    t_total_start = time.perf_counter()
    cfg = settings or get_settings()
    req_id = request_id or uuid.uuid4().hex[:12]
    timeout_s = float(getattr(cfg, "request_timeout_s", 0.0))
    deadline = (t_total_start + timeout_s) if timeout_s > 0 else None

    resolved_kb = kb or get_kb()
    resolved_kb.ensure_loaded()
    resolved_llm = llm_client or get_llm_client(cfg)
    if hasattr(resolved_llm, "used_ocr_fallback"):
        resolved_llm.used_ocr_fallback = False
        resolved_llm.vision_fallback_reason = None

    ingest_sub_timings: Dict[str, int] = {}
    with Timer("ingest_and_preprocess", request_id=req_id, logger=logger) as t_ingest:
        pages = ingest_pdf(
            pdf_bytes,
            settings=cfg,
            debug=debug,
            use_vision_for_text_pages=use_vision_for_text_pages,
            request_id=req_id,
            timings_out=ingest_sub_timings,
            deadline=deadline,
            timeout_s=timeout_s,
            t_start=t_total_start,
        )

    preprocess_ms = ingest_sub_timings.get("preprocess", 0)
    ingest_only_ms = max(0, t_ingest.elapsed_ms - preprocess_ms)

    check_deadline(
        deadline, request_id=req_id, stage="ingest_and_preprocess", timeout_s=timeout_s, t_start=t_total_start
    )

    top_warnings: List[str] = []
    for p in pages:
        _, flagged = sanitize_untrusted_text(p.text)
        if flagged:
            top_warnings.append(
                f"Page {p.page_no}: possible_prompt_injection lines stripped."
            )

    with Timer("classify", request_id=req_id, logger=logger) as t_classify:
        groups = classify_pages(
            pages,
            kb=resolved_kb,
            llm_client=resolved_llm,
            settings=cfg,
        )

    check_deadline(
        deadline, request_id=req_id, stage="classify", timeout_s=timeout_s, t_start=t_total_start
    )

    with Timer("extract", request_id=req_id, logger=logger) as t_extract:
        artifacts = extract_documents(
            groups,
            kb=resolved_kb,
            llm_client=resolved_llm,
            settings=cfg,
            debug=debug,
        )

    check_deadline(
        deadline, request_id=req_id, stage="extract", timeout_s=timeout_s, t_start=t_total_start
    )

    with Timer("guardrails", request_id=req_id, logger=logger) as t_guardrails:
        validated_docs = apply_guardrails(
            artifacts.documents,
            groups=groups,
            kb=resolved_kb,
            settings=cfg,
        )

    check_deadline(
        deadline, request_id=req_id, stage="guardrails", timeout_s=timeout_s, t_start=t_total_start
    )

    has_image_pages = any(p.mode.value == "image" for p in pages)
    ocr_fallback_msg: Optional[str] = None
    if has_image_pages and (
        not getattr(resolved_llm, "supports_vision", True)
        or getattr(resolved_llm, "used_ocr_fallback", False)
    ):
        ocr_fallback_msg = getattr(resolved_llm, "vision_fallback_reason", None) or (
            f"Provider '{resolved_llm.provider_name}' model '{resolved_llm.model_name}' "
            "does not support vision; scanned pages processed with text and OCR only."
        )
        top_warnings.append(ocr_fallback_msg)

    for vdoc in validated_docs:
        if ocr_fallback_msg and any(
            p.page_no in vdoc.pages and p.mode.value == "image" for p in pages
        ):
            vdoc.warnings.append(ocr_fallback_msg)
        for w in vdoc.warnings:
            if "line_items_rows_without_cells:" in w:
                top_warnings.append(f"Document {vdoc.document_index}: {w}")

    page_to_doc_idx: Dict[int, int] = {}
    all_votes: List[PageClassificationVotes] = []
    for grp in groups:
        all_votes.extend(grp.votes)
        for p in grp.pages:
            page_to_doc_idx[p.page_no] = grp.doc_index

    page_summaries = [
        PageSummary(
            page=p.page_no,
            mode=p.mode.value,
            rotation_applied=p.preprocessing.rotation_applied,
            deskew_angle=p.preprocessing.deskew_angle,
            border_cropped=p.preprocessing.border_cropped,
            document_index=page_to_doc_idx.get(p.page_no),
        )
        for p in pages
    ]

    debug_payload: Optional[DebugInfo] = None
    if debug:
        debug_dir = Path("debug_out") / req_id
        debug_imgs = (
            [str(path) for path in sorted(debug_dir.glob("*.png"))]
            if debug_dir.exists()
            else []
        )
        debug_payload = DebugInfo(
            retrieved_fields=artifacts.retrieved_fields_by_doc,
            prompts=artifacts.prompts_debug,
            raw_llm_outputs=artifacts.raw_outputs_debug,
            classification_votes=all_votes,
            debug_images=debug_imgs,
        )

    total_ms = int(round((time.perf_counter() - t_total_start) * 1000))
    timings_ms = {
        "ingest": ingest_only_ms,
        "preprocess": preprocess_ms,
        "classify": t_classify.elapsed_ms,
        "extract": t_extract.elapsed_ms,
        "guardrails": t_guardrails.elapsed_ms,
    }

    return ExtractionResponse(
        request_id=req_id,
        filename=filename,
        num_pages=len(pages),
        processing_ms=total_ms,
        timings_ms=timings_ms,
        pages=page_summaries,
        documents=validated_docs,
        warnings=top_warnings,
        debug=debug_payload,
    )

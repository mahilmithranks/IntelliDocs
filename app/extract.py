"""Document extraction orchestration, chunking, and schema-driven merging."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import re
from typing import Any, Dict, List, Optional, Sequence

from app.config import Settings, get_settings
from app.kb import SchemaKB, get_kb
from app.llm import LLMClient, get_llm_client
from app.models import (
    DocumentExtraction,
    DocumentGroup,
    ExtractedField,
    ExtractedLineItem,
    FieldSection,
    FieldStatus,
    LLMExtraction,
    LLMField,
    ValidationResult,
)
from app.prompts import EXTRACTION_SYSTEM_PROMPT, build_extraction_parts

logger = logging.getLogger("intellidocs.extract")


@dataclass
class ExtractionArtifacts:
    """Extracted document payloads plus optional debug records."""

    documents: List[DocumentExtraction] = field(default_factory=list)
    retrieved_fields_by_doc: Dict[int, List[str]] = field(default_factory=dict)
    prompts_debug: List[Dict[str, Any]] = field(default_factory=list)
    raw_outputs_debug: List[Dict[str, Any]] = field(default_factory=list)


def _to_snake_case(name: str) -> str:
    """Normalize a field or column label into snake_case."""
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _build_page_warnings(group: DocumentGroup) -> List[str]:
    """Build preprocessing warnings for rotated or deskewed pages in a document group."""
    warnings: List[str] = []
    for p in group.pages:
        prep = p.preprocessing
        if prep.rotation_applied:
            warnings.append(
                f"Page {p.page_no} was rotated {prep.rotation_applied} degrees clockwise to upright"
            )
        if abs(prep.deskew_angle) >= 0.3:
            warnings.append(
                f"Page {p.page_no} was deskewed by {prep.deskew_angle:+.2f} degrees"
            )
    return warnings


def _field_status_from_conf(
    value: Optional[str], confidence: float, conf_ok: float
) -> FieldStatus:
    """Assign initial Phase 5 field status from value presence and LLM confidence."""
    if value is None or str(value).strip() == "":
        return FieldStatus.missing
    if confidence >= conf_ok:
        return FieldStatus.ok
    return FieldStatus.low_confidence


def _pick_better_field(current: Optional[LLMField], candidate: LLMField) -> LLMField:
    """Keep the non-null LLMField with higher confidence across chunks."""
    if current is None:
        return candidate
    cur_has = current.value is not None and str(current.value).strip() != ""
    cand_has = candidate.value is not None and str(candidate.value).strip() != ""
    if cand_has and not cur_has:
        return candidate
    if cur_has and not cand_has:
        return current
    if float(candidate.confidence) > float(current.confidence):
        return candidate
    return current


def _row_cell_counts(raw_ext: LLMExtraction) -> tuple[int, int]:
    """Return (populated_row_count, empty_cell_row_count) for one LLMExtraction."""
    populated = 0
    empty = 0
    for item in raw_ext.line_items:
        has_val = any(
            c.value is not None and str(c.value).strip() != ""
            for c in item.cells
        )
        if has_val:
            populated += 1
        else:
            empty += 1
    return populated, empty


def extract_documents(
    groups: Sequence[DocumentGroup],
    kb: Optional[SchemaKB] = None,
    llm_client: Optional[LLMClient] = None,
    settings: Optional[Settings] = None,
    debug: bool = False,
) -> ExtractionArtifacts:
    """Extract structured fields, discovered fields, and line items per DocumentGroup."""
    cfg = settings or get_settings()
    resolved_kb = kb or get_kb()
    resolved_kb.ensure_loaded()
    resolved_llm = llm_client or get_llm_client(cfg)

    artifacts = ExtractionArtifacts()
    chunk_size = max(1, int(cfg.max_pages_per_llm_call))

    for group in groups:
        doc_pages = [p.page_no for p in group.pages]
        warnings = _build_page_warnings(group)

        schema = resolved_kb.get_schema(group.doc_type)
        if group.doc_type == "unknown" or schema is None:
            warnings.append("Document type unknown; extraction skipped.")
            artifacts.documents.append(
                DocumentExtraction(
                    document_index=group.doc_index,
                    document_type="unknown",
                    type_confidence=group.type_confidence,
                    pages=doc_pages,
                    needs_review=True,
                    warnings=warnings,
                )
            )
            continue

        query_texts = [p.text[:1500] for p in group.pages if p.text.strip()]
        retrieved = resolved_kb.retrieve_fields(
            doc_type=group.doc_type,
            query_texts=query_texts,
            n_results=40,
        )
        artifacts.retrieved_fields_by_doc[group.doc_index] = [
            f"{f.section.value}:{f.name}" for f in retrieved
        ]

        header_schema_fields = [
            f for f in schema.fields if f.section == FieldSection.header
        ]
        header_names = [f.name for f in header_schema_fields]
        header_name_set = set(header_names)
        required_header_names = [f.name for f in header_schema_fields if f.required]

        best_schema_fields: Dict[str, LLMField] = {}
        best_discovered: Dict[str, LLMField] = {}
        merged_line_items: List[ExtractedLineItem] = []
        dropped_empty_rows = 0

        chunks = [
            group.pages[i : i + chunk_size]
            for i in range(0, len(group.pages), chunk_size)
        ]

        for chunk_idx, chunk in enumerate(chunks):
            parts = build_extraction_parts(
                doc_type=group.doc_type,
                retrieved_fields=retrieved,
                pages=chunk,
            )
            raw_ext: LLMExtraction = resolved_llm.generate_structured(
                system=EXTRACTION_SYSTEM_PROMPT,
                parts=parts,
                response_model=LLMExtraction,
            )

            pop_cnt, empty_cnt = _row_cell_counts(raw_ext)
            if empty_cnt > 0:
                repair_note = (
                    "\nREPAIR INSTRUCTION: Your previous response returned line_items row(s) with empty cells. "
                    "Re-extract the same pages now. For EVERY visible table row, populate \"cells\" with {name, value} "
                    "entries for every printed column, set \"evidence\" strictly to that single row's printed text, "
                    "and exclude blank/header/total rows."
                )
                repaired_ext: LLMExtraction = resolved_llm.generate_structured(
                    system=EXTRACTION_SYSTEM_PROMPT,
                    parts=[*parts, repair_note],
                    response_model=LLMExtraction,
                )
                rep_pop, rep_empty = _row_cell_counts(repaired_ext)
                if rep_pop > pop_cnt or (rep_pop == pop_cnt and rep_empty < empty_cnt):
                    raw_ext = repaired_ext

            if debug:
                text_prompt = "\n".join(p for p in parts if isinstance(p, str))
                img_count = sum(1 for p in parts if not isinstance(p, str))
                artifacts.prompts_debug.append(
                    {
                        "document_index": group.doc_index,
                        "chunk_index": chunk_idx,
                        "pages": [p.page_no for p in chunk],
                        "system": EXTRACTION_SYSTEM_PROMPT,
                        "user_text": text_prompt,
                        "image_count": img_count,
                    }
                )
                artifacts.raw_outputs_debug.append(
                    {
                        "document_index": group.doc_index,
                        "chunk_index": chunk_idx,
                        "raw": raw_ext.model_dump(),
                    }
                )

            for fld in raw_ext.fields:
                cname = _to_snake_case(fld.name)
                if cname in header_name_set:
                    normalized_fld = fld.model_copy(update={"name": cname})
                    best_schema_fields[cname] = _pick_better_field(
                        best_schema_fields.get(cname), normalized_fld
                    )

            for dfld in raw_ext.discovered_fields:
                dname = _to_snake_case(dfld.name)
                if not dname:
                    continue
                if dname in header_name_set:
                    # Merge colliding discovered field into canonical schema field
                    best_schema_fields[dname] = _pick_better_field(
                        best_schema_fields.get(dname),
                        dfld.model_copy(update={"name": dname}),
                    )
                else:
                    best_discovered[dname] = _pick_better_field(
                        best_discovered.get(dname),
                        dfld.model_copy(update={"name": dname}),
                    )

            for item in raw_ext.line_items:
                cells_dict: Dict[str, Optional[str]] = {}
                for cell in item.cells:
                    cell_key = _to_snake_case(cell.name)
                    if cell_key:
                        val_clean = (
                            cell.value.strip() if isinstance(cell.value, str) else cell.value
                        )
                        cells_dict[cell_key] = val_clean if val_clean != "" else None
                if not any(v is not None for v in cells_dict.values()):
                    dropped_empty_rows += 1
                    continue
                merged_line_items.append(
                    ExtractedLineItem(
                        row=len(merged_line_items) + 1,
                        page=item.page,
                        confidence=round(max(0.0, min(1.0, float(item.confidence))), 4),
                        evidence=item.evidence[:120] if item.evidence else None,
                        cells=cells_dict,
                    )
                )

        if dropped_empty_rows > 0:
            warnings.append(f"line_items_rows_without_cells: {dropped_empty_rows}")

        # Build complete canonical fields dictionary (all schema header fields present)
        final_fields: Dict[str, ExtractedField] = {}
        missing_required: List[str] = []
        low_conf_list: List[str] = []

        for fname in header_names:
            cand = best_schema_fields.get(fname)
            val = cand.value if (cand and cand.value is not None and str(cand.value).strip() != "") else None
            conf = round(max(0.0, min(1.0, float(cand.confidence))), 4) if (cand and val is not None) else 0.0
            status = _field_status_from_conf(val, conf, cfg.conf_ok)
            ev = cand.evidence[:120] if (cand and cand.evidence and val is not None) else None
            pg = cand.page if (cand and val is not None) else None

            if val is None and fname in required_header_names:
                missing_required.append(fname)
            elif status == FieldStatus.low_confidence:
                low_conf_list.append(fname)

            final_fields[fname] = ExtractedField(
                value=val,
                normalized_value=val,
                confidence=conf,
                status=status,
                page=pg,
                evidence=ev,
                bbox=None,
                source="schema",
                checks={},
            )

        final_discovered: Dict[str, ExtractedField] = {}
        for dname, dcand in best_discovered.items():
            dval = dcand.value if (dcand.value is not None and str(dcand.value).strip() != "") else None
            if dval is None:
                continue
            dconf = round(max(0.0, min(1.0, float(dcand.confidence))), 4)
            dstatus = _field_status_from_conf(dval, dconf, cfg.conf_ok)
            final_discovered[dname] = ExtractedField(
                value=dval,
                normalized_value=dval,
                confidence=dconf,
                status=dstatus,
                page=dcand.page,
                evidence=dcand.evidence[:120] if dcand.evidence else None,
                bbox=None,
                source="discovered",
                checks={},
            )

        needs_review = bool(
            missing_required or low_conf_list or group.type_confidence < 0.6
        )

        artifacts.documents.append(
            DocumentExtraction(
                document_index=group.doc_index,
                document_type=group.doc_type,
                type_confidence=group.type_confidence,
                pages=doc_pages,
                needs_review=needs_review,
                fields=final_fields,
                discovered_fields=final_discovered,
                line_items=merged_line_items,
                missing_required_fields=missing_required,
                low_confidence_fields=low_conf_list,
                rejected_fields=[],
                validation=ValidationResult(checks=[]),
                warnings=warnings,
            )
        )

    return artifacts

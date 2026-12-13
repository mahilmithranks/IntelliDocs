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
    PageData,
    ValidationResult,
)
from app.prompts import EXTRACTION_SYSTEM_PROMPT, build_extraction_parts
from app.utils import collapse_ws, map_ocr_lookalikes, strip_ws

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


def _has_nonempty_cell(item: ExtractedLineItem, key: str) -> bool:
    """Return True if item.cells[key] is populated and non-blank."""
    val = item.cells.get(key)
    return val is not None and str(val).strip() != ""


def _are_evidence_lines_consecutive(
    cur: ExtractedLineItem,
    nxt: ExtractedLineItem,
    page_by_no: Dict[int, PageData],
) -> bool:
    """Return True if cur.evidence and nxt.evidence sit on consecutive lines (incl. page break)."""
    ev1 = (cur.evidence or "").strip()
    ev2 = (nxt.evidence or "").strip()
    if not ev1 or not ev2:
        return False

    p1 = cur.page or 1
    p2 = nxt.page or p1
    pg1 = page_by_no.get(p1)
    pg2 = page_by_no.get(p2)
    if pg1 is None or not pg1.text.strip():
        return False

    s1 = strip_ws(ev1)
    s2 = strip_ws(ev2)
    if not s1 or not s2:
        return False

    if p1 == p2:
        pg_lines = [strip_ws(ln) for ln in pg1.text.splitlines() if strip_ws(ln)]
        for i, ln in enumerate(pg_lines):
            if s1 in ln or ln in s1:
                if i + 1 < len(pg_lines) and (s2 in pg_lines[i + 1] or pg_lines[i + 1] in s2):
                    return True
        # Fallback for wrapped spans inside stripped text with zero gap between them
        pg_now = strip_ws(pg1.text)
        idx1 = pg_now.find(s1)
        if idx1 >= 0:
            after = pg_now[idx1 + len(s1) :]
            if after.startswith(s2):
                return True
        # OCR lookalike fallback on scanned pages
        l1 = map_ocr_lookalikes(ev1)
        l2 = map_ocr_lookalikes(ev2)
        pg_look = map_ocr_lookalikes(pg1.text)
        idx_l1 = pg_look.find(l1)
        if idx_l1 >= 0 and pg_look[idx_l1 + len(l1) :].startswith(l2):
            return True
        return False

    if p2 == p1 + 1 and pg2 is not None and pg2.text.strip():
        lines1 = [strip_ws(ln) for ln in pg1.text.splitlines() if strip_ws(ln)]
        lines2 = [strip_ws(ln) for ln in pg2.text.splitlines() if strip_ws(ln)]
        if not lines1 or not lines2:
            return False
        tail_ok = any(s1 in ln or ln in s1 for ln in lines1[-2:])
        head_ok = any(s2 in ln or ln in s2 for ln in lines2[:4])
        return tail_ok and head_ok

    return False


def _consolidate_fragmented_rows(
    items: List[ExtractedLineItem],
    page_by_no: Dict[int, PageData],
) -> List[ExtractedLineItem]:
    """Merge consecutive partial rows when one lacks a key cell and never when both have descriptions."""
    if len(items) < 2:
        return items

    consolidated: List[ExtractedLineItem] = []
    i = 0
    while i < len(items):
        cur = items[i]
        if i + 1 < len(items):
            nxt = items[i + 1]
            cur_has_desc = _has_nonempty_cell(cur, "description")
            nxt_has_desc = _has_nonempty_cell(nxt, "description")
            if not (cur_has_desc and nxt_has_desc):
                cur_has_amt = _has_nonempty_cell(cur, "amount")
                nxt_has_amt = _has_nonempty_cell(nxt, "amount")
                cur_missing_key = (not cur_has_desc) or (not cur_has_amt)
                cur_missing_extra = (not _has_nonempty_cell(cur, "quantity")) or (
                    not _has_nonempty_cell(cur, "unit_price")
                )
                nxt_missing_key = (not nxt_has_desc) or (not nxt_has_amt)
                # Merge when one lacks a key cell (description/amount) and the other supplies complementary cells
                complementary = (cur_missing_key or cur_missing_extra) and nxt_missing_key and (
                    any(
                        _has_nonempty_cell(nxt, k) and not _has_nonempty_cell(cur, k)
                        for k in nxt.cells
                    )
                )
                if complementary and _are_evidence_lines_consecutive(cur, nxt, page_by_no):
                    merged_cells = dict(cur.cells)
                    for ck, cv in nxt.cells.items():
                        if cv is not None and str(cv).strip() != "" and not _has_nonempty_cell(cur, ck):
                            merged_cells[ck] = cv
                    ev1 = (cur.evidence or "").strip()
                    ev2 = (nxt.evidence or "").strip()
                    merged_ev = f"{ev1}\n{ev2}".strip() if (ev1 and ev2) else (ev1 or ev2 or None)
                    consolidated.append(
                        ExtractedLineItem(
                            row=len(consolidated) + 1,
                            page=cur.page,
                            confidence=min(cur.confidence, nxt.confidence),
                            evidence=merged_ev,
                            cells=merged_cells,
                        )
                    )
                    i += 2
                    continue

        consolidated.append(cur.model_copy(update={"row": len(consolidated) + 1}))
        i += 1
    return consolidated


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

            # Reattach orphan pairs where Gemini emitted {evidence, cells=[]} then {evidence=None, cells=[...]}
            repaired_raw_items = []
            ri = 0
            raw_list = list(raw_ext.line_items)
            while ri < len(raw_list):
                r_cur = raw_list[ri]
                r_cur_has_cells = any(c.value is not None and str(c.value).strip() != "" for c in r_cur.cells)
                if (
                    not r_cur_has_cells
                    and r_cur.evidence
                    and ri + 1 < len(raw_list)
                ):
                    r_nxt = raw_list[ri + 1]
                    r_nxt_has_cells = any(
                        c.value is not None and str(c.value).strip() != "" for c in r_nxt.cells
                    )
                    if r_nxt_has_cells and not (r_nxt.evidence and r_nxt.evidence.strip()):
                        ev_norm = strip_ws(r_cur.evidence)
                        cell_hits = sum(
                            1
                            for c in r_nxt.cells
                            if c.value is not None
                            and strip_ws(str(c.value))
                            and strip_ws(str(c.value)) in ev_norm
                        )
                        if cell_hits >= 1:
                            repaired_raw_items.append(
                                r_nxt.model_copy(
                                    update={
                                        "page": r_nxt.page or r_cur.page,
                                        "evidence": r_cur.evidence,
                                        "confidence": r_nxt.confidence or r_cur.confidence or 0.9,
                                    }
                                )
                            )
                            ri += 2
                            continue
                repaired_raw_items.append(r_cur)
                ri += 1

            chunk_populated_evs = {
                collapse_ws(r.evidence or "")
                for r in repaired_raw_items
                if r.evidence and any(c.value is not None and str(c.value).strip() != "" for c in r.cells)
            }
            for item in repaired_raw_items:
                cells_dict: Dict[str, Optional[str]] = {}
                for cell in item.cells:
                    cell_key = _to_snake_case(cell.name)
                    if cell_key:
                        val_clean = (
                            cell.value.strip() if isinstance(cell.value, str) else cell.value
                        )
                        cells_dict[cell_key] = val_clean if val_clean != "" else None
                if not any(v is not None for v in cells_dict.values()):
                    ev_key = collapse_ws(item.evidence or "")
                    if not (ev_key and ev_key in chunk_populated_evs):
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

        page_by_no = {p.page_no: p for p in group.pages}
        merged_line_items = _consolidate_fragmented_rows(merged_line_items, page_by_no)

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

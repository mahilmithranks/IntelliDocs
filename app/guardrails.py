"""Phase 6 guardrails: grounding, label consistency, format validators, arithmetic, and bbox lookup."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from rapidfuzz import fuzz

from app.confidence import (
    assign_field_status,
    clamp01,
    compute_field_confidence,
    compute_needs_review,
    find_duplicate_evidence_or_bbox_pairs,
)
from app.config import Settings
from app.kb import SchemaKB
from app.models import (
    DocumentExtraction,
    DocumentGroup,
    DocumentSchema,
    ExtractedField,
    ExtractedLineItem,
    FieldSection,
    FieldStatus,
    PageData,
    PageMode,
    RejectedField,
    SchemaField,
    ValidationCheck,
    ValidationResult,
    ValueType,
    WordBox,
)
from app.prompts import sanitize_untrusted_text
from app.utils import (
    collapse_ws,
    digits_stream,
    extract_numeric_tokens_for_grounding,
    format_normalized_amount,
    infer_document_dayfirst,
    map_ocr_lookalikes,
    normalize_boolean,
    normalize_currency,
    normalize_currency_with_ambiguity,
    parse_amount,
    parse_date_with_ambiguity,
    strip_ws,
    words_to_number,
)

logger = logging.getLogger("intellidocs.guardrails")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+?[\d\s().\-]{7,20}$")
_INLINE_DATE_CAND_RE = re.compile(
    r"\b(?:\d{4}[/.\-]\d{1,2}[/.\-]\d{1,2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{2,4})\b"
)
_NUMERIC_TYPES = {ValueType.amount, ValueType.decimal, ValueType.integer, ValueType.percent}


def _within_tolerance(a: float, b: float) -> bool:
    """Compare two floats within +/-0.02 or 0.5% tolerance."""
    tol = max(0.02, 0.005 * max(abs(a), abs(b)))
    return abs(a - b) <= tol


def _fuzzy_partial(needle: str, haystack: str) -> float:
    """Whitespace-insensitive partial_ratio scaled to [0.0, 1.0]."""
    n_ws = strip_ws(needle)
    h_ws = strip_ws(haystack)
    if not n_ws or not h_ws:
        return 0.0
    if n_ws in h_ws:
        return 1.0
    return clamp01(float(fuzz.partial_ratio(n_ws, h_ws)) / 100.0)


def _is_id_like(val: str, schema_field: Optional[SchemaField]) -> bool:
    """Return True if value looks like an alphanumeric identifier prone to OCR confusables."""
    if schema_field is not None:
        if schema_field.value_type in _NUMERIC_TYPES or schema_field.value_type == ValueType.date:
            return False
        if schema_field.validation_regex and schema_field.value_type == ValueType.string:
            return True
    s = val.strip()
    return bool(re.search(r"\d", s) and re.search(r"[A-Za-z\-/]", s))


_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _token_presence_share(val: str, page_text: str) -> float:
    """Return fraction of alphanumeric value tokens present in page_text (OCR whitespace-safe)."""
    val_tokens = _TOKEN_RE.findall((val or "").lower())
    if not val_tokens:
        return 0.0
    pg_tokens = set(_TOKEN_RE.findall((page_text or "").lower()))
    pg_now = strip_ws(page_text)
    pg_look = map_ocr_lookalikes(page_text)
    matched = 0
    for tok in val_tokens:
        if tok in pg_tokens or (len(tok) >= 3 and tok in pg_now):
            matched += 1
        elif len(tok) >= 4 and map_ocr_lookalikes(tok) in pg_look:
            matched += 1
    return matched / len(val_tokens)


def _multiline_text_grounding_score(val: str, page_text: str) -> float:
    """Score multi-line or column-wrapped text line-by-line (ignoring order/gaps) plus token share."""
    lines = [ln.strip() for ln in val.splitlines() if ln.strip()]
    if len(lines) < 2 and "," in val:
        parts = [p.strip() for p in val.split(",") if p.strip()]
        if len(parts) >= 2:
            lines = parts

    token_share = _token_presence_share(val, page_text)
    if len(lines) >= 2:
        line_scores: List[float] = []
        weights: List[int] = []
        for ln in lines:
            ls = _fuzzy_partial(ln, page_text)
            if ls < 0.85:
                ls = max(ls, _token_presence_share(ln, page_text) * 0.92)
            line_scores.append(ls)
            weights.append(max(1, len(strip_ws(ln))))
        w_mean = sum(s * w for s, w in zip(line_scores, weights)) / sum(weights)
        min_line = min(line_scores)
        # Penalize if any single line is fabricated/tampered while allowing mild OCR blur
        blended = min(w_mean, 0.55 * w_mean + 0.45 * min_line)
        return clamp01(min(blended, token_share if token_share < 0.80 else max(blended, token_share * 0.95)))

    # Single-line multi-token wrapped value split by column interleaving: require >= 85% token share
    val_tokens = _TOKEN_RE.findall(val.lower())
    if len(val_tokens) >= 5 and token_share >= 0.85:
        return clamp01(token_share * 0.95)
    return 0.0


def _value_grounding_score(
    val: str,
    schema_field: Optional[SchemaField],
    page_text: str,
    evidence: Optional[str] = None,
) -> float:
    """Score how strongly val is grounded inside page_text (0.0 to 1.0)."""
    if not page_text or not page_text.strip() or not val.strip():
        return 0.0

    vtype = schema_field.value_type if schema_field else None

    # Monetary / numeric amounts compare by digit stream and parsed float equality
    if vtype in {ValueType.amount, ValueType.decimal, ValueType.integer, ValueType.percent} or (
        schema_field is None and parse_amount(val) is not None and re.search(r"[\d,.]", val)
    ):
        val_digits = digits_stream(val)
        val_num = parse_amount(val)
        if val_digits:
            best = 1.0 if strip_ws(val) in strip_ws(page_text) else 0.0
            tokens = extract_numeric_tokens_for_grounding(page_text)
            for tok_digits, tok_num in tokens:
                if tok_digits == val_digits:
                    return 1.0
                if val_num is not None and tok_num is not None and abs(val_num - tok_num) <= 1e-4:
                    return 1.0
                if abs(len(tok_digits) - len(val_digits)) <= 2 and len(val_digits) >= 3:
                    sim = float(fuzz.ratio(val_digits, tok_digits)) / 100.0
                    if sim > best:
                        best = sim
            return clamp01(best)

    # Currency: match literal text or recognized currency symbol/token on page
    if vtype == ValueType.currency:
        direct = _fuzzy_partial(val, page_text)
        if direct >= 0.9:
            return direct
        norm_c = normalize_currency(val)
        if norm_c:
            sym_map = {"INR": ("₹", "rs"), "USD": ("$", "us$"), "EUR": ("€",), "GBP": ("£",)}
            low_p = page_text.lower()
            if norm_c.lower() in low_p or any(sym in low_p for sym in sym_map.get(norm_c, ())):
                return 1.0
        return direct

    # Boolean: check value or presence of explicit status words in page/evidence
    if vtype == ValueType.boolean:
        direct = _fuzzy_partial(val, page_text)
        if direct >= 0.7:
            return direct
        norm_b = normalize_boolean(val)
        if norm_b is not None:
            cues = (
                ("signed", "accepted", "yes", "present", "true")
                if norm_b == "true"
                else ("unsigned", "no", "pending", "absent", "false")
            )
            ev_low = (evidence or "").lower()
            pg_low = page_text.lower()
            if any(c in pg_low or c in ev_low for c in cues):
                return 0.85
        return direct

    # Base whitespace-insensitive text score
    score = _fuzzy_partial(val, page_text)

    # Multi-line or column-wrapped text values (e.g. non-contiguous address lines):
    # compare line by line (ignoring column-interleaved gaps/order) and check token share.
    if (
        score < 0.85
        and vtype not in _NUMERIC_TYPES
        and vtype not in {ValueType.date, ValueType.currency, ValueType.boolean}
        and ("\n" in val.strip() or vtype == ValueType.text)
    ):
        score = max(score, _multiline_text_grounding_score(val, page_text))

    # OCR look-alike mapping (O/0, I/l/1, S/5, B/8) for IDs
    if _is_id_like(val, schema_field):
        v_look = map_ocr_lookalikes(val)
        p_look = map_ocr_lookalikes(page_text)
        if len(v_look) >= 3 and p_look:
            if v_look in p_look:
                return 1.0
            look_score = clamp01(float(fuzz.partial_ratio(v_look, p_look)) / 100.0)
            score = max(score, look_score)

    # Dates: also check if page contains any date token resolving to the exact same calendar day
    if vtype == ValueType.date and score < 0.75:
        v_iso, v_ok, v_amb = parse_date_with_ambiguity(val, None)
        if v_ok and not v_amb and v_iso:
            for m in _INLINE_DATE_CAND_RE.finditer(page_text):
                c_iso, c_ok, c_amb = parse_date_with_ambiguity(m.group(0), None)
                if c_ok and not c_amb and c_iso == v_iso:
                    score = max(score, 0.95)
                    break

    return clamp01(score)


def _extract_label_from_evidence(evidence: Optional[str], value: str) -> Optional[str]:
    """Extract the field label prefix (e.g. 'Supplier' from 'Supplier: Acme') in evidence."""
    if not evidence or not evidence.strip():
        return None
    lines = [ln.strip() for ln in evidence.splitlines() if ln.strip()]
    if not lines:
        return None

    val_ws = strip_ws(value)
    # Prefer the line containing the extracted value
    target_idx = 0
    if val_ws:
        for idx, ln in enumerate(lines):
            if val_ws in strip_ws(ln):
                target_idx = idx
                break

    target_line = lines[target_idx]
    if ":" in target_line:
        lhs, _rhs = target_line.split(":", 1)
        lhs_clean = lhs.strip(" \t:-#")
        if lhs_clean and re.search(r"[A-Za-z]", lhs_clean) and len(lhs_clean) <= 50:
            return lhs_clean

    # Check if preceding line is a standalone label ending with ':' or short heading
    if target_idx > 0:
        prev = lines[target_idx - 1].strip()
        if prev.endswith(":") and len(prev) <= 50:
            lbl = prev.rstrip(":").strip()
            if lbl and re.search(r"[A-Za-z]", lbl):
                return lbl

    # Fallback: single ':' anywhere in evidence when value span had OCR mismatch
    for ln in lines:
        if ":" in ln:
            lhs, _rhs = ln.split(":", 1)
            lhs_clean = lhs.strip(" \t:-#")
            if lhs_clean and re.search(r"[A-Za-z]", lhs_clean) and len(lhs_clean) <= 50:
                return lhs_clean
    return None


def _label_similarity(label: str, candidates: Sequence[str]) -> float:
    """Compute normalized similarity [0, 1] between an extracted label and schema aliases."""
    norm_lbl = re.sub(r"[^a-z0-9\s]", " ", label.lower())
    norm_lbl = re.sub(r"\s+", " ", norm_lbl).strip()
    if not norm_lbl:
        return 0.0

    best = 0.0
    for cand in candidates:
        norm_c = re.sub(r"[^a-z0-9\s]", " ", cand.lower())
        norm_c = re.sub(r"\s+", " ", norm_c).strip()
        if not norm_c:
            continue
        if norm_lbl == norm_c:
            return 1.0
        ratio = float(fuzz.ratio(norm_lbl, norm_c)) / 100.0
        # Reward exact multi-word prefix/alias containment inside composite labels like "Supplier / Vendor"
        parts = [p.strip() for p in re.split(r"[/()]", cand.lower()) if p.strip()]
        for part in parts:
            norm_p = re.sub(r"[^a-z0-9\s]", " ", part)
            norm_p = re.sub(r"\s+", " ", norm_p).strip()
            if norm_p == norm_lbl:
                return 1.0
        if ratio > best:
            best = ratio
    return clamp01(best)


def _check_label_consistency(
    field_name: str,
    evidence: Optional[str],
    value: str,
    header_aliases: Dict[str, List[str]],
) -> Tuple[bool, Optional[str], Optional[str]]:
    """Verify evidence label fits field_name vs other fields in the same schema."""
    label = _extract_label_from_evidence(evidence, value)
    if not label or field_name not in header_aliases:
        return True, label, None

    own_score = _label_similarity(label, header_aliases[field_name])
    best_other_name: Optional[str] = None
    best_other_score = 0.0
    for other_name, aliases in header_aliases.items():
        if other_name == field_name:
            continue
        sc = _label_similarity(label, aliases)
        if sc > best_other_score:
            best_other_score = sc
            best_other_name = other_name

    # Trigger only when label clearly identifies a different schema field much better than own field
    if best_other_name is not None and best_other_score >= 0.85 and (best_other_score - own_score) >= 0.25:
        return False, label, best_other_name
    return True, label, None


def _validate_and_normalize(
    val: str,
    schema_field: Optional[SchemaField],
    inferred_dayfirst: Optional[bool],
    doc_texts: Sequence[str] = (),
    field_values: Optional[Dict[str, Optional[str]]] = None,
) -> Tuple[Any, bool, bool, bool]:
    """Validate value against schema type & regex, returning (norm_val, format_valid, ambiguous_date, ambiguous_currency)."""
    s = val.strip()
    if schema_field is None:
        # Generic discovered field normalization for Indian amounts/currencies if clear
        amt = parse_amount(s)
        if amt is not None and re.search(r"[₹$€£,]|\.\d{2}$", s):
            return format_normalized_amount(amt), True, False, False
        return s, True, False, False

    vt = schema_field.value_type
    ambiguous_date = False
    ambiguous_currency = False
    format_valid = True
    norm_val: Any = s

    if vt == ValueType.date:
        norm_val, format_valid, ambiguous_date = parse_date_with_ambiguity(s, inferred_dayfirst)
    elif vt == ValueType.amount:
        amt = parse_amount(s)
        if amt is None:
            format_valid = False
        else:
            norm_val = format_normalized_amount(amt)
    elif vt == ValueType.decimal:
        num = parse_amount(s)
        if num is None:
            format_valid = False
        else:
            norm_val = str(int(num)) if float(num).is_integer() else f"{num:g}"
    elif vt == ValueType.integer:
        num = parse_amount(s)
        if num is None or abs(num - round(num)) > 1e-9:
            format_valid = False
        else:
            norm_val = str(int(round(num)))
    elif vt == ValueType.percent:
        cleaned = s.replace("%", "").strip()
        num = parse_amount(cleaned)
        if num is None:
            format_valid = False
        else:
            norm_val = str(int(num)) if float(num).is_integer() else f"{num:g}"
    elif vt == ValueType.currency:
        curr, format_valid, ambiguous_currency = normalize_currency_with_ambiguity(
            s, doc_texts=doc_texts, field_values=field_values
        )
        norm_val = curr
    elif vt == ValueType.boolean:
        b = normalize_boolean(s)
        if b is None:
            format_valid = False
        else:
            norm_val = b
    else:
        norm_val = re.sub(r"\s+", " ", s).strip() if vt == ValueType.text else s

    if schema_field.validation_regex and not ambiguous_currency:
        target = str(norm_val) if vt == ValueType.currency and norm_val is not None else s
        if not re.fullmatch(schema_field.validation_regex, target):
            format_valid = False

    return norm_val, format_valid, ambiguous_date, ambiguous_currency


def _find_bbox_for_value(val: str, page: Optional[PageData]) -> Optional[List[float]]:
    """Find a tight normalized [x0, y0, x1, y1] bounding box for val using PageData.words."""
    if page is None or not page.words or not val.strip():
        return None
    target_ws = strip_ws(val)
    target_look = map_ocr_lookalikes(val)
    target_digits = digits_stream(val)
    is_num = bool(target_digits and parse_amount(val) is not None)

    def _union(boxes: Sequence[List[float]]) -> List[float]:
        return [
            round(min(b[0] for b in boxes), 4),
            round(min(b[1] for b in boxes), 4),
            round(max(b[2] for b in boxes), 4),
            round(max(b[3] for b in boxes), 4),
        ]

    # Single WordBox match first (captures RapidOCR line boxes cleanly)
    for wb in page.words:
        if len(wb.bbox) != 4:
            continue
        w_ws = strip_ws(wb.text)
        if target_ws and target_ws in w_ws:
            return _union([wb.bbox])
        if is_num and len(target_digits) >= 3:
            val_num = parse_amount(val)
            wb_tokens = extract_numeric_tokens_for_grounding(wb.text)
            if any(
                tok_d == target_digits
                or (val_num is not None and tok_f is not None and abs(tok_f - val_num) <= 1e-4)
                for tok_d, tok_f in wb_tokens
            ):
                return _union([wb.bbox])
        if len(target_look) >= 4 and target_look in map_ocr_lookalikes(wb.text):
            return _union([wb.bbox])

    # Sliding window over consecutive word boxes (captures PyMuPDF word tokens)
    n = len(page.words)
    for start in range(n):
        acc_text = ""
        boxes: List[List[float]] = []
        for end in range(start, min(n, start + 8)):
            wb = page.words[end]
            if len(wb.bbox) != 4:
                break
            acc_text += wb.text
            boxes.append(wb.bbox)
            if target_ws in strip_ws(acc_text):
                return _union(boxes)
            if len(target_look) >= 4 and target_look in map_ocr_lookalikes(acc_text):
                return _union(boxes)

    return None


def _is_evidence_contiguous(
    evidence: Optional[str],
    page_text: str,
    is_image_page: bool,
) -> bool:
    """Return True if whitespace-normalized evidence appears as one contiguous page span."""
    if not evidence or not evidence.strip() or not page_text or not page_text.strip():
        return True
    ev_ws = collapse_ws(evidence)
    pg_ws = collapse_ws(page_text)
    if ev_ws in pg_ws or strip_ws(evidence) in strip_ws(page_text):
        return True

    alignment = fuzz.partial_ratio_alignment(ev_ws, pg_ws)
    best_win = ""
    best_score = 0.0
    best_span = len(ev_ws)
    if alignment is not None:
        best_score = float(alignment.score)
        best_span = int(alignment.dest_end - alignment.dest_start)
        best_win = pg_ws[alignment.dest_start : alignment.dest_end]

    if is_image_page:
        # RapidOCR often drops spaces between label and number; align without whitespace too.
        ev_now = strip_ws(evidence)
        pg_now = strip_ws(page_text)
        now_align = fuzz.partial_ratio_alignment(ev_now, pg_now)
        if now_align is not None and float(now_align.score) > best_score:
            best_score = float(now_align.score)
            best_span = int(now_align.dest_end - now_align.dest_start)
            best_win = pg_now[now_align.dest_start : now_align.dest_end]
            ev_ref_len = len(ev_now)
        else:
            ev_ref_len = len(ev_ws)
        if not best_win:
            return False
        ev_nums = [ds for ds, _ in extract_numeric_tokens_for_grounding(ev_ws)]
        win_nums = {ds for ds, _ in extract_numeric_tokens_for_grounding(best_win)}
        if ev_nums:
            win_look = map_ocr_lookalikes(best_win)
            win_digits = digits_stream(best_win)
            matched_nums = sum(
                1
                for n in ev_nums
                if (
                    n in win_nums
                    or map_ocr_lookalikes(n) in win_look
                    or (len(n) >= 2 and n in win_digits)
                )
            )
            if matched_nums / len(ev_nums) < 0.6:
                return False
        return best_score >= 80.0 and best_span <= max(int(ev_ref_len * 1.40), ev_ref_len + 15)

    if not best_win:
        return False
    ev_nums = [ds for ds, _ in extract_numeric_tokens_for_grounding(ev_ws)]
    win_nums = {ds for ds, _ in extract_numeric_tokens_for_grounding(best_win)}
    if ev_nums and not all(n in win_nums for n in ev_nums):
        return False
    return best_score >= 96.0 and best_span <= max(int(len(ev_ws) * 1.15), len(ev_ws) + 6)


def _locate_value_y_ranges(val: str, words: Sequence[WordBox]) -> List[Tuple[float, float]]:
    """Find all normalized [y0, y1] vertical spans matching val inside PageData.words."""
    if not words or not val.strip():
        return []
    target_ws = strip_ws(val)
    target_look = map_ocr_lookalikes(val)
    target_digits = digits_stream(val)
    val_num = parse_amount(val)
    is_num = bool(target_digits and val_num is not None)

    matches: List[Tuple[float, float]] = []

    def _add_box(boxes: Sequence[WordBox]) -> None:
        y0 = min(b.bbox[1] for b in boxes)
        y1 = max(b.bbox[3] for b in boxes)
        if not any(abs(y0 - py0) <= 0.005 and abs(y1 - py1) <= 0.005 for py0, py1 in matches):
            matches.append((y0, y1))

    n = len(words)
    for start in range(n):
        wb = words[start]
        if len(wb.bbox) != 4:
            continue
        w_ws = strip_ws(wb.text)
        if target_ws and target_ws in w_ws:
            _add_box([wb])
            continue
        if is_num and len(target_digits) >= 3:
            wb_tokens = extract_numeric_tokens_for_grounding(wb.text)
            if any(
                tok_d == target_digits
                or (val_num is not None and tok_f is not None and abs(tok_f - val_num) <= 1e-4)
                for tok_d, tok_f in wb_tokens
            ):
                _add_box([wb])
                continue
        if len(target_look) >= 4 and target_look in map_ocr_lookalikes(wb.text):
            _add_box([wb])
            continue

        # Multi-word sliding window on the same or adjacent wrapped line:
        # require >=2 chars for exact start (and >=3 chars for OCR-lookalike start)
        # so single-char tokens like "5" never pollute an adjacent line's anchor.
        w_look = map_ocr_lookalikes(wb.text)
        starts_target = bool(len(w_ws) >= 2 and target_ws.startswith(w_ws))
        starts_look = bool(len(target_look) >= 4 and len(w_look) >= 3 and target_look.startswith(w_look))
        if not (starts_target or starts_look):
            continue

        acc_text = wb.text
        boxes = [wb]
        for end in range(start + 1, min(n, start + 10)):
            nxt = words[end]
            if len(nxt.bbox) != 4:
                break
            if abs(nxt.bbox[1] - boxes[-1].bbox[1]) > 0.035:
                break
            acc_text += nxt.text
            boxes.append(nxt)
            if starts_target and target_ws in strip_ws(acc_text):
                _add_box(boxes)
                break
            if starts_look and target_look in map_ocr_lookalikes(acc_text):
                _add_box(boxes)
                break

    return matches


def _check_line_item_rows_alignment(
    line_items: List[ExtractedLineItem],
    page_by_no: Dict[int, PageData],
    default_page: PageData,
    warnings: List[str],
) -> List[ExtractedLineItem]:
    """Verify line-item evidence contiguity and vertical row-band cell placement."""
    if not line_items:
        return line_items

    by_page: Dict[int, List[int]] = {}
    for idx, item in enumerate(line_items):
        pno = item.page if (item.page in page_by_no) else default_page.page_no
        by_page.setdefault(pno, []).append(idx)

    # Locate monotonic row description y-anchors per page
    row_anchors: Dict[int, Optional[Tuple[float, float]]] = {}
    for pno, idxs in by_page.items():
        pg = page_by_no.get(pno, default_page)
        prev_y = -0.1
        for idx in idxs:
            desc = str(line_items[idx].cells.get("description") or "").strip()
            anchor: Optional[Tuple[float, float]] = None
            if desc and pg.words:
                cands = _locate_value_y_ranges(desc, pg.words)
                for y0, y1 in cands:
                    if y0 >= prev_y - 0.005:
                        anchor = (y0, y1)
                        prev_y = y0
                        break
            row_anchors[idx] = anchor

    # Compute each row's vertical band up to the next anchored row on the same page
    row_bands: Dict[int, Optional[Tuple[float, float]]] = {}
    first_row_top_by_page: Dict[int, float] = {}
    for pno, idxs in by_page.items():
        tops = [row_anchors[idx][0] for idx in idxs if row_anchors.get(idx) is not None]
        if tops:
            first_row_top_by_page[pno] = min(tops) - 0.004
        for pos, idx in enumerate(idxs):
            anc = row_anchors.get(idx)
            if anc is None:
                row_bands[idx] = None
                continue
            band_top = anc[0] - 0.015
            band_bot = 1.0
            for nxt_pos in range(pos + 1, len(idxs)):
                nxt_anc = row_anchors.get(idxs[nxt_pos])
                if nxt_anc is not None and nxt_anc[0] > anc[0] + 0.005:
                    band_bot = nxt_anc[0] - 0.004
                    break
            row_bands[idx] = (band_top, band_bot)

    updated: List[ExtractedLineItem] = []
    inconsistent_rows = 0
    for idx, item in enumerate(line_items):
        pno = item.page if (item.page in page_by_no) else default_page.page_no
        pg = page_by_no.get(pno, default_page)

        prev_pg = page_by_no.get(pno - 1)
        next_pg = page_by_no.get(pno + 1)
        ev_cross_page = False
        ev_ok = _is_evidence_contiguous(
            item.evidence, pg.text, is_image_page=(pg.mode == PageMode.image)
        )
        if not ev_ok and item.evidence:
            ev_lines = [ln.strip() for ln in item.evidence.splitlines() if ln.strip()]
            if len(ev_lines) >= 2:
                ev_p1 = ev_lines[0]
                ev_p2 = "\n".join(ev_lines[1:])
                for first_pg, second_pg in ((pg, next_pg), (prev_pg, pg)):
                    if first_pg is None or second_pg is None:
                        continue
                    tail_txt = "\n".join(first_pg.text.splitlines()[-4:])
                    head_txt = "\n".join(second_pg.text.splitlines()[:6])
                    if _is_evidence_contiguous(
                        ev_p1, tail_txt, is_image_page=(first_pg.mode == PageMode.image)
                    ) and _is_evidence_contiguous(
                        ev_p2, head_txt, is_image_page=(second_pg.mode == PageMode.image)
                    ):
                        ev_ok = True
                        ev_cross_page = True
                        break
        band_ok = True
        band = row_bands.get(idx)
        first_top = first_row_top_by_page.get(pno, 0.0)
        if band is not None and pg.words and not ev_cross_page:
            b_top, b_bot = band
            for ck, cv in item.cells.items():
                if ck == "description" or cv is None:
                    continue
                val_s = str(cv).strip()
                if len(val_s) < 2:
                    continue
                occ_y = [
                    (oy0, oy1)
                    for oy0, oy1 in _locate_value_y_ranges(val_s, pg.words)
                    if oy1 >= first_top
                ]
                if not occ_y:
                    continue
                if not any(oy1 >= b_top and oy0 <= b_bot for oy0, oy1 in occ_y):
                    band_ok = False
                    break

        misaligned = (not ev_ok) or (not band_ok)
        checks = dict(item.checks)
        checks["evidence_contiguous"] = ev_ok
        checks["row_cell_misaligned"] = misaligned

        new_conf = item.confidence
        if misaligned:
            inconsistent_rows += 1
            new_conf = clamp01(item.confidence - 0.25)

        updated.append(
            item.model_copy(update={"confidence": new_conf, "checks": checks})
        )

    if inconsistent_rows > 0:
        warnings.append(f"line_item_row_inconsistent: {inconsistent_rows} rows")
    return updated


def _check_line_items_fragmented(
    line_items: Sequence[ExtractedLineItem],
    warnings: List[str],
) -> None:
    """Emit line_items_fragmented warning when >30% of rows have <50% of populated columns."""
    if len(line_items) < 2:
        return
    all_cols = {
        ck
        for item in line_items
        for ck, cv in item.cells.items()
        if cv is not None and str(cv).strip() != ""
    }
    num_cols = len(all_cols)
    if num_cols < 2:
        return
    sparse_rows = sum(
        1
        for item in line_items
        if sum(1 for cv in item.cells.values() if cv is not None and str(cv).strip() != "")
        < (num_cols / 2.0)
    )
    if sparse_rows / len(line_items) > 0.30:
        warnings.append(f"line_items_fragmented: {sparse_rows} rows")


def _resolve_field_grounding(
    fname: str,
    fld: ExtractedField,
    schema_field: Optional[SchemaField],
    doc_pages: Sequence[PageData],
    page_by_no: Dict[int, PageData],
    warnings: List[str],
    settings: Settings,
) -> Tuple[Optional[int], float, Optional[float], float]:
    """Compute evidence_score & value_score, correcting page if evidence matches elsewhere."""
    assert fld.value is not None
    default_page = doc_pages[0].page_no
    claimed_no = fld.page if (fld.page in page_by_no) else default_page
    claimed_page = page_by_no[claimed_no]

    ev_score: Optional[float] = None
    resolved_page = claimed_page

    if fld.evidence and fld.evidence.strip():
        ev_score = _fuzzy_partial(fld.evidence, claimed_page.text)
        if ev_score < 0.60 and len(doc_pages) > 1:
            best_other: Optional[PageData] = None
            best_other_score = ev_score
            for cand_page in doc_pages:
                if cand_page.page_no == claimed_no:
                    continue
                sc = _fuzzy_partial(fld.evidence, cand_page.text)
                if sc >= 0.60 and sc > best_other_score:
                    best_other_score = sc
                    best_other = cand_page
            if best_other is not None:
                warnings.append(
                    f"Field '{fname}': page_corrected from {claimed_no} to {best_other.page_no}."
                )
                resolved_page = best_other
                ev_score = best_other_score

    val_score = _value_grounding_score(fld.value, schema_field, resolved_page.text, fld.evidence)

    # Also check alternate pages if value isn't found on claimed_page when multiple pages exist
    if val_score < settings.grounding_min_value_score and len(doc_pages) > 1:
        for cand_page in doc_pages:
            if cand_page.page_no == resolved_page.page_no:
                continue
            alt_val_score = _value_grounding_score(fld.value, schema_field, cand_page.text, fld.evidence)
            if alt_val_score >= settings.grounding_min_value_score:
                warnings.append(
                    f"Field '{fname}': page_corrected from {resolved_page.page_no} to {cand_page.page_no}."
                )
                resolved_page = cand_page
                val_score = alt_val_score
                if fld.evidence and fld.evidence.strip():
                    ev_score = _fuzzy_partial(fld.evidence, resolved_page.text)
                break

    if ev_score is not None:
        grounding = clamp01(0.5 * ev_score + 0.5 * val_score)
    else:
        grounding = clamp01(0.8 * val_score)

    return resolved_page.page_no, grounding, ev_score, val_score


def _parse_iso_if_valid(fld: Optional[ExtractedField]) -> Optional[str]:
    """Return YYYY-MM-DD if normalized_value is already strict ISO date."""
    if fld is None or fld.normalized_value is None:
        return None
    s = str(fld.normalized_value).strip()
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else None


def _run_cross_field_checks(
    doc: DocumentExtraction,
    warnings: List[str],
) -> Tuple[List[ValidationCheck], Set[str], Set[int]]:
    """Execute Section 8.2 arithmetic and cross-field date checks for a document."""
    checks: List[ValidationCheck] = []
    failed_fields: Set[str] = set()
    failed_line_rows: Set[int] = set()

    fields = doc.fields
    dt = doc.document_type

    def _num(name: str) -> Optional[float]:
        fld = fields.get(name)
        if fld is None or fld.value is None:
            return None
        return parse_amount(str(fld.normalized_value if fld.normalized_value is not None else fld.value))

    if dt in {"invoice", "purchase_order"}:
        # 1. Row-level quantity * unit_price == amount
        if not doc.line_items:
            checks.append(
                ValidationCheck(
                    name="row_qty_times_unit_price",
                    passed=None,
                    detail="Line items missing; cannot check quantity * unit_price per row.",
                )
            )
            checks.append(
                ValidationCheck(
                    name="line_items_sum_matches_subtotal",
                    passed=None,
                    detail="Line items missing; cannot compare line items sum to subtotal.",
                )
            )
        else:
            checked_rows = 0
            bad_rows: List[int] = []
            for item in doc.line_items:
                qty = parse_amount(item.cells.get("quantity"))
                price = parse_amount(item.cells.get("unit_price"))
                amt = parse_amount(item.cells.get("amount"))
                if qty is not None and price is not None and amt is not None:
                    checked_rows += 1
                    if not _within_tolerance(qty * price, amt):
                        bad_rows.append(item.row)
                        failed_line_rows.add(item.row)
            if checked_rows == 0:
                checks.append(
                    ValidationCheck(
                        name="row_qty_times_unit_price",
                        passed=None,
                        detail="No line item rows had quantity, unit_price, and amount together.",
                    )
                )
            elif bad_rows:
                msg = f"quantity * unit_price mismatch on row(s) {bad_rows}."
                checks.append(
                    ValidationCheck(
                        name="row_qty_times_unit_price",
                        passed=False,
                        detail=msg,
                    )
                )
                warnings.append(f"Arithmetic check failed: {msg}")
            else:
                checks.append(
                    ValidationCheck(
                        name="row_qty_times_unit_price",
                        passed=True,
                        detail=f"Verified quantity * unit_price == amount across {checked_rows} row(s).",
                    )
                )

            # 2. Sum(line_items.amount) == subtotal
            sub_val = _num("subtotal")
            row_amounts = [parse_amount(li.cells.get("amount")) for li in doc.line_items]
            if sub_val is None:
                checks.append(
                    ValidationCheck(
                        name="line_items_sum_matches_subtotal",
                        passed=None,
                        detail="Subtotal missing or unparseable; skipped sum vs subtotal.",
                    )
                )
            elif any(a is None for a in row_amounts):
                checks.append(
                    ValidationCheck(
                        name="line_items_sum_matches_subtotal",
                        passed=None,
                        detail="Some line items lack a numeric amount; skipped sum vs subtotal.",
                    )
                )
            else:
                line_sum = sum(a for a in row_amounts if a is not None)
                ok = _within_tolerance(line_sum, sub_val)
                checks.append(
                    ValidationCheck(
                        name="line_items_sum_matches_subtotal",
                        passed=ok,
                        detail=f"sum(line amounts)={line_sum:.2f} vs subtotal={sub_val:.2f}",
                    )
                )
                if not ok:
                    failed_fields.add("subtotal")
                    warnings.append(
                        f"Arithmetic check failed: line_items sum {line_sum:.2f} != subtotal {sub_val:.2f}."
                    )

        # 3. subtotal + tax_total - discount_total + shipping_charges == total_amount
        sub_val = _num("subtotal")
        tot_val = _num("total_amount")
        if sub_val is None or tot_val is None:
            checks.append(
                ValidationCheck(
                    name="totals_reconcile",
                    passed=None,
                    detail="Subtotal or total_amount missing; skipped grand total reconciliation.",
                )
            )
        else:
            tax_val = _num("tax_total") or 0.0
            disc_val = _num("discount_total") or 0.0
            ship_val = _num("shipping_charges") or 0.0
            expected = sub_val + tax_val - disc_val + ship_val
            ok = _within_tolerance(expected, tot_val)
            involved = [
                k
                for k in ("subtotal", "tax_total", "discount_total", "shipping_charges", "total_amount")
                if k in fields and fields[k].value is not None
            ]
            checks.append(
                ValidationCheck(
                    name="totals_reconcile",
                    passed=ok,
                    detail=f"{sub_val:.2f} + {tax_val:.2f} - {disc_val:.2f} + {ship_val:.2f} = {expected:.2f} vs total_amount={tot_val:.2f}",
                )
            )
            if not ok:
                failed_fields.update(involved)
                warnings.append(
                    f"Arithmetic check failed: expected total {expected:.2f} != total_amount {tot_val:.2f}."
                )

        # 4. Date ordering
        if dt == "invoice":
            d_inv = _parse_iso_if_valid(fields.get("invoice_date"))
            d_due = _parse_iso_if_valid(fields.get("due_date"))
            if d_inv and d_due:
                ok = d_due >= d_inv
                checks.append(
                    ValidationCheck(
                        name="due_date_after_invoice_date",
                        passed=ok,
                        detail=f"due_date={d_due} vs invoice_date={d_inv}",
                    )
                )
                if not ok:
                    failed_fields.update({"invoice_date", "due_date"})
                    warnings.append(f"Date order check failed: due_date {d_due} < invoice_date {d_inv}.")
        else:
            d_po = _parse_iso_if_valid(fields.get("po_date"))
            d_del = _parse_iso_if_valid(fields.get("delivery_date"))
            if d_po and d_del:
                ok = d_del >= d_po
                checks.append(
                    ValidationCheck(
                        name="delivery_date_after_po_date",
                        passed=ok,
                        detail=f"delivery_date={d_del} vs po_date={d_po}",
                    )
                )
                if not ok:
                    failed_fields.update({"po_date", "delivery_date"})
                    warnings.append(f"Date order check failed: delivery_date {d_del} < po_date {d_po}.")

    elif dt == "grn":
        if not doc.line_items:
            checks.append(
                ValidationCheck(
                    name="grn_qty_reconcile",
                    passed=None,
                    detail="Line items missing; cannot verify accepted + rejected == received quantity.",
                )
            )
        else:
            checked_rows = 0
            bad_rows = []
            for item in doc.line_items:
                recd = parse_amount(item.cells.get("received_quantity"))
                acc = parse_amount(item.cells.get("accepted_quantity"))
                rej = parse_amount(item.cells.get("rejected_quantity"))
                if recd is not None and (acc is not None or rej is not None):
                    checked_rows += 1
                    lhs = (acc or 0.0) + (rej or 0.0)
                    if not _within_tolerance(lhs, recd):
                        bad_rows.append(item.row)
                        failed_line_rows.add(item.row)
            if checked_rows == 0:
                checks.append(
                    ValidationCheck(
                        name="grn_qty_reconcile",
                        passed=None,
                        detail="No GRN line items had received plus accepted/rejected quantities.",
                    )
                )
            elif bad_rows:
                msg = f"accepted + rejected != received on row(s) {bad_rows}."
                checks.append(
                    ValidationCheck(name="grn_qty_reconcile", passed=False, detail=msg)
                )
                warnings.append(f"Arithmetic check failed: {msg}")
            else:
                checks.append(
                    ValidationCheck(
                        name="grn_qty_reconcile",
                        passed=True,
                        detail=f"Verified accepted + rejected == received across {checked_rows} row(s).",
                    )
                )

    elif dt == "bill_of_exchange":
        fig_fld = fields.get("amount_figures")
        wrd_fld = fields.get("amount_words")
        if fig_fld and fig_fld.value and wrd_fld and wrd_fld.value:
            fig_val = _num("amount_figures")
            wrd_val = words_to_number(wrd_fld.value)
            if fig_val is None or wrd_val is None:
                checks.append(
                    ValidationCheck(
                        name="amount_figures_matches_words",
                        passed=None,
                        detail="Could not numerically parse amount_figures or amount_words.",
                    )
                )
            else:
                ok = _within_tolerance(fig_val, wrd_val)
                checks.append(
                    ValidationCheck(
                        name="amount_figures_matches_words",
                        passed=ok,
                        detail=f"amount_figures={fig_val:.2f} vs amount_words={wrd_val:.2f}",
                    )
                )
                if not ok:
                    failed_fields.update({"amount_figures", "amount_words"})
                    warnings.append(
                        f"Arithmetic check failed: amount_figures {fig_val:.2f} != amount_words {wrd_val:.2f}."
                    )

        d_issue = _parse_iso_if_valid(fields.get("issue_date"))
        d_mat = _parse_iso_if_valid(fields.get("maturity_date"))
        if d_issue and d_mat:
            ok = d_mat >= d_issue
            checks.append(
                ValidationCheck(
                    name="maturity_after_issue_date",
                    passed=ok,
                    detail=f"maturity_date={d_mat} vs issue_date={d_issue}",
                )
            )
            if not ok:
                failed_fields.update({"issue_date", "maturity_date"})
                warnings.append(
                    f"Date order check failed: maturity_date {d_mat} < issue_date {d_issue}."
                )

    return checks, failed_fields, failed_line_rows


def _build_header_aliases(schema: DocumentSchema) -> Dict[str, List[str]]:
    """Map header field name to its normalized name and KB synonyms."""
    aliases: Dict[str, List[str]] = {}
    for sf in schema.fields:
        if sf.section == FieldSection.header:
            aliases[sf.name] = [sf.name.replace("_", " "), *sf.synonyms]
    return aliases


def apply_guardrails(
    documents: Sequence[DocumentExtraction],
    groups: Sequence[DocumentGroup],
    kb: SchemaKB,
    settings: Settings,
) -> List[DocumentExtraction]:
    """Validate, ground, normalize, score, and flag every DocumentExtraction."""
    kb.ensure_loaded()
    group_by_index = {g.doc_index: g for g in groups}
    validated_docs: List[DocumentExtraction] = []

    for doc in documents:
        group = group_by_index.get(doc.document_index)
        warnings = list(doc.warnings)
        schema = kb.get_schema(doc.document_type)

        if doc.document_type == "unknown" or schema is None or group is None or not group.pages:
            doc_copy = doc.model_copy(deep=True)
            doc_copy.needs_review = True
            validated_docs.append(doc_copy)
            continue

        doc_pages = group.pages
        page_by_no = {p.page_no: p for p in doc_pages}
        doc_texts = [p.text for p in doc_pages]

        # Prompt-injection warning propagation onto DocumentExtraction.warnings if missing
        for pg in doc_pages:
            _, inj_flagged = sanitize_untrusted_text(pg.text)
            if inj_flagged and not any("possible_prompt_injection" in w for w in warnings):
                warnings.append(f"Page {pg.page_no}: possible_prompt_injection detected.")

        schema_by_header: Dict[str, SchemaField] = {
            f.name: f for f in schema.fields if f.section == FieldSection.header
        }
        header_aliases = _build_header_aliases(schema)

        date_values = [
            f.value
            for fname, f in doc.fields.items()
            if fname in schema_by_header and schema_by_header[fname].value_type == ValueType.date
        ]
        raw_field_values = {fname: f.value for fname, f in doc.fields.items()}
        inferred_dayfirst = infer_document_dayfirst(date_values, doc_texts, raw_field_values)

        rejected: List[RejectedField] = list(doc.rejected_fields)
        # Per-field intermediate state so arithmetic checks can apply -0.15 before final status
        pending_header: Dict[str, Dict[str, Any]] = {}
        new_fields: Dict[str, ExtractedField] = {}

        for fname, orig_fld in doc.fields.items():
            sf = schema_by_header.get(fname)
            if orig_fld.value is None or str(orig_fld.value).strip() == "":
                new_fields[fname] = orig_fld.model_copy(
                    update={
                        "value": None,
                        "normalized_value": None,
                        "confidence": 0.0,
                        "status": FieldStatus.missing,
                        "checks": {},
                    }
                )
                continue

            raw_val = str(orig_fld.value).strip()
            resolved_page_no, grounding, ev_score, val_score = _resolve_field_grounding(
                fname=fname,
                fld=orig_fld,
                schema_field=sf,
                doc_pages=doc_pages,
                page_by_no=page_by_no,
                warnings=warnings,
                settings=settings,
            )

            checks_dict: Dict[str, Any] = {
                "value_score": round(val_score, 4),
                "grounding": round(grounding, 4),
            }
            if ev_score is not None:
                checks_dict["evidence_score"] = round(ev_score, 4)

            if val_score < settings.grounding_min_value_score:
                checks_dict["value_grounded"] = False
                reason = f"value_score={val_score:.2f} < {settings.grounding_min_value_score:.2f}"
                rejected.append(
                    RejectedField(name=fname, raw_llm_value=raw_val, reason=reason)
                )
                warnings.append(f"Rejected ungrounded field '{fname}' ({reason}).")
                new_fields[fname] = orig_fld.model_copy(
                    update={
                        "value": None,
                        "normalized_value": None,
                        "confidence": 0.0,
                        "status": FieldStatus.rejected_ungrounded,
                        "page": resolved_page_no,
                        "bbox": None,
                        "checks": checks_dict,
                    }
                )
                continue

            checks_dict["value_grounded"] = True
            norm_val, format_valid, ambiguous_date, ambiguous_currency = _validate_and_normalize(
                raw_val,
                sf,
                inferred_dayfirst,
                doc_texts=doc_texts,
                field_values=raw_field_values,
            )
            checks_dict["format_valid"] = format_valid
            if ambiguous_date:
                checks_dict["ambiguous_date"] = True
                warnings.append(f"Field '{fname}': ambiguous_date ({raw_val}).")
            if ambiguous_currency:
                checks_dict["ambiguous_currency_symbol"] = True
                warnings.append(f"Field '{fname}': ambiguous_currency_symbol ({raw_val}).")

            label_ok, detected_lbl, better_field = _check_label_consistency(
                fname, orig_fld.evidence, raw_val, header_aliases
            )
            if not label_ok:
                checks_dict["label_consistent"] = False
                warnings.append(
                    f"Field '{fname}' label '{detected_lbl}' matches '{better_field}' better (label_consistent=false)."
                )
            elif detected_lbl is not None:
                checks_dict["label_consistent"] = True

            bbox = (
                _find_bbox_for_value(raw_val, page_by_no.get(resolved_page_no))
                if resolved_page_no is not None
                else None
            )

            base_fld = orig_fld.model_copy(
                update={
                    "value": raw_val,
                    "normalized_value": norm_val,
                    "page": resolved_page_no,
                    "bbox": bbox,
                    "checks": checks_dict,
                }
            )
            new_fields[fname] = base_fld
            pending_header[fname] = {
                "llm_confidence": orig_fld.confidence,
                "grounding": grounding,
                "format_valid": format_valid,
                "label_consistent": label_ok,
                "ambiguous_date": ambiguous_date,
            }

        # Discovered fields: ground + normalize + score too
        new_discovered: Dict[str, ExtractedField] = {}
        for dname, orig_dfld in doc.discovered_fields.items():
            if orig_dfld.value is None or str(orig_dfld.value).strip() == "":
                continue
            raw_dval = str(orig_dfld.value).strip()
            resolved_page_no, grounding, ev_score, val_score = _resolve_field_grounding(
                fname=dname,
                fld=orig_dfld,
                schema_field=None,
                doc_pages=doc_pages,
                page_by_no=page_by_no,
                warnings=warnings,
                settings=settings,
            )
            dchecks: Dict[str, Any] = {
                "value_score": round(val_score, 4),
                "grounding": round(grounding, 4),
            }
            if ev_score is not None:
                dchecks["evidence_score"] = round(ev_score, 4)

            if val_score < settings.grounding_min_value_score:
                dchecks["value_grounded"] = False
                reason = f"value_score={val_score:.2f} < {settings.grounding_min_value_score:.2f}"
                rejected.append(
                    RejectedField(name=f"discovered.{dname}", raw_llm_value=raw_dval, reason=reason)
                )
                warnings.append(f"Rejected ungrounded discovered field '{dname}' ({reason}).")
                continue

            dchecks["value_grounded"] = True
            dnorm, dfmt, damb, _ = _validate_and_normalize(
                raw_dval, None, inferred_dayfirst, doc_texts=doc_texts, field_values=raw_field_values
            )
            dchecks["format_valid"] = dfmt
            dconf = compute_field_confidence(
                llm_confidence=orig_dfld.confidence,
                grounding=grounding,
                format_valid=dfmt,
                ambiguous_date=damb,
            )
            dstatus = assign_field_status(raw_dval, dconf, settings)
            dbbox = (
                _find_bbox_for_value(raw_dval, page_by_no.get(resolved_page_no))
                if resolved_page_no is not None
                else None
            )
            new_discovered[dname] = orig_dfld.model_copy(
                update={
                    "value": raw_dval,
                    "normalized_value": dnorm,
                    "confidence": dconf,
                    "status": dstatus,
                    "page": resolved_page_no,
                    "bbox": dbbox,
                    "checks": dchecks,
                }
            )

        # Ground line item rows and verify evidence contiguity & vertical row-band alignment
        grounded_line_items: List[ExtractedLineItem] = []
        for item in doc.line_items:
            pg_obj = page_by_no.get(item.page or doc_pages[0].page_no) or doc_pages[0]
            prev_pg = page_by_no.get(pg_obj.page_no - 1)
            next_pg = page_by_no.get(pg_obj.page_no + 1)
            row_text = pg_obj.text
            if item.evidence and "\n" in item.evidence:
                parts_txt = []
                if prev_pg is not None:
                    parts_txt.append(prev_pg.text)
                parts_txt.append(pg_obj.text)
                if next_pg is not None:
                    parts_txt.append(next_pg.text)
                row_text = "\n".join(parts_txt)
            ev_s = _fuzzy_partial(item.evidence, row_text) if item.evidence else None
            cell_scores = [
                _value_grounding_score(str(v), None, row_text)
                for v in item.cells.values()
                if v is not None and str(v).strip()
            ]
            avg_cell = sum(cell_scores) / len(cell_scores) if cell_scores else 0.0
            row_grounding = (
                clamp01(0.5 * ev_s + 0.5 * avg_cell) if ev_s is not None else clamp01(avg_cell)
            )
            row_conf = clamp01(0.5 * item.confidence + 0.5 * row_grounding)
            grounded_line_items.append(
                item.model_copy(update={"page": pg_obj.page_no, "confidence": row_conf})
            )

        grounded_line_items = _check_line_item_rows_alignment(
            grounded_line_items,
            page_by_no=page_by_no,
            default_page=doc_pages[0],
            warnings=warnings,
        )
        _check_line_items_fragmented(grounded_line_items, warnings)

        # Cross-field & arithmetic checks
        doc_for_checks = doc.model_copy(
            update={"fields": new_fields, "line_items": grounded_line_items}
        )
        checks_list, failed_arith_fields, failed_line_rows = _run_cross_field_checks(
            doc_for_checks, warnings
        )

        # Penalize line items involved in failed row arithmetic checks
        if failed_line_rows:
            grounded_line_items = [
                (
                    li.model_copy(update={"confidence": clamp01(li.confidence - 0.15)})
                    if li.row in failed_line_rows
                    else li
                )
                for li in grounded_line_items
            ]

        # Final confidence & status calculation for every canonical header field
        missing_required: List[str] = []
        low_confidence_fields: List[str] = []
        required_headers = {
            f.name for f in schema.fields if f.section == FieldSection.header and f.required
        }

        for fname, fld in new_fields.items():
            if fname in pending_header:
                info = pending_header[fname]
                arith_bad = fname in failed_arith_fields
                fld.checks["arithmetic_passed"] = not arith_bad
                conf = compute_field_confidence(
                    llm_confidence=info["llm_confidence"],
                    grounding=info["grounding"],
                    format_valid=info["format_valid"],
                    arithmetic_failed=arith_bad,
                    label_consistent=info["label_consistent"],
                    ambiguous_date=info["ambiguous_date"],
                )
                status = assign_field_status(
                    value=fld.value,
                    confidence=conf,
                    settings=settings,
                    rejected=False,
                    label_consistent=info["label_consistent"],
                )
                fld.confidence = conf
                fld.status = status
                if status == FieldStatus.low_confidence and fname not in low_confidence_fields:
                    low_confidence_fields.append(fname)
            elif fld.status in {FieldStatus.missing, FieldStatus.rejected_ungrounded}:
                if fname in required_headers and fname not in missing_required:
                    missing_required.append(fname)

        for k1, k2, kind in find_duplicate_evidence_or_bbox_pairs(new_fields):
            warnings.append(
                f"duplicate_citation: fields '{k1}' and '{k2}' share the same {kind} span."
            )

        updated_doc = doc.model_copy(
            update={
                "fields": new_fields,
                "discovered_fields": new_discovered,
                "line_items": grounded_line_items,
                "missing_required_fields": missing_required,
                "low_confidence_fields": low_confidence_fields,
                "rejected_fields": rejected,
                "validation": ValidationResult(checks=checks_list),
                "warnings": warnings,
            }
        )
        updated_doc.needs_review = compute_needs_review(updated_doc, checks_list, settings)
        validated_docs.append(updated_doc)

    return validated_docs

"""PDF validation, per-page text/image triage, and page rendering."""

from __future__ import annotations

import logging
from pathlib import Path
import re
import time
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import pymupdf

from app.config import Settings, get_settings
from app.models import PageData, PageMode, PreprocessingInfo, WordBox
from app.preprocess import MAX_LLM_IMAGE_SIDE, cap_longest_side, preprocess_page
from app.utils import check_deadline, cleanup_old_debug_dirs

logger = logging.getLogger("intellidocs.ingest")


class IngestError(Exception):
    """Raised when an uploaded PDF fails validation or cannot be opened."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _render_page_bgr(page: pymupdf.Page, dpi: int) -> np.ndarray:
    """Render a PyMuPDF page to an OpenCV BGR NumPy array."""
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def _encode_png(bgr: np.ndarray) -> bytes:
    """Encode a BGR NumPy array as PNG bytes."""
    ok, enc = cv2.imencode(".png", bgr)
    if not ok:
        raise RuntimeError("Failed to encode rendered page as PNG")
    return enc.tobytes()


def _extract_native_words(page: pymupdf.Page) -> List[WordBox]:
    """Extract normalized [0, 1] word bounding boxes from a digital PDF page."""
    rect = page.rect
    pw = float(rect.width) if rect.width > 0 else 1.0
    ph = float(rect.height) if rect.height > 0 else 1.0
    words: List[WordBox] = []
    for entry in page.get_text("words"):
        x0, y0, x1, y1, word_text = float(entry[0]), float(entry[1]), float(entry[2]), float(entry[3]), str(entry[4]).strip()
        if not word_text:
            continue
        words.append(
            WordBox(
                text=word_text,
                bbox=[
                    round(max(0.0, min(1.0, x0 / pw)), 4),
                    round(max(0.0, min(1.0, y0 / ph)), 4),
                    round(max(0.0, min(1.0, x1 / pw)), 4),
                    round(max(0.0, min(1.0, y1 / ph)), 4),
                ],
                confidence=1.0,
            )
        )
    return words


_TABLE_HEADER_TERMS = {
    "item", "items", "description", "particulars", "product", "products", "service", "services",
    "qty", "quantity", "unit", "units", "uom", "measure", "rate", "price", "cost",
    "tax", "vat", "gst", "hsn", "sac", "amount", "total", "value", "ordered",
    "received", "accepted", "rejected", "remarks", "condition", "code", "part", "sku",
}
_TABLE_HEADER_RE = re.compile(
    r"\b(?:" + "|".join(sorted(_TABLE_HEADER_TERMS)) + r")\b",
    re.IGNORECASE,
)
_NUMERIC_CURRENCY_WORD_RE = re.compile(
    r"^(?:[€$£₹]|eur|usd|inr|gbp|chf|cad|aud|sek|nok|dkk|kr|rs\.?)?[\d,.\-/]+%?(?:[€$£₹]|kr)?$",
    re.IGNORECASE,
)


def _looks_like_table_header(row: List[Tuple[float, float, float, float, str]]) -> bool:
    """Return True if a visual row contains >= 3 column-header terms across the line."""
    row_text = " ".join(s[4] for s in row)
    matches = {m.group(0).lower() for m in _TABLE_HEADER_RE.finditer(row_text)}
    if len(matches) >= 3:
        return True
    if len(row) >= 4 and sum(1 for s in row if ":" not in s[4] and len(s[4]) <= 24) >= 4 and len(matches) >= 2:
        return True
    return False


def _row_has_multi_col_baseline(row: List[Tuple[float, float, float, float, str]]) -> bool:
    """Return True when >= 3 distinct spans share a baseline across the page width."""
    if len(row) >= 3:
        return True
    if len(row) == 2 and (row[1][0] - row[0][2]) > 0.25 and ":" not in row[0][4] and ":" not in row[1][4]:
        # Wide-spaced non-label row where a right-aligned value sits far from a short left phrase
        if _is_numeric_or_currency_span(row[1][4]):
            return True
    return False


def _is_numeric_or_currency_span(text: str) -> bool:
    """Return True if text is mostly numeric, quantity, percentage, or currency tokens."""
    toks = [t.strip("()[]{}") for t in text.split() if t.strip("()[]{}")]
    if not toks:
        return False
    num_toks = sum(1 for t in toks if _NUMERIC_CURRENCY_WORD_RE.match(t))
    if num_toks / len(toks) >= 0.5 and any(ch.isdigit() for ch in text):
        return True
    digits = sum(1 for ch in text if ch.isdigit())
    letters = sum(1 for ch in text if ch.isalpha())
    return digits > 0 and digits >= letters


def _extract_column_ordered_text(
    page: pymupdf.Page,
    fallback_text: str,
    enabled: bool = True,
) -> str:
    """Order digital PDF lines cleanly, separating 2-column header/party blocks only."""
    rect = page.rect
    pw = float(rect.width) if rect.width > 0 else 1.0
    ph = float(rect.height) if rect.height > 0 else 1.0

    spans: List[Tuple[float, float, float, float, str]] = []
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for ln in block.get("lines", []):
            txt = "".join(str(sp.get("text", "")) for sp in ln.get("spans", [])).strip()
            if not txt:
                continue
            x0, y0, x1, y1 = ln.get("bbox", (0.0, 0.0, 0.0, 0.0))
            spans.append((x0 / pw, y0 / ph, x1 / pw, y1 / ph, txt))

    if not spans:
        return fallback_text.strip()

    spans.sort(key=lambda t: (round(t[1], 3), t[0]))
    rows: List[List[Tuple[float, float, float, float, str]]] = []
    for sp in spans:
        if rows and abs(sp[1] - rows[-1][0][1]) <= 0.008:
            rows[-1].append(sp)
        else:
            rows.append([sp])
    for row in rows:
        row.sort(key=lambda t: t[0])

    if not enabled:
        return "\n".join(" ".join(s[4] for s in r) for r in rows).strip() or fallback_text.strip()

    split_x = 0.49
    tol = 0.015

    def _split_two_col(
        row: List[Tuple[float, float, float, float, str]],
    ) -> Optional[Tuple[List[Tuple[float, float, float, float, str]], List[Tuple[float, float, float, float, str]]]]:
        if _row_has_multi_col_baseline(row) or _looks_like_table_header(row):
            return None
        if any(s[0] < split_x - tol and s[2] > split_x + tol for s in row):
            return None
        left = [s for s in row if s[2] <= split_x + tol]
        right = [s for s in row if s[0] >= split_x - tol]
        if len(left) + len(right) != len(row):
            return None
        if len(left) > 2 or len(right) > 2:
            return None
        return left, right

    out_lines: List[str] = []
    i = 0
    n = len(rows)
    in_table_region = False

    while i < n:
        if _looks_like_table_header(rows[i]):
            in_table_region = True

        if not in_table_region:
            lr0 = _split_two_col(rows[i])
            if lr0 is not None and lr0[0] and lr0[1]:
                j = i
                band: List[
                    Tuple[
                        List[Tuple[float, float, float, float, str]],
                        List[Tuple[float, float, float, float, str]],
                    ]
                ] = []
                while j < n:
                    if _looks_like_table_header(rows[j]):
                        break
                    lr = _split_two_col(rows[j])
                    if lr is None:
                        break
                    if j > i and (rows[j][0][1] - rows[j - 1][0][3]) > 0.014:
                        break
                    band.append(lr)
                    j += 1

                both_count = sum(1 for left, right in band if left and right)
                right_texts = [" ".join(s[4] for s in right) for _l, right in band if right]
                all_texts = right_texts + [" ".join(s[4] for s in left) for left, _r in band if left]
                right_num_share = (
                    sum(1 for t in right_texts if _is_numeric_or_currency_span(t)) / len(right_texts)
                    if right_texts
                    else 0.0
                )
                all_num_share = (
                    sum(1 for t in all_texts if _is_numeric_or_currency_span(t)) / len(all_texts)
                    if all_texts
                    else 0.0
                )
                if both_count >= 2 and right_num_share < 0.5 and all_num_share < 0.5:
                    for left, _right in band:
                        if left:
                            out_lines.append(" ".join(s[4] for s in left))
                    out_lines.append("")
                    for _left, right in band:
                        if right:
                            out_lines.append(" ".join(s[4] for s in right))
                    i = j
                    continue

        out_lines.append(" ".join(s[4] for s in rows[i]))
        i += 1

    ordered = "\n".join(out_lines).strip()
    return ordered or fallback_text.strip()


def _page_has_full_image(page: pymupdf.Page) -> bool:
    """Return True if an embedded raster image covers >= 70% of the PDF page."""
    page_area = float(page.rect.width * page.rect.height)
    if page_area <= 0:
        return False
    for info in page.get_image_info(xrefs=False):
        bbox = info.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        img_w = max(0.0, float(bbox[2]) - float(bbox[0]))
        img_h = max(0.0, float(bbox[3]) - float(bbox[1]))
        if (img_w * img_h) / page_area >= 0.70:
            return True
    return False


def is_text_page(raw_text: str, min_text_chars: int = 50) -> tuple[bool, float]:
    """Decide whether native page text is usable (length >= min_text_chars and alnum >= 0.5)."""
    stripped = raw_text.strip()
    if len(stripped) < min_text_chars:
        non_ws = [ch for ch in stripped if not ch.isspace()]
        alnum_share = (sum(1 for ch in non_ws if ch.isalnum()) / len(non_ws)) if non_ws else 0.0
        return False, alnum_share
    non_ws = [ch for ch in stripped if not ch.isspace()]
    if not non_ws:
        return False, 0.0
    alnum_share = sum(1 for ch in non_ws if ch.isalnum()) / len(non_ws)
    return alnum_share >= 0.5, alnum_share


def ingest_pdf(
    pdf_bytes: bytes,
    settings: Optional[Settings] = None,
    debug: bool = False,
    use_vision_for_text_pages: Optional[bool] = None,
    request_id: Optional[str] = None,
    timings_out: Optional[Dict[str, int]] = None,
    deadline: Optional[float] = None,
    timeout_s: float = 0.0,
    t_start: float = 0.0,
) -> List[PageData]:
    """Validate PDF bytes and triage each page into text mode or preprocessed image mode."""
    cfg = settings or get_settings()
    max_bytes = cfg.max_upload_mb * 1024 * 1024
    if len(pdf_bytes) > max_bytes:
        raise IngestError(
            status_code=413,
            detail=f"File size exceeds maximum limit of {cfg.max_upload_mb} MB.",
        )

    if not pdf_bytes.startswith(b"%PDF"):
        raise IngestError(
            status_code=400,
            detail="Invalid file: uploaded file does not start with %PDF.",
        )

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise IngestError(
            status_code=400,
            detail=f"Corrupt or unreadable PDF file: {exc}",
        ) from exc

    try:
        if doc.page_count == 0:
            raise IngestError(status_code=400, detail="PDF contains 0 pages.")
        if doc.page_count > cfg.max_pages:
            raise IngestError(
                status_code=400,
                detail=f"PDF has {doc.page_count} pages, exceeding limit of {cfg.max_pages}.",
            )

        debug_dir: Optional[Path] = None
        if debug:
            cleanup_old_debug_dirs(Path("debug_out"), max_age_hours=24)
            debug_dir = Path("debug_out") / (request_id or "manual")

        render_text_pages = (
            cfg.use_vision_for_text_pages
            if use_vision_for_text_pages is None
            else use_vision_for_text_pages
        )

        pages: List[PageData] = []
        preprocess_ms = 0
        for idx, page in enumerate(doc):
            check_deadline(
                deadline,
                request_id=request_id or "-",
                stage="ingest_and_preprocess",
                timeout_s=timeout_s,
                t_start=t_start,
            )
            page_no = idx + 1
            raw_text = page.get_text("text") or ""
            use_text, alnum_share = is_text_page(raw_text, min_text_chars=cfg.min_text_chars)
            has_full_img = _page_has_full_image(page)

            if use_text:
                text_poor = has_full_img and alnum_share < 0.70
                words = _extract_native_words(page)
                ordered_text = _extract_column_ordered_text(
                    page, raw_text, enabled=cfg.column_ordering
                )
                image_png: Optional[bytes] = None
                if render_text_pages or text_poor:
                    bgr = _render_page_bgr(page, dpi=cfg.render_dpi)
                    bgr = cap_longest_side(bgr, max_side=MAX_LLM_IMAGE_SIDE)
                    image_png = _encode_png(bgr)
                pages.append(
                    PageData(
                        page_no=page_no,
                        mode=PageMode.text,
                        text=ordered_text,
                        image_png=image_png,
                        words=words,
                        preprocessing=PreprocessingInfo(),
                        has_full_page_image=has_full_img,
                        text_quality_poor=text_poor,
                    )
                )
            else:
                t_prep = time.perf_counter()
                bgr = _render_page_bgr(page, dpi=cfg.render_dpi)
                prep = preprocess_page(bgr, page_no=page_no, debug_dir=debug_dir)
                preprocess_ms += int(round((time.perf_counter() - t_prep) * 1000))
                pages.append(
                    PageData(
                        page_no=page_no,
                        mode=PageMode.image,
                        text=prep.text,
                        image_png=prep.image_png,
                        words=prep.words,
                        preprocessing=prep.preprocessing,
                        has_full_page_image=has_full_img,
                        text_quality_poor=False,
                    )
                )

        if timings_out is not None:
            timings_out["preprocess"] = preprocess_ms
        return pages
    finally:
        doc.close()

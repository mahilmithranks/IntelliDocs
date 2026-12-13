"""OpenCV image preprocessing pipeline and RapidOCR text/box extraction."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import logging
from pathlib import Path
from typing import Any, List, Optional, Tuple

import cv2
import numpy as np

from app.models import PreprocessingInfo, WordBox

logger = logging.getLogger("intellidocs.preprocess")

MAX_LLM_IMAGE_SIDE = 2000
ORIENT_DOWNSCALE_SIDE = 1000


@dataclass
class PreprocessResult:
    """Output of preprocessing and OCR on one image-mode PDF page."""

    text: str
    image_png: bytes
    words: List[WordBox]
    preprocessing: PreprocessingInfo


def _create_rapidocr(use_cls: bool) -> Any:
    """Instantiate RapidOCR with onnxruntime or standard rapidocr fallback."""
    try:
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR(use_cls=use_cls)
    except ImportError:
        from rapidocr import RapidOCR

        return RapidOCR(use_cls=use_cls)


@lru_cache(maxsize=2)
def _get_ocr_orientation() -> Any:
    """Return cached RapidOCR instance with angle classifier disabled for upright voting."""
    return _create_rapidocr(use_cls=False)


@lru_cache(maxsize=2)
def _get_ocr_full() -> Any:
    """Return cached RapidOCR instance for final text and box recognition."""
    return _create_rapidocr(use_cls=True)


def warm_up_ocr_models() -> None:
    """Eagerly load both RapidOCR ONNX models and run a tiny dummy inference."""
    dummy = np.zeros((64, 64, 3), dtype=np.uint8)
    _get_ocr_orientation()(dummy)
    _get_ocr_full()(dummy)


def cap_longest_side(bgr: np.ndarray, max_side: int = MAX_LLM_IMAGE_SIDE) -> np.ndarray:
    """Downscale image proportionally if its longest side exceeds max_side pixels."""
    h, w = bgr.shape[:2]
    longest = max(h, w)
    if longest <= max_side or longest == 0:
        return bgr
    scale = max_side / float(longest)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)


def _rotate_90_cw(bgr: np.ndarray, degrees_cw: int) -> np.ndarray:
    """Rotate image clockwise by 0, 90, 180, or 270 degrees."""
    deg = degrees_cw % 360
    if deg == 90:
        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    if deg == 180:
        return cv2.rotate(bgr, cv2.ROTATE_180)
    if deg == 270:
        return cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return bgr


def detect_orientation(bgr: np.ndarray) -> Tuple[np.ndarray, int]:
    """Detect upright 0/90/180/270 rotation, short-circuiting if 0 deg is clearly upright."""
    small = cap_longest_side(bgr, max_side=ORIENT_DOWNSCALE_SIDE)
    ocr = _get_ocr_orientation()

    best_deg = 0
    best_score = -1.0

    for deg in (0, 90, 180, 270):
        candidate = _rotate_90_cw(small, deg)
        res, _ = ocr(candidate)
        if not res:
            score = 0.0
            horiz_count = 0
            mean_conf = 0.0
        else:
            horiz_conf = 0.0
            total_conf = 0.0
            horiz_count = 0
            for item in res:
                pts, _text, conf = item[0], item[1], float(item[2])
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                bw = max(xs) - min(xs)
                bh = max(ys) - min(ys)
                total_conf += conf
                if bw >= bh:
                    horiz_conf += conf
                    horiz_count += 1
            score = horiz_conf + 0.01 * total_conf
            mean_conf = total_conf / len(res)

        if score > best_score:
            best_score = score
            best_deg = deg

        # Fast-path: when 0 deg has plenty of high-confidence horizontal lines, skip 90/180/270
        if (
            deg == 0
            and len(res) >= 8
            and (horiz_count / len(res)) >= 0.80
            and mean_conf >= 0.88
        ):
            return bgr, 0

    if best_deg == 0:
        return bgr, 0
    return _rotate_90_cw(bgr, best_deg), best_deg


def estimate_skew_angle(bgr: np.ndarray) -> float:
    """Estimate small skew angle (degrees in [-15, 15]) from text-line blobs."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    if h < 40 or w < 40:
        return 0.0

    # Ignore outer margins so dark scanner borders do not dominate contours
    inner = gray[int(h * 0.06) : int(h * 0.94), int(w * 0.06) : int(w * 0.94)]
    clean = cv2.medianBlur(inner, 3)
    _, thresh = cv2.threshold(clean, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
    dilated = cv2.dilate(thresh, kernel, iterations=1)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    angles: List[float] = []
    weights: List[float] = []
    for cnt in contours:
        rect = cv2.minAreaRect(cnt)
        rw, rh = rect[1]
        ang = float(rect[2])
        if rw < rh:
            rw, rh = rh, rw
            ang += 90.0
        if ang > 45.0:
            ang -= 90.0
        elif ang < -45.0:
            ang += 90.0
        if rw > 50.0 and rw > rh * 2.0 and abs(ang) <= 15.0:
            angles.append(ang)
            weights.append(rw)

    if not angles:
        return 0.0

    order = np.argsort(angles)
    sorted_ang = np.array(angles)[order]
    sorted_wt = np.array(weights)[order]
    cum_wt = np.cumsum(sorted_wt)
    return float(sorted_ang[np.searchsorted(cum_wt, cum_wt[-1] / 2.0)])


def deskew_image(bgr: np.ndarray) -> Tuple[np.ndarray, float]:
    """Correct small page skew using affine rotation when |angle| >= 0.3 deg."""
    angle = estimate_skew_angle(bgr)
    if abs(angle) < 0.3 or abs(angle) > 15.0:
        return bgr, 0.0

    h, w = bgr.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        bgr,
        mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return rotated, round(angle, 2)


def remove_scanner_border(bgr: np.ndarray) -> Tuple[np.ndarray, bool]:
    """Crop dark scanner border if present, never removing more than 25% of page area."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    if h < 40 or w < 40:
        return bgr, False

    edge_strips = [gray[:10, :], gray[-10:, :], gray[:, :10], gray[:, -10:]]
    if min(float(strip.mean()) for strip in edge_strips) > 160.0:
        return bgr, False

    med = cv2.medianBlur(gray, 5)
    _, bright = cv2.threshold(med, 110, 255, cv2.THRESH_BINARY)
    opened = cv2.morphologyEx(bright, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    closed = cv2.morphologyEx(opened, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return bgr, False

    largest = max(contours, key=cv2.contourArea)
    x, y, cw, ch = cv2.boundingRect(largest)
    page_area = float(w * h)
    removed_frac = 1.0 - (cw * ch) / page_area
    if removed_frac < 0.015 or removed_frac > 0.25:
        return bgr, False

    pad = 3
    x0 = max(0, x + pad)
    y0 = max(0, y + pad)
    x1 = min(w, x + cw - pad)
    y1 = min(h, y + ch - pad)
    if x1 <= x0 or y1 <= y0:
        return bgr, False

    final_removed = 1.0 - ((x1 - x0) * (y1 - y0)) / page_area
    if final_removed > 0.25:
        return bgr, False

    return bgr[y0:y1, x0:x1].copy(), True


def enhance_contrast_and_denoise(bgr: np.ndarray) -> np.ndarray:
    """Apply light denoising and CLAHE contrast enhancement while preserving color."""
    denoised = cv2.fastNlMeansDenoisingColored(bgr, None, 3, 3, 7, 21)
    lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)
    merged = cv2.merge((l_enhanced, a_chan, b_chan))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def run_ocr(bgr: np.ndarray) -> Tuple[str, List[WordBox]]:
    """Run RapidOCR on a cleaned BGR image and return ordered text and normalized boxes."""
    h, w = bgr.shape[:2]
    if h == 0 or w == 0:
        return "", []

    ocr = _get_ocr_full()
    res, _ = ocr(bgr)
    if not res:
        return "", []

    items: List[Tuple[float, float, float, float, float, str, float]] = []
    for entry in res:
        pts, text, conf = entry[0], str(entry[1]).strip(), float(entry[2])
        if not text:
            continue
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        y_center = (y0 + y1) / 2.0
        box_h = max(1.0, y1 - y0)
        items.append((y_center, x0, y0, x1, y1, text, conf if conf <= 1.0 else conf / 100.0))

    if not items:
        return "", []

    # Sort top-to-bottom, then group nearby y-centers onto shared visual lines
    items.sort(key=lambda t: (t[0], t[1]))
    median_h = float(np.median([t[4] - t[2] for t in items]))
    line_tol = max(6.0, median_h * 0.55)

    lines: List[List[Tuple[float, float, float, float, float, str, float]]] = []
    for item in items:
        if not lines or abs(item[0] - lines[-1][0][0]) > line_tol:
            lines.append([item])
        else:
            lines[-1].append(item)

    text_lines: List[str] = []
    word_boxes: List[WordBox] = []

    for line in lines:
        line.sort(key=lambda t: t[1])
        text_lines.append(" ".join(t[5] for t in line))
        for _yc, x0, y0, x1, y1, text, conf in line:
            word_boxes.append(
                WordBox(
                    text=text,
                    bbox=[
                        round(max(0.0, min(1.0, x0 / float(w))), 4),
                        round(max(0.0, min(1.0, y0 / float(h))), 4),
                        round(max(0.0, min(1.0, x1 / float(w))), 4),
                        round(max(0.0, min(1.0, y1 / float(h))), 4),
                    ],
                    confidence=round(max(0.0, min(1.0, conf)), 4),
                )
            )

    return "\n".join(text_lines), word_boxes


def preprocess_page(
    bgr: np.ndarray,
    page_no: int,
    debug_dir: Optional[Path] = None,
) -> PreprocessResult:
    """Run orientation, deskew, border crop, denoise/CLAHE, resize, and OCR on one page."""
    if debug_dir is not None:
        debug_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(debug_dir / f"page_{page_no}_before.png"), bgr)

    working = bgr.copy()
    rotation_applied = 0
    deskew_angle = 0.0
    border_cropped = False

    try:
        working, rotation_applied = detect_orientation(working)
    except Exception as exc:
        logger.warning("Orientation detection failed on page %d: %s", page_no, exc)

    try:
        working, border_cropped = remove_scanner_border(working)
    except Exception as exc:
        logger.warning("Border removal failed on page %d: %s", page_no, exc)

    try:
        working, deskew_angle = deskew_image(working)
    except Exception as exc:
        logger.warning("Deskew failed on page %d: %s", page_no, exc)

    try:
        working = enhance_contrast_and_denoise(working)
    except Exception as exc:
        logger.warning("Denoise/CLAHE failed on page %d: %s", page_no, exc)

    try:
        working = cap_longest_side(working, max_side=MAX_LLM_IMAGE_SIDE)
    except Exception as exc:
        logger.warning("Resize cap failed on page %d: %s", page_no, exc)

    if debug_dir is not None:
        cv2.imwrite(str(debug_dir / f"page_{page_no}_after.png"), working)

    ok, enc = cv2.imencode(".png", working)
    if not ok:
        raise RuntimeError(f"Failed to PNG-encode preprocessed page {page_no}")
    image_png = enc.tobytes()

    text = ""
    words: List[WordBox] = []
    try:
        text, words = run_ocr(working)
    except Exception as exc:
        logger.warning("RapidOCR failed on page %d: %s", page_no, exc)

    return PreprocessResult(
        text=text,
        image_png=image_png,
        words=words,
        preprocessing=PreprocessingInfo(
            rotation_applied=rotation_applied,
            deskew_angle=deskew_angle,
            border_cropped=border_cropped,
        ),
    )

"""Convert clean digital PDFs into degraded image-only scanned PDFs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
import pymupdf


@dataclass
class PageNoiseProfile:
    """Seeded degradation parameters applied to a single rendered PDF page."""

    rot90_clockwise: int = 0       # 0, 90, 180, or 270
    skew_deg: float = 0.0          # small tilt, typically 3 to 12 deg
    blur_ksize: int = 0            # odd kernel size (0 = disabled, 3 or 5)
    speckle_prob: float = 0.0      # salt-and-pepper noise probability
    gaussian_sigma: float = 0.0    # additive Gaussian noise std dev
    contrast_alpha: float = 1.0    # < 1.0 reduces contrast
    brightness_beta: float = 0.0   # negative darkens, positive brightens
    add_border: bool = False       # black scanner border + edge shadow
    perspective: bool = False      # slight perspective warp
    jpeg_quality: int = 72         # JPEG compression quality (1..100)


def _apply_skew(img: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image by a small angle around its center with light paper fill."""
    if abs(angle_deg) < 0.05:
        return img
    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle_deg, 0.96)
    return cv2.warpAffine(
        img,
        mat,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(245, 245, 242),
    )


def _apply_perspective(img: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Apply a subtle perspective warp simulating a slightly skewed flatbed scan."""
    h, w = img.shape[:2]
    dx = w * 0.012
    dy = h * 0.012
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    dst = np.float32(
        [
            [rng.uniform(0, dx), rng.uniform(0, dy)],
            [w - 1 - rng.uniform(0, dx), rng.uniform(0, dy)],
            [w - 1 - rng.uniform(0, dx), h - 1 - rng.uniform(0, dy)],
            [rng.uniform(0, dx), h - 1 - rng.uniform(0, dy)],
        ]
    )
    mat = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(
        img,
        mat,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(235, 235, 235),
    )


def _apply_scanner_border(img: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Draw a realistic dark scanner frame and subtle paper-edge shadow."""
    out = img.copy()
    h, w = out.shape[:2]
    border = int(min(h, w) * rng.uniform(0.014, 0.022))
    # Dark outer scanner lid margin
    out[:border, :] = (28, 28, 30)
    out[h - border :, :] = (28, 28, 30)
    out[:, :border] = (28, 28, 30)
    out[:, w - border :] = (28, 28, 30)
    # Thin gray paper-edge shadow right inside the border
    cv2.rectangle(out, (border, border), (w - border - 1, h - border - 1), (130, 130, 130), 3)
    return out


def _apply_noise_and_blur(
    img: np.ndarray, profile: PageNoiseProfile, rng: np.random.Generator
) -> np.ndarray:
    """Apply blur, salt-and-pepper speckle, Gaussian noise, and contrast drop."""
    out = img.copy()

    if profile.blur_ksize and profile.blur_ksize >= 3:
        k = profile.blur_ksize if profile.blur_ksize % 2 == 1 else profile.blur_ksize + 1
        out = cv2.GaussianBlur(out, (k, k), 0)

    if profile.gaussian_sigma > 0:
        noise = rng.normal(0.0, profile.gaussian_sigma, size=out.shape)
        out = np.clip(out.astype(np.float32) + noise, 0, 255).astype(np.uint8)

    if profile.speckle_prob > 0:
        h, w = out.shape[:2]
        mask = rng.random((h, w))
        out[mask < (profile.speckle_prob / 2.0)] = (20, 20, 20)
        out[mask > 1.0 - (profile.speckle_prob / 2.0)] = (248, 248, 248)

    if profile.contrast_alpha != 1.0 or profile.brightness_beta != 0.0:
        # Blend toward light gray paper tone so text looks faded rather than clipped black
        faded = out.astype(np.float32) * profile.contrast_alpha + (
            255.0 * (1.0 - profile.contrast_alpha) * 0.72 + profile.brightness_beta
        )
        out = np.clip(faded, 0, 255).astype(np.uint8)

    return out


def _rotate_90_multiples(img: np.ndarray, rot90_clockwise: int) -> np.ndarray:
    """Rotate image by 0, 90, 180, or 270 degrees clockwise."""
    deg = rot90_clockwise % 360
    if deg == 90:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if deg == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if deg == 270:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return img


def _append_degraded_page(
    dst_doc: pymupdf.Document,
    page: pymupdf.Page,
    profile: PageNoiseProfile,
    rng: np.random.Generator,
    dpi: int,
    page_num: int,
) -> None:
    """Render one clean page, apply profile noise, and insert as an image-only page."""
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)

    if profile.perspective:
        bgr = _apply_perspective(bgr, rng)
    if abs(profile.skew_deg) >= 0.05:
        bgr = _apply_skew(bgr, profile.skew_deg)
    if profile.add_border:
        bgr = _apply_scanner_border(bgr, rng)
    bgr = _apply_noise_and_blur(bgr, profile, rng)
    bgr = _rotate_90_multiples(bgr, profile.rot90_clockwise)

    ok, enc = cv2.imencode(
        ".jpg",
        bgr,
        [int(cv2.IMWRITE_JPEG_QUALITY), int(profile.jpeg_quality)],
    )
    if not ok:
        raise RuntimeError(f"Failed to JPEG-encode noisy page {page_num}")

    h_out, w_out = bgr.shape[:2]
    w_pt = w_out * 72.0 / dpi
    h_pt = h_out * 72.0 / dpi
    new_page = dst_doc.new_page(width=w_pt, height=h_pt)
    new_page.insert_image(new_page.rect, stream=enc.tobytes())


def degrade_pdf(
    src_pdf: Path,
    dst_pdf: Path,
    profiles: List[PageNoiseProfile],
    seed: int,
    dpi: int = 200,
) -> None:
    """Render each page of src_pdf, degrade it, and write an image-only dst_pdf."""
    dst_pdf.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    src_doc = pymupdf.open(str(src_pdf))
    dst_doc = pymupdf.open()
    try:
        for idx, page in enumerate(src_doc):
            profile = profiles[idx] if idx < len(profiles) else profiles[-1]
            _append_degraded_page(dst_doc, page, profile, rng, dpi=dpi, page_num=idx + 1)
        dst_doc.save(str(dst_pdf), garbage=4, deflate=True)
    finally:
        src_doc.close()
        dst_doc.close()


def build_hybrid_pdf(
    src_pdf: Path,
    dst_pdf: Path,
    noisy_page_profiles: Dict[int, PageNoiseProfile],
    seed: int,
    dpi: int = 200,
) -> None:
    """Build a hybrid PDF keeping unlabelled pages digital and degrading specified 0-based pages."""
    dst_pdf.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    src_doc = pymupdf.open(str(src_pdf))
    dst_doc = pymupdf.open()
    try:
        for idx, page in enumerate(src_doc):
            if idx in noisy_page_profiles:
                _append_degraded_page(
                    dst_doc, page, noisy_page_profiles[idx], rng, dpi=dpi, page_num=idx + 1
                )
            else:
                dst_doc.insert_pdf(src_doc, from_page=idx, to_page=idx)
        dst_doc.save(str(dst_pdf), garbage=4, deflate=True)
    finally:
        src_doc.close()
        dst_doc.close()


def make_noisy_ground_truth(
    clean_gt: Dict[str, Any], noisy_filename: str, condition: str = "noisy"
) -> Dict[str, Any]:
    """Copy clean ground truth unchanged for a degraded PDF, updating file and condition."""
    import copy

    gt = copy.deepcopy(clean_gt)
    gt["file"] = noisy_filename
    gt["condition"] = condition
    return gt

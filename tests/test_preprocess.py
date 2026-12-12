"""Unit and integration tests for OpenCV preprocessing and RapidOCR."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from app.ingest import ingest_pdf
from app.models import PageMode
from app.preprocess import (
    deskew_image,
    detect_orientation,
    preprocess_page,
    remove_scanner_border,
)


def _make_synthetic_doc_image() -> np.ndarray:
    """Render a clean synthetic document image with crisp horizontal lines of text."""
    img = np.full((1200, 900, 3), 248, dtype=np.uint8)
    lines = [
        "PURCHASE ORDER PO-2026-4455",
        "Buyer: Northwind Manufacturing Ltd",
        "Supplier: Horizon Precision Parts",
        "Order Date: 14/03/2026",
        "Item: Industrial Servo Motor Qty 10",
        "Total Amount: USD 12500.00",
    ]
    y = 180
    for line in lines:
        cv2.putText(img, line, (90, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2)
        y += 95
    return img


@pytest.mark.slow
def test_orientation_and_skew_correction_on_synthetic_image() -> None:
    """A synthetic image rotated 90/180 deg and skewed 7 deg must be corrected."""
    base = _make_synthetic_doc_image()

    # Skew +7 deg, then rotate 90 deg clockwise (needs 270 deg CW to restore)
    h, w = base.shape[:2]
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), 7.0, 0.94)
    skewed = cv2.warpAffine(base, mat, (w, h), borderValue=(248, 248, 248))
    rot90 = cv2.rotate(skewed, cv2.ROTATE_90_CLOCKWISE)

    res90 = preprocess_page(rot90, page_no=1)
    assert res90.preprocessing.rotation_applied == 270
    assert abs(res90.preprocessing.deskew_angle) >= 4.0
    assert "PURCHASE" in res90.text.upper() or "NORTHWIND" in res90.text.upper()

    # Rotate 180 deg (needs 180 deg to restore)
    rot180 = cv2.rotate(base, cv2.ROTATE_180)
    upright180, deg180 = detect_orientation(rot180)
    assert deg180 == 180
    assert upright180.shape[:2] == base.shape[:2]


def test_deskew_skips_tiny_angles() -> None:
    """Deskew must not rotate an already-straight document."""
    base = _make_synthetic_doc_image()
    _, angle = deskew_image(base)
    assert abs(angle) < 0.5


def test_border_crop_never_exceeds_25_percent() -> None:
    """Border removal crops dark outer borders and refuses > 25% area loss."""
    # Case 1: Realistic 30px dark scanner border (~11% area) -> should crop
    base = _make_synthetic_doc_image()
    bordered = base.copy()
    bordered[:30, :] = 20
    bordered[-30:, :] = 20
    bordered[:, :30] = 20
    bordered[:, -30:] = 20
    cropped, did_crop = remove_scanner_border(bordered)
    assert did_crop is True
    removed_frac = 1.0 - (cropped.shape[0] * cropped.shape[1]) / float(base.shape[0] * base.shape[1])
    assert 0.01 < removed_frac <= 0.25

    # Case 2: Huge dark frame removing > 50% of page -> must be skipped
    huge_border = np.full((1200, 900, 3), 20, dtype=np.uint8)
    huge_border[300:900, 225:675] = 245
    not_cropped, did_crop_huge = remove_scanner_border(huge_border)
    assert did_crop_huge is False
    assert not_cropped.shape == huge_border.shape


@pytest.mark.slow
def test_noisy_rotated_samples_are_corrected() -> None:
    """Acceptance check: grn_noisy_01.pdf (90 CW -> 270) and boe_noisy_01.pdf (180 -> 180)."""
    grn_pages = ingest_pdf(Path("eval/dataset/pdfs/grn_noisy_01.pdf").read_bytes())
    assert len(grn_pages) == 1
    assert grn_pages[0].mode == PageMode.image
    assert grn_pages[0].preprocessing.rotation_applied == 270
    assert "GOODS RECEIVED" in grn_pages[0].text.upper()

    boe_pages = ingest_pdf(Path("eval/dataset/pdfs/boe_noisy_01.pdf").read_bytes())
    assert len(boe_pages) == 1
    assert boe_pages[0].mode == PageMode.image
    assert boe_pages[0].preprocessing.rotation_applied == 180
    assert "BILL OF EXCHANGE" in boe_pages[0].text.upper() or "DRAWER" in boe_pages[0].text.upper()

    po_pages = ingest_pdf(Path("eval/dataset/pdfs/po_noisy_01.pdf").read_bytes())
    assert len(po_pages) == 1
    assert po_pages[0].mode == PageMode.image
    assert po_pages[0].preprocessing.border_cropped is True
    assert abs(po_pages[0].preprocessing.deskew_angle) >= 2.0
    assert "P.O." in po_pages[0].text.upper() or "PURCHASE" in po_pages[0].text.upper()


def test_detect_orientation_short_circuits_upright_page(monkeypatch: Any) -> None:
    """Upright 0-deg pages with >=8 high-conf horizontal lines skip 90/180/270 OCR calls."""
    from app import preprocess as prep_mod

    calls: list[tuple[int, int]] = []

    def _fake_ocr_upright(img: np.ndarray) -> tuple[list[Any], None]:
        calls.append(img.shape[:2])
        boxes = [
            ([[[10, 10 + i * 30], [200, 10 + i * 30], [200, 25 + i * 30], [10, 25 + i * 30]], f"line {i}", 0.96])
            for i in range(10)
        ]
        return boxes, None

    monkeypatch.setattr(prep_mod, "_get_ocr_orientation", lambda: _fake_ocr_upright)
    dummy = np.full((800, 600, 3), 255, dtype=np.uint8)
    _out, deg = prep_mod.detect_orientation(dummy)
    assert deg == 0
    assert len(calls) == 1



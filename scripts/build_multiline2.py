"""Build the 6-document eval/multiline2/ dataset reproducing 2-line items, right-aligned Amount [EUR], and cross-page split items."""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import random
import tempfile
import textwrap
from typing import Any, Dict, List

from faker import Faker
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from scripts.generate_samples import (
    MARGIN,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    _d,
    _format_date,
    _format_intl_amount,
    _init_fonts,
    _make_catalog,
    _make_vat_id,
)
from scripts.make_noisy import PageNoiseProfile, degrade_pdf, make_noisy_ground_truth

_EURO_SYM = "\u20ac"


def _write_gt(gt_path: Path, payload: Dict[str, Any]) -> None:
    """Write formatted ground-truth JSON with LF line endings."""
    gt_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    gt_path.write_bytes(text.encode("utf-8"))


def _draw_multiline2_invoice(
    out_pdf: Path,
    seed: int,
    n_items: int,
    split_after_item_index: int | None,
    swap_party_cols: bool,
) -> Dict[str, Any]:
    """Generate one synthetic invoice with 2-line numbered rows, right-aligned Amount [EUR], and optional page-break split."""
    _init_fonts()
    from scripts import generate_samples as gs

    font_reg = gs._FONT_REG
    font_bold = gs._FONT_BOLD

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    fake = Faker()
    fake.seed_instance(seed)
    rng = random.Random(seed)

    currency = "EUR"
    inv_date = date(2026, rng.randint(1, 9), rng.randint(13, 25))
    due_date = inv_date + timedelta(days=rng.choice([15, 21, 30]))
    inv_num = f"INV-2026-{rng.randint(1000, 9999)}"
    vendor_name = fake.company()
    vendor_addr = f"{fake.street_address()}, {fake.city()} {fake.postcode()}"
    buyer_name = fake.company()
    buyer_addr = f"{fake.street_address()}, {fake.city()} {fake.postcode()}"
    vendor_tax = _make_vat_id(rng, currency)
    terms = rng.choice(["Net 30 Days", "Net 15 Days"])

    catalog = _make_catalog(rng)
    items: List[Dict[str, Any]] = []
    subtotal = Decimal("0.00")
    tax_rate = Decimal("10.00")
    tax_total = Decimal("0.00")

    for idx in range(n_items):
        _, desc, _, uom, base_price = catalog[idx % len(catalog)]
        part_code = f"{rng.randint(100, 999)}-{rng.randint(10, 99)}-{rng.randint(1000, 9999)}"
        qty = Decimal(rng.randint(2, 12))
        unit_price = _d(base_price / Decimal("80"))
        amount = _d(qty * unit_price)
        subtotal += amount
        tax_total += _d(amount * tax_rate / Decimal("100"))
        items.append(
            {
                "num": idx + 1,
                "part_code": part_code,
                "description": desc,
                "quantity": str(int(qty)),
                "unit": uom.lower(),
                "unit_price": f"{unit_price:.2f}",
                "amount": f"{amount:.2f}",
                "unit_price_disp": _format_intl_amount(unit_price, ""),
                "amount_disp": _format_intl_amount(amount, ""),
            }
        )

    total_amount = _d(subtotal + tax_total)

    c = canvas.Canvas(str(out_pdf), pagesize=A4)
    c.setTitle(f"Tax Invoice {inv_num}")

    c.setFont(font_bold, 15)
    c.drawString(MARGIN, PAGE_HEIGHT - 44, "TAX INVOICE")
    c.setFont(font_reg, 9.5)
    c.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 44, f"Invoice No: {inv_num}")

    y = PAGE_HEIGHT - 70
    left_x, right_x = MARGIN, 315
    v_x, b_x = (right_x, left_x) if swap_party_cols else (left_x, right_x)

    c.setFont(font_bold, 9)
    c.drawString(v_x, y, "Supplier:")
    c.drawString(b_x, y, "Buyer:")
    y -= 13
    c.setFont(font_reg, 9)
    c.drawString(v_x, y, vendor_name)
    c.drawString(b_x, y, buyer_name)
    v_lines = textwrap.wrap(vendor_addr, width=36)
    b_lines = textwrap.wrap(buyer_addr, width=36)
    for li in range(max(len(v_lines), len(b_lines))):
        y -= 11.5
        if li < len(v_lines):
            c.drawString(v_x, y, v_lines[li])
        if li < len(b_lines):
            c.drawString(b_x, y, b_lines[li])

    y -= 16
    c.drawString(
        MARGIN,
        y,
        f"Invoice Date: {_format_date(inv_date, 'us')}  |  Due Date: {_format_date(due_date, 'us')}",
    )
    y -= 13
    c.drawString(MARGIN, y, f"Currency: {currency}  |  Payment Terms: {terms}")
    y -= 13
    c.drawString(MARGIN, y, f"Tax ID: {vendor_tax}")

    def _draw_table_header(yy: float) -> float:
        c.setFillColor(colors.HexColor("#eef2f6"))
        c.rect(MARGIN, yy - 5, PAGE_WIDTH - 2 * MARGIN, 16, stroke=0, fill=1)
        c.setFillColor(colors.black)
        c.setFont(font_bold, 8.8)
        c.drawString(MARGIN + 4, yy, "# Product")
        c.drawString(MARGIN + 225, yy, "Qty / Unit")
        c.drawRightString(PAGE_WIDTH - MARGIN - 4, yy, f"Amount [{currency}]")
        return yy - 18

    y -= 20
    y = _draw_table_header(y)
    c.setFont(font_reg, 8.8)

    # Reserve enough space if splitting a row across pages so item split_after_item_index places line 1 at bottom of p1
    if split_after_item_index is not None:
        # Step neatly toward bottom margin so line 1 sits low on page 1
        y = min(y, 118.0 + (split_after_item_index + 1) * 32.0)
        # Keep items readable if header took slightly more vertical height
        if y > PAGE_HEIGHT - 195:
            y = PAGE_HEIGHT - 195

    current_page = 1
    row_pages: List[int] = []
    for idx, row in enumerate(items):
        if split_after_item_index is None and y < 120:
            c.showPage()
            current_page += 1
            c.setFont(font_bold, 9.5)
            c.drawString(MARGIN, PAGE_HEIGHT - 44, f"Invoice {inv_num} (Continued)")
            y = _draw_table_header(PAGE_HEIGHT - 66)
            c.setFont(font_reg, 8.8)

        # Line 1: numbered item name on left + right-aligned LINE TOTAL at right edge
        row_start_page = current_page
        c.setFont(font_bold, 8.8)
        c.drawString(MARGIN + 4, y, f"{row['num']}. {row['description']}")
        c.drawRightString(PAGE_WIDTH - MARGIN - 4, y, f"{_EURO_SYM} {row['amount_disp']}")

        if split_after_item_index is not None and idx == split_after_item_index:
            # Put line 2 of THIS EXACT item at top of Page 2 (cross-page split item!)
            c.showPage()
            current_page += 1
            y = PAGE_HEIGHT - 48
            c.setFont(font_reg, 8.4)
            c.drawString(MARGIN + 4, y, f"Invoice {inv_num} (Continued)")
            y = _draw_table_header(y - 20)
        else:
            y -= 12.5

        # Line 2: code, quantity, unit on left/middle + right-aligned UNIT PRICE at right edge
        c.setFont(font_reg, 8.5)
        c.drawString(MARGIN + 14, y, f"{row['part_code']}   {row['quantity']} {row['unit']}")
        c.drawRightString(PAGE_WIDTH - MARGIN - 4, y, f"{_EURO_SYM} {row['unit_price_disp']}")
        y -= 17

        row_pages.append(row_start_page)

    if y < 95:
        c.showPage()
        current_page += 1
        y = PAGE_HEIGHT - 60

    y -= 6
    c.setFont(font_reg, 9.2)
    c.drawRightString(PAGE_WIDTH - MARGIN - 4, y, f"Subtotal: {_EURO_SYM} {_format_intl_amount(subtotal, '')}")
    y -= 13
    c.drawRightString(PAGE_WIDTH - MARGIN - 4, y, f"Tax (10%): {_EURO_SYM} {_format_intl_amount(tax_total, '')}")
    y -= 14
    c.setFont(font_bold, 10)
    c.drawRightString(PAGE_WIDTH - MARGIN - 4, y, f"Total Amount: {_EURO_SYM} {_format_intl_amount(total_amount, '')}")
    c.save()

    all_pages = list(range(1, current_page + 1))
    totals_page = current_page

    gt_fields: Dict[str, Any] = {
        "invoice_number": inv_num,
        "invoice_date": inv_date.isoformat(),
        "due_date": due_date.isoformat(),
        "vendor_name": vendor_name,
        "vendor_address": vendor_addr,
        "vendor_tax_id": vendor_tax,
        "buyer_name": buyer_name,
        "buyer_address": buyer_addr,
        "buyer_tax_id": None,
        "po_reference": None,
        "currency": currency,
        "subtotal": f"{subtotal:.2f}",
        "tax_total": f"{tax_total:.2f}",
        "discount_total": None,
        "shipping_charges": None,
        "total_amount": f"{total_amount:.2f}",
        "amount_due": None,
        "payment_terms": terms,
        "bank_details": None,
    }
    field_pages = {
        k: (totals_page if k in ("subtotal", "tax_total", "total_amount") else (1 if v is not None else None))
        for k, v in gt_fields.items()
    }
    gt_line_items = [
        {
            "description": r["description"],
            "quantity": r["quantity"],
            "unit": r["unit"].rstrip("."),
            "unit_price": r["unit_price"],
            "amount": r["amount"],
        }
        for r in items
    ]
    return {
        "file": out_pdf.name,
        "condition": "clean",
        "documents": [
            {
                "document_type": "invoice",
                "pages": all_pages,
                "fields": gt_fields,
                "field_pages": field_pages,
                "discovered_fields": {},
                "line_items": gt_line_items,
                "line_item_pages": row_pages,
            }
        ],
    }


def build_multiline2_dataset(out_root: Path = Path("eval/multiline2"), seed: int = 8000) -> List[str]:
    """Build 6 synthetic two-line-item invoices (clean + noisy, with cross-page splits)."""
    pdfs_dir = out_root / "pdfs"
    gt_dir = out_root / "ground_truth"
    pdfs_dir.mkdir(parents=True, exist_ok=True)
    gt_dir.mkdir(parents=True, exist_ok=True)

    specs = [
        ("ml2_inv_clean_01", False, seed + 1, 7, None, False, []),
        ("ml2_inv_clean_02", False, seed + 2, 10, 4, False, []),
        ("ml2_inv_clean_03", False, seed + 3, 11, 5, True, []),
        (
            "ml2_inv_noisy_01",
            True,
            seed + 11,
            7,
            None,
            False,
            [
                PageNoiseProfile(rot90_clockwise=0, skew_deg=4.2, gaussian_sigma=3.5, contrast_alpha=0.90),
            ],
        ),
        (
            "ml2_inv_noisy_02",
            True,
            seed + 12,
            10,
            4,
            False,
            [
                PageNoiseProfile(rot90_clockwise=90, skew_deg=-3.6, add_border=True, gaussian_sigma=3.0),
                PageNoiseProfile(rot90_clockwise=0, skew_deg=3.1, gaussian_sigma=3.0),
            ],
        ),
        (
            "ml2_inv_noisy_03",
            True,
            seed + 13,
            11,
            5,
            True,
            [
                PageNoiseProfile(rot90_clockwise=180, skew_deg=2.8, gaussian_sigma=3.2),
                PageNoiseProfile(rot90_clockwise=0, skew_deg=-4.1, add_border=True, gaussian_sigma=3.0),
            ],
        ),
    ]

    built: List[str] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        for stem, is_noisy, s, n_items, split_idx, swap_cols, noise_profiles in specs:
            pdf_path = pdfs_dir / f"{stem}.pdf"
            gt_path = gt_dir / f"{stem}.json"
            if not is_noisy:
                gt = _draw_multiline2_invoice(pdf_path, s, n_items, split_idx, swap_cols)
            else:
                clean_tmp = tmp / f"{stem}_clean.pdf"
                clean_gt = _draw_multiline2_invoice(clean_tmp, s, n_items, split_idx, swap_cols)
                degrade_pdf(clean_tmp, pdf_path, noise_profiles, seed=s)
                gt = make_noisy_ground_truth(clean_gt, pdf_path.name)
            _write_gt(gt_path, gt)
            built.append(pdf_path.name)
    return built


def main() -> None:
    """CLI entry point for building eval/multiline2/."""
    parser = argparse.ArgumentParser(description="Build 6-PDF multiline2 regression suite.")
    parser.add_argument("--out", type=Path, default=Path("eval/multiline2"))
    parser.add_argument("--seed", type=int, default=8000)
    args = parser.parse_args()
    files = build_multiline2_dataset(args.out, args.seed)
    print(f"Built {len(files)} files in {args.out}: {files}")


if __name__ == "__main__":
    main()

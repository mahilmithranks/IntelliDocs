"""Build the 6-document eval/multiline/ dataset (two-line item rows + right-aligned amounts)."""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import random
import tempfile
from typing import Any, Dict, List, Tuple

from faker import Faker
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from scripts.generate_samples import (
    MARGIN,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    _FONT_BOLD,
    _FONT_REG,
    _RUPEE_SYMBOL,
    _d,
    _format_date,
    _format_indian_amount,
    _format_intl_amount,
    _init_fonts,
    _make_catalog,
    _make_gstin,
    _make_vat_id,
    _wrap_text,
)
from scripts.make_noisy import PageNoiseProfile, degrade_pdf, make_noisy_ground_truth


def _write_gt(gt_path: Path, payload: Dict[str, Any]) -> None:
    """Write formatted ground-truth JSON with LF line endings."""
    gt_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    gt_path.write_bytes(text.encode("utf-8"))


def _draw_multiline_doc(
    out_pdf: Path,
    doc_type: str,
    seed: int,
    currency: str,
    swap_party_cols: bool,
) -> Dict[str, Any]:
    """Generate one clean PDF with side-by-side parties and 2-line item rows + right-aligned amounts."""
    _init_fonts()
    from scripts import generate_samples as gs

    font_reg = gs._FONT_REG
    font_bold = gs._FONT_BOLD
    rupee_sym = gs._RUPEE_SYMBOL

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    fake = Faker()
    fake.seed_instance(seed)
    rng = random.Random(seed)

    is_indian = currency == "INR"
    sym = rupee_sym if is_indian else ("$" if currency == "USD" else "EUR ")
    fmt_amt = _format_indian_amount if is_indian else _format_intl_amount
    date_style = "indian" if is_indian else "us"

    doc_date = date(2026, rng.randint(1, 9), rng.randint(13, 25))  # unambiguous dates
    due_or_del_date = doc_date + timedelta(days=rng.choice([15, 21, 30]))

    doc_num = (
        f"INV-{rng.randint(2026, 2026)}-{rng.randint(1000, 9999)}"
        if doc_type == "invoice"
        else f"PO-{rng.randint(2026, 2026)}-{rng.randint(1000, 9999)}"
    )
    party_a_name = fake.company()  # Seller / Supplier
    party_a_addr = f"{fake.street_address()}, {fake.city()} {fake.postcode()}"
    party_b_name = fake.company()  # Buyer
    party_b_addr = f"{fake.street_address()}, {fake.city()} {fake.postcode()}"
    seller_tax = _make_gstin(rng) if is_indian else _make_vat_id(rng, currency)
    terms = rng.choice(["Net 30 Days", "Net 15 Days"])

    n_items = rng.randint(4, 6)
    catalog = _make_catalog(rng)
    items: List[Dict[str, Any]] = []
    subtotal = Decimal("0.00")
    tax_rate = Decimal("18.00") if is_indian else Decimal("10.00")
    tax_total = Decimal("0.00")

    for idx in range(n_items):
        code, desc, _hsn, uom, base_price = catalog[idx % len(catalog)]
        qty = Decimal(rng.randint(2, 14))
        unit_price = base_price if is_indian else _d(base_price / Decimal("80"))
        amount = _d(qty * unit_price)
        subtotal += amount
        tax_total += _d(amount * tax_rate / Decimal("100"))
        row_obj: Dict[str, Any] = {
            "description": desc,
            "quantity": str(int(qty)),
            "unit_price": f"{unit_price:.2f}",
            "amount": f"{amount:.2f}",
        }
        if doc_type == "invoice":
            row_obj["unit"] = uom
            row_obj["tax_rate"] = f"{tax_rate:.0f}%"
        else:
            row_obj["item_code"] = code
            row_obj["uom"] = uom
        items.append(row_obj)

    total_amount = _d(subtotal + tax_total)

    c = canvas.Canvas(str(out_pdf), pagesize=A4)
    y = PAGE_HEIGHT - MARGIN

    # Title bar
    c.setFillColor(colors.HexColor("#1B365D" if doc_type == "invoice" else "#1E4D3B"))
    c.rect(MARGIN, y - 30, PAGE_WIDTH - 2 * MARGIN, 30, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(font_bold, 15)
    title = "TAX INVOICE" if doc_type == "invoice" else "PURCHASE ORDER"
    c.drawString(MARGIN + 10, y - 20, title)
    c.setFont(font_bold, 10)
    num_lbl = "Invoice No" if doc_type == "invoice" else "PO Number"
    c.drawRightString(PAGE_WIDTH - MARGIN - 10, y - 20, f"{num_lbl}: {doc_num}")
    y -= 46

    # Side-by-side Buyer / Seller header block (tests column ordering preservation)
    left_title, left_name, left_addr = (
        ("Buyer:", party_b_name, party_b_addr)
        if swap_party_cols
        else ("Supplier:", party_a_name, party_a_addr)
    )
    right_title, right_name, right_addr = (
        ("Supplier:", party_a_name, party_a_addr)
        if swap_party_cols
        else ("Buyer:", party_b_name, party_b_addr)
    )

    c.setFillColor(colors.HexColor("#111111"))
    c.setFont(font_bold, 9.5)
    c.drawString(MARGIN, y, left_title)
    c.drawString(PAGE_WIDTH / 2 + 12, y, right_title)
    c.setFont(font_bold, 10)
    c.drawString(MARGIN, y - 13, left_name)
    c.drawString(PAGE_WIDTH / 2 + 12, y - 13, right_name)
    c.setFont(font_reg, 8.5)
    ly, ry = y - 25, y - 25
    for line in _wrap_text(c, left_addr, font_reg, 8.5, 215):
        c.drawString(MARGIN, ly, line)
        ly -= 11
    for line in _wrap_text(c, right_addr, font_reg, 8.5, 215):
        c.drawString(PAGE_WIDTH / 2 + 12, ry, line)
        ry -= 11

    y = min(ly, ry) - 12
    c.setFont(font_reg, 9)
    date_lbl = "Invoice Date" if doc_type == "invoice" else "PO Date"
    due_lbl = "Due Date" if doc_type == "invoice" else "Delivery Date"
    c.drawString(MARGIN, y, f"{date_lbl}: {_format_date(doc_date, date_style)}   |   {due_lbl}: {_format_date(due_or_del_date, date_style)}")
    c.drawString(MARGIN, y - 13, f"Currency: {currency}   |   Payment Terms: {terms}")
    if doc_type == "invoice":
        c.drawString(MARGIN, y - 26, f"Tax ID: {seller_tax}")
        y -= 42
    else:
        c.drawString(MARGIN, y - 26, f"Ship To: {party_b_addr}")
        y -= 42

    # Table header with >=3 column header words across the page width
    c.setFillColor(colors.HexColor("#F0F4F8"))
    c.rect(MARGIN, y - 18, PAGE_WIDTH - 2 * MARGIN, 18, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont(font_bold, 9)
    c.drawString(MARGIN + 4, y - 13, "Item / Description")
    c.drawString(MARGIN + 225, y - 13, "Quantity")
    c.drawString(MARGIN + 295, y - 13, "Unit Price")
    c.drawString(MARGIN + 375, y - 13, "Tax" if doc_type == "invoice" else "UOM")
    c.drawRightString(PAGE_WIDTH - MARGIN - 4, y - 13, f"Amount [{currency}]")
    y -= 26

    # Two-line item rows:
    # Line 1: left-side item description (x < 0.45) + right-aligned amount (x > 0.75)
    # Line 2: left-side quantity & unit price details (x < 0.48), deliberately mimicking
    #         real multi-line layouts that triggered the Phase 8 2-column detector!
    for it in items:
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont(font_bold, 9)
        desc_text = f"{it['item_code']} - {it['description']}" if "item_code" in it else it["description"]
        c.drawString(MARGIN + 4, y, desc_text)
        c.drawRightString(PAGE_WIDTH - MARGIN - 4, y, fmt_amt(_d(it["amount"]), sym))

        c.setFont(font_reg, 8.5)
        c.setFillColor(colors.HexColor("#444444"))
        unit_lbl = it.get("unit") or it.get("uom") or "PCS"
        up_str = fmt_amt(_d(it["unit_price"]), sym)
        detail_line = (
            f"Qty: {it['quantity']} {unit_lbl}   Unit Price: {up_str}   Tax: {it['tax_rate']}"
            if doc_type == "invoice"
            else f"Qty: {it['quantity']} {unit_lbl}   Unit Price: {up_str}"
        )
        c.drawString(MARGIN + 10, y - 12, detail_line)
        c.setStrokeColor(colors.HexColor("#E2E8F0"))
        c.setLineWidth(0.5)
        c.line(MARGIN, y - 18, PAGE_WIDTH - MARGIN, y - 18)
        y -= 28

    # Totals block
    y -= 10
    tot_x = PAGE_WIDTH - MARGIN - 200
    for lbl, val, bold in [
        ("Subtotal", fmt_amt(subtotal, sym), False),
        ("Tax Total", fmt_amt(tax_total, sym), False),
        ("Total Amount", fmt_amt(total_amount, sym), True),
    ]:
        c.setFont(font_bold if bold else font_reg, 9.5 if bold else 9.0)
        c.setFillColor(colors.HexColor("#111111"))
        c.drawString(tot_x, y, f"{lbl}:")
        c.drawRightString(PAGE_WIDTH - MARGIN - 4, y, val)
        y -= 15

    c.showPage()
    c.save()

    if doc_type == "invoice":
        fields: Dict[str, Any] = {
            "invoice_number": doc_num,
            "invoice_date": doc_date.isoformat(),
            "due_date": due_or_del_date.isoformat(),
            "vendor_name": party_a_name,
            "vendor_address": party_a_addr,
            "vendor_tax_id": seller_tax,
            "buyer_name": party_b_name,
            "buyer_address": party_b_addr,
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
    else:
        fields = {
            "po_number": doc_num,
            "po_date": doc_date.isoformat(),
            "buyer_name": party_b_name,
            "buyer_address": party_b_addr,
            "supplier_name": party_a_name,
            "supplier_address": party_a_addr,
            "bill_to": None,
            "ship_to": party_b_addr,
            "delivery_date": due_or_del_date.isoformat(),
            "payment_terms": terms,
            "incoterms": None,
            "currency": currency,
            "requisition_number": None,
            "subtotal": f"{subtotal:.2f}",
            "tax_total": f"{tax_total:.2f}",
            "total_amount": f"{total_amount:.2f}",
            "approved_by": None,
        }

    field_pages = {k: (1 if v is not None else None) for k, v in fields.items()}
    return {
        "file": out_pdf.name,
        "condition": "clean",
        "documents": [
            {
                "document_type": doc_type,
                "pages": [1],
                "fields": fields,
                "field_pages": field_pages,
                "discovered_fields": {},
                "line_items": items,
                "line_item_pages": [1] * len(items),
            }
        ],
    }


def build_multiline(out_dir: Path = Path("eval/multiline"), seed_offset: int = 7000) -> List[Path]:
    """Generate 6 clean + noisy multi-line item row PDFs and matching ground truth."""
    pdf_dir = out_dir / "pdfs"
    gt_dir = out_dir / "ground_truth"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    gt_dir.mkdir(parents=True, exist_ok=True)

    specs: List[Tuple[str, str, str, bool, int, PageNoiseProfile | None]] = [
        ("ml_inv_clean_01.pdf", "invoice", "EUR", True, 1 + seed_offset, None),
        ("ml_inv_clean_02.pdf", "invoice", "INR", False, 2 + seed_offset, None),
        ("ml_po_clean_01.pdf", "purchase_order", "USD", True, 3 + seed_offset, None),
        (
            "ml_inv_noisy_01.pdf",
            "invoice",
            "EUR",
            True,
            4 + seed_offset,
            PageNoiseProfile(skew_deg=4.5, blur_ksize=3, gaussian_sigma=3.5, jpeg_quality=68),
        ),
        (
            "ml_inv_noisy_02.pdf",
            "invoice",
            "INR",
            False,
            5 + seed_offset,
            PageNoiseProfile(rot90_clockwise=90, skew_deg=-3.5, add_border=True, jpeg_quality=66),
        ),
        (
            "ml_po_noisy_01.pdf",
            "purchase_order",
            "USD",
            False,
            6 + seed_offset,
            PageNoiseProfile(rot90_clockwise=180, contrast_alpha=0.75, gaussian_sigma=3.5, jpeg_quality=68),
        ),
    ]

    created: List[Path] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for fname, dt, curr, swap, seed, noise in specs:
            out_pdf = pdf_dir / fname
            if noise is None:
                gt = _draw_multiline_doc(out_pdf, dt, seed, curr, swap)
            else:
                clean_tmp = tmp_dir / f"clean_{fname}"
                clean_gt = _draw_multiline_doc(clean_tmp, dt, seed, curr, swap)
                degrade_pdf(clean_tmp, out_pdf, profiles=[noise], seed=seed)
                gt = make_noisy_ground_truth(clean_gt, fname)
            _write_gt(gt_dir / f"{out_pdf.stem}.json", gt)
            created.append(out_pdf)
    return created


def main() -> None:
    """CLI entry point for building eval/multiline/."""
    parser = argparse.ArgumentParser(description="Build 6-document eval/multiline dataset.")
    parser.add_argument("--seed", type=int, default=7000)
    parser.add_argument("--out", type=Path, default=Path("eval/multiline"))
    args = parser.parse_args()
    paths = build_multiline(out_dir=args.out, seed_offset=args.seed)
    print(f"Generated {len(paths)} PDFs in {args.out / 'pdfs'}:")
    for p in paths:
        print(f"  - {p.name}")


if __name__ == "__main__":
    main()


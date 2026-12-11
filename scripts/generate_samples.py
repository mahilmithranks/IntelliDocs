"""Generate synthetic clean business PDFs and matching ground-truth JSON."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import logging
from pathlib import Path
import random
from typing import Any, Dict, List, Optional, Tuple
import warnings

from faker import Faker
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 16 * mm

logger = logging.getLogger(__name__)

_FONT_REG = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"
_RUPEE_SYMBOL = "Rs. "
_FONT_WARNED = False


def _init_fonts() -> None:
    """Register Segoe UI TTF fonts for Rupee support, or fall back to Helvetica with a warning."""
    global _FONT_REG, _FONT_BOLD, _RUPEE_SYMBOL, _FONT_WARNED
    win_fonts = Path("C:/Windows/Fonts")
    reg_path = win_fonts / "segoeui.ttf"
    bold_path = win_fonts / "segoeuib.ttf"
    if reg_path.exists() and bold_path.exists():
        try:
            if "SegoeUI" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("SegoeUI", str(reg_path)))
            if "SegoeUI-Bold" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("SegoeUI-Bold", str(bold_path)))
            _FONT_REG = "SegoeUI"
            _FONT_BOLD = "SegoeUI-Bold"
            _RUPEE_SYMBOL = "\u20b9"
            return
        except Exception as exc:
            if not _FONT_WARNED:
                msg = f"Failed to load Segoe UI TTF ({exc}); falling back to built-in Helvetica."
                logger.warning(msg)
                warnings.warn(msg, RuntimeWarning, stacklevel=2)
                _FONT_WARNED = True
    else:
        if not _FONT_WARNED:
            msg = "Segoe UI font not found; falling back to built-in Helvetica."
            logger.warning(msg)
            warnings.warn(msg, RuntimeWarning, stacklevel=2)
            _FONT_WARNED = True

    _FONT_REG = "Helvetica"
    _FONT_BOLD = "Helvetica-Bold"
    _RUPEE_SYMBOL = "Rs. "


def _d(val: float | str | Decimal) -> Decimal:
    """Round a numeric value to 2 decimal places."""
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _format_indian_amount(amount: Decimal, symbol: str) -> str:
    """Format an amount using Indian lakh/crore comma grouping."""
    negative = amount < 0
    val = abs(amount)
    whole, frac = f"{val:.2f}".split(".")
    if len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups: List[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        grouped = ",".join(groups) + "," + last3
    else:
        grouped = whole
    prefix = "-" if negative else ""
    return f"{prefix}{symbol}{grouped}.{frac}"


def _format_intl_amount(amount: Decimal, symbol: str) -> str:
    """Format an amount using standard international comma grouping."""
    return f"{symbol}{amount:,.2f}"


def _format_date(d: date, style: str) -> str:
    """Format a date according to Indian or international conventions."""
    if style == "indian":
        return d.strftime("%d/%m/%Y")
    if style == "us":
        return d.strftime("%m/%d/%Y")
    return d.strftime("%d-%b-%Y")


def _int_to_words(n: int) -> str:
    """Convert a non-negative integer (< 1 billion) into English words."""
    if n == 0:
        return "Zero"
    ones = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
        "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
        "Seventeen", "Eighteen", "Nineteen",
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def _under_1000(num: int) -> str:
        parts: List[str] = []
        if num >= 100:
            parts.append(f"{ones[num // 100]} Hundred")
            num %= 100
        if num >= 20:
            t = tens[num // 10]
            o = ones[num % 10]
            parts.append(f"{t} {o}".strip())
        elif num > 0:
            parts.append(ones[num])
        return " ".join(parts)

    scales = [(1_000_000, "Million"), (1_000, "Thousand"), (1, "")]
    words: List[str] = []
    rem = n
    for divisor, label in scales:
        chunk = rem // divisor
        if chunk:
            chunk_words = _under_1000(chunk)
            words.append(f"{chunk_words} {label}".strip())
            rem %= divisor
    return " ".join(words)


def _amount_to_words(amount: Decimal, currency: str) -> str:
    """Convert a monetary Decimal and ISO currency into English words."""
    currency_names = {
        "INR": ("Indian Rupees", "Paise"),
        "USD": ("US Dollars", "Cents"),
        "EUR": ("Euros", "Cents"),
    }
    major_name, minor_name = currency_names.get(currency, (currency, "Cents"))
    whole = int(amount)
    frac = int((amount - Decimal(whole)) * 100)
    base = f"{_int_to_words(whole)} {major_name}"
    if frac > 0:
        return f"{base} and {_int_to_words(frac)} {minor_name} Only"
    return f"{base} Only"


def _make_gstin(rng: random.Random) -> str:
    """Generate a syntactically valid 15-character Indian GSTIN."""
    state = rng.choice(["27", "29", "07", "33", "24", "19"])
    pan_letters = "".join(rng.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZ", k=5))
    pan_digits = "".join(rng.choices("0123456789", k=4))
    pan_last = rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    entity = rng.choice("123456789")
    checksum = rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
    return f"{state}{pan_letters}{pan_digits}{pan_last}{entity}Z{checksum}"


def _make_vat_id(rng: random.Random, currency: str) -> str:
    """Generate a realistic international VAT or EIN tax identifier."""
    if currency == "EUR":
        return "DE" + "".join(rng.choices("0123456789", k=9))
    a = "".join(rng.choices("0123456789", k=2))
    b = "".join(rng.choices("0123456789", k=7))
    return f"EIN-{a}-{b}"


def _make_catalog(rng: random.Random) -> List[Tuple[str, str, str, str, Decimal]]:
    """Return a list of realistic business items (code, desc, hsn, uom, unit_price)."""
    catalog = [
        ("ITM-101", "Industrial Servo Motor 2kW", "8501", "PCS", _d("4250.00")),
        ("ITM-102", "Stainless Steel Flange 50mm", "7307", "NOS", _d("320.00")),
        ("ITM-103", "CNC Precision Spindle Bearing", "8482", "SET", _d("1850.00")),
        ("ITM-104", "Hydraulic Control Valve HV-40", "8481", "PCS", _d("2750.00")),
        ("ITM-105", "Shielded Power Cable 4-Core (50m)", "8544", "ROLL", _d("1420.00")),
        ("ITM-106", "PLC I/O Expansion Module", "8537", "NOS", _d("5600.00")),
        ("ITM-107", "Thermal Transfer Barcode Labels", "4821", "BOX", _d("480.00")),
        ("ITM-108", "Pneumatic Actuator Cylinder 63mm", "8412", "PCS", _d("2190.00")),
        ("ITM-109", "Optical Proximity Sensor M18", "9031", "PCS", _d("890.00")),
        ("ITM-110", "Heavy Duty Pallet Wrapping Film", "3920", "ROLL", _d("640.00")),
        ("ITM-111", "VFD Drive 5.5HP Three Phase", "8504", "UNIT", _d("9400.00")),
        ("ITM-112", "Safety Light Curtain Pair", "8536", "SET", _d("6200.00")),
    ]
    picked = list(catalog)
    rng.shuffle(picked)
    return picked


def _wrap_text(c: canvas.Canvas, text: str, font_name: str, font_size: float, max_w: float) -> List[str]:
    """Wrap text into lines fitting within max_w points."""
    words = text.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        candidate = f"{cur} {w}".strip()
        if c.stringWidth(candidate, font_name, font_size) <= max_w:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def _draw_kv_block(
    c: canvas.Canvas,
    x: float,
    y: float,
    pairs: List[Tuple[str, str]],
    label_w: float = 105.0,
    line_h: float = 14.0,
    font_size: float = 9.0,
) -> float:
    """Draw label-value pairs vertically and return the ending y coordinate."""
    cur_y = y
    for label, val in pairs:
        c.setFont(_FONT_BOLD, font_size)
        c.setFillColor(colors.HexColor("#222222"))
        c.drawString(x, cur_y, f"{label}:")
        c.setFont(_FONT_REG, font_size)
        c.drawString(x + label_w, cur_y, val)
        cur_y -= line_h
    return cur_y


def _truncate_table_text(
    c: canvas.Canvas,
    text: str,
    font_name: str,
    font_size: float,
    col_width: float,
) -> str:
    """Truncate a table cell string identically to _draw_table when wider than col_width - 8."""
    out = text
    while c.stringWidth(out, font_name, font_size) > col_width - 8 and len(out) > 4:
        out = out[:-4] + "..."
    return out


def _draw_table(
    c: canvas.Canvas,
    x: float,
    y: float,
    col_widths: List[float],
    headers: List[str],
    rows: List[List[str]],
    right_align_cols: Optional[set[int]] = None,
    header_bg: colors.Color = colors.HexColor("#1F3A5F"),
    header_fg: colors.Color = colors.white,
    grid_color: colors.Color = colors.HexColor("#CCCCCC"),
    row_h: float = 20.0,
    font_size: float = 8.5,
) -> float:
    """Draw a clean bordered table and return the y coordinate below the last row."""
    right_align_cols = right_align_cols or set()
    total_w = sum(col_widths)

    # Header bar
    c.setFillColor(header_bg)
    c.rect(x, y - row_h, total_w, row_h, fill=1, stroke=0)
    c.setFillColor(header_fg)
    c.setFont(_FONT_BOLD, font_size)
    cx = x
    for idx, (hdr, w) in enumerate(zip(headers, col_widths)):
        if idx in right_align_cols:
            c.drawRightString(cx + w - 5, y - row_h + 6, hdr)
        else:
            c.drawString(cx + 5, y - row_h + 6, hdr)
        cx += w

    cur_y = y - row_h
    for r_idx, row in enumerate(rows):
        if r_idx % 2 == 1:
            c.setFillColor(colors.HexColor("#F7F9FC"))
            c.rect(x, cur_y - row_h, total_w, row_h, fill=1, stroke=0)
        c.setStrokeColor(grid_color)
        c.setLineWidth(0.5)
        c.rect(x, cur_y - row_h, total_w, row_h, fill=0, stroke=1)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont(_FONT_REG, font_size)
        cx = x
        for idx, (cell, w) in enumerate(zip(row, col_widths)):
            text = _truncate_table_text(c, cell, _FONT_REG, font_size, w)
            if idx in right_align_cols:
                c.drawRightString(cx + w - 5, cur_y - row_h + 6, text)
            else:
                c.drawString(cx + 5, cur_y - row_h + 6, text)
            cx += w
        cur_y -= row_h

    return cur_y


@dataclass
class GeneratedDocument:
    """A generated single document with its page count and ground-truth record."""

    doc_type: str
    num_pages: int
    gt_doc: Dict[str, Any]


def _build_invoice_data(
    fake: Faker, rng: random.Random, layout: str, multipage: bool
) -> Dict[str, Any]:
    """Create deterministic synthetic invoice field values and line items."""
    is_indian = (layout == "A") or (layout == "C" and rng.choice([True, False]))
    currency = "INR" if is_indian else rng.choice(["USD", "EUR"])
    symbol = _RUPEE_SYMBOL if currency == "INR" else ("$" if currency == "USD" else "EUR ")
    date_style = "indian" if is_indian else "us"

    inv_date = date(2026, rng.randint(1, 10), rng.randint(1, 25))
    omit_due = not is_indian or rng.choice([True, False])
    due_date_obj = None if omit_due else inv_date + timedelta(days=rng.choice([15, 30, 45]))

    vendor_name = fake.company()
    vendor_addr = f"{fake.street_address()}, {fake.city()} {fake.postcode()}"
    buyer_name = fake.company()
    buyer_addr = f"{fake.street_address()}, {fake.city()} {fake.postcode()}"

    vendor_tax = _make_gstin(rng) if is_indian else _make_vat_id(rng, currency)
    omit_buyer_tax = not is_indian
    buyer_tax = None if omit_buyer_tax else _make_gstin(rng)

    omit_po_ref = not is_indian
    po_ref = None if omit_po_ref else f"PO-{rng.randint(2026, 2026)}-{rng.randint(100, 999)}"

    inv_num = (
        f"INV/{rng.randint(25, 26)}-{rng.randint(1001, 9999)}"
        if is_indian
        else f"INV-{rng.randint(10000, 99999)}"
    )

    n_items = 10 if multipage else rng.randint(3, 5)
    catalog = _make_catalog(rng)
    items: List[Dict[str, Any]] = []
    subtotal = Decimal("0.00")
    tax_total = Decimal("0.00")
    tax_rate_pct = Decimal("18.00") if is_indian else Decimal("10.00")

    for idx in range(n_items):
        _, desc, hsn, uom, base_price = catalog[idx % len(catalog)]
        qty = Decimal(rng.randint(2, 18))
        unit_price = base_price if is_indian else _d(base_price / Decimal("80"))
        amount = _d(qty * unit_price)
        subtotal += amount
        row_tax = _d(amount * tax_rate_pct / Decimal("100"))
        tax_total += row_tax
        items.append(
            {
                "description": desc,
                "hsn_sac_code": hsn if is_indian else None,
                "quantity": str(int(qty)),
                "unit": uom,
                "unit_price": f"{unit_price:.2f}",
                "tax_rate": f"{tax_rate_pct:.0f}%",
                "amount": f"{amount:.2f}",
            }
        )

    omit_discount = True if is_indian else False
    discount = Decimal("0.00") if omit_discount else _d("25.00")
    omit_shipping = True if not is_indian else False
    shipping = Decimal("0.00") if omit_shipping else _d("450.00")

    total_amount = _d(subtotal + tax_total - discount + shipping)
    amount_due = total_amount

    payment_terms = rng.choice(["Net 30 Days", "Net 15 Days", "Immediate on Receipt"])
    bank_details = (
        None
        if not is_indian
        else f"HDFC Bank, A/C {rng.randint(1000000000, 9999999999)}, IFSC HDFC0000{rng.randint(100, 999)}"
    )

    discovered: Dict[str, str] = {
        "salesperson": fake.name(),
        "project_code": f"PRJ-{rng.randint(100, 999)}",
        "customer_ref": f"CUST-{rng.randint(1000, 9999)}",
    }
    if is_indian:
        discovered["e_way_bill_no"] = f"EWB-{rng.randint(10000000, 99999999)}"

    return {
        "layout": layout,
        "is_indian": is_indian,
        "symbol": symbol,
        "date_style": date_style,
        "multipage": multipage,
        "inv_date_obj": inv_date,
        "due_date_obj": due_date_obj,
        "subtotal_dec": subtotal,
        "tax_total_dec": tax_total,
        "discount_dec": None if omit_discount else discount,
        "shipping_dec": None if omit_shipping else shipping,
        "total_dec": total_amount,
        "amount_due_dec": amount_due,
        "discovered_fields": discovered,
        "fields": {
            "invoice_number": inv_num,
            "invoice_date": inv_date.isoformat(),
            "due_date": due_date_obj.isoformat() if due_date_obj else None,
            "vendor_name": vendor_name,
            "vendor_address": vendor_addr,
            "vendor_tax_id": vendor_tax,
            "buyer_name": buyer_name,
            "buyer_address": buyer_addr,
            "buyer_tax_id": buyer_tax,
            "po_reference": po_ref,
            "currency": currency,
            "subtotal": f"{subtotal:.2f}",
            "tax_total": f"{tax_total:.2f}",
            "discount_total": f"{discount:.2f}" if not omit_discount else None,
            "shipping_charges": f"{shipping:.2f}" if not omit_shipping else None,
            "total_amount": f"{total_amount:.2f}",
            "amount_due": f"{amount_due:.2f}",
            "payment_terms": payment_terms,
            "bank_details": bank_details,
        },
        "line_items": items,
    }


def draw_invoice(
    c: canvas.Canvas, fake: Faker, rng: random.Random, layout: str = "A", multipage: bool = False
) -> GeneratedDocument:
    """Draw a clean 1- or 2-page invoice onto the canvas and return ground truth."""
    _init_fonts()
    data = _build_invoice_data(fake, rng, layout, multipage)
    f = data["fields"]
    is_indian = data["is_indian"]
    sym = data["symbol"]
    fmt_amt = _format_indian_amount if is_indian else _format_intl_amount
    date_style = data["date_style"]
    items = data["line_items"]

    field_pages: Dict[str, Optional[int]] = {k: (1 if v is not None else None) for k, v in f.items()}
    items_page1 = items[:5] if multipage else items
    items_page2 = items[5:] if multipage else []
    line_item_pages: List[int] = [1] * len(items_page1) + [2] * len(items_page2)

    # --- PAGE 1 ---
    y = PAGE_HEIGHT - MARGIN
    if layout == "A":
        c.setFillColor(colors.HexColor("#1B365D"))
        c.rect(MARGIN, y - 34, PAGE_WIDTH - 2 * MARGIN, 34, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(_FONT_BOLD, 16)
        c.drawString(MARGIN + 10, y - 23, "TAX INVOICE")
        c.setFont(_FONT_REG, 9)
        c.drawRightString(PAGE_WIDTH - MARGIN - 10, y - 22, "Original for Recipient")
        y -= 50

        # Seller block (left) & metadata (right)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont(_FONT_BOLD, 10)
        c.drawString(MARGIN, y, "Supplier:")
        c.setFont(_FONT_BOLD, 10.5)
        c.drawString(MARGIN, y - 14, f["vendor_name"])
        c.setFont(_FONT_REG, 8.5)
        addr_lines = _wrap_text(c, f["vendor_address"], _FONT_REG, 8.5, 240)
        ay = y - 27
        for line in addr_lines:
            c.drawString(MARGIN, ay, line)
            ay -= 11
        c.drawString(MARGIN, ay, f"GSTIN: {f['vendor_tax_id']}")

        meta_pairs = [
            ("Tax Invoice #", f["invoice_number"]),
            ("Invoice Date", _format_date(data["inv_date_obj"], date_style)),
            ("Currency", f["currency"]),
            ("Payment Terms", f["payment_terms"]),
        ]
        if f["due_date"]:
            meta_pairs.append(("Due Date", _format_date(data["due_date_obj"], date_style)))
        if f["po_reference"]:
            meta_pairs.append(("P.O. Ref", f["po_reference"]))
        meta_pairs.extend(
            [
                ("Salesperson", data["discovered_fields"]["salesperson"]),
                ("Project Code", data["discovered_fields"]["project_code"]),
                ("Customer Ref", data["discovered_fields"]["customer_ref"]),
            ]
        )
        if "e_way_bill_no" in data["discovered_fields"]:
            meta_pairs.append(("E-Way Bill No", data["discovered_fields"]["e_way_bill_no"]))
        _draw_kv_block(c, PAGE_WIDTH / 2 + 10, y, meta_pairs, label_w=95)

        y = min(ay, y - len(meta_pairs) * 14) - 22
        c.setStrokeColor(colors.HexColor("#DDDDDD"))
        c.line(MARGIN, y + 10, PAGE_WIDTH - MARGIN, y + 10)

        # Buyer block
        c.setFont(_FONT_BOLD, 9.5)
        c.drawString(MARGIN, y, "Billed To (Buyer):")
        c.setFont(_FONT_BOLD, 10)
        c.drawString(MARGIN, y - 13, f["buyer_name"])
        c.setFont(_FONT_REG, 8.5)
        b_lines = _wrap_text(c, f["buyer_address"], _FONT_REG, 8.5, 340)
        by = y - 25
        for line in b_lines:
            c.drawString(MARGIN, by, line)
            by -= 11
        if f["buyer_tax_id"]:
            c.drawString(MARGIN, by, f"Buyer GSTIN: {f['buyer_tax_id']}")
            by -= 12
        y = by - 12

        headers = ["Description", "HSN/SAC", "Qty", "Unit", "Unit Price", "Tax", "Amount"]
        widths = [185, 55, 38, 42, 72, 42, 70]
        rows = [
            [
                it["description"],
                it["hsn_sac_code"] or "-",
                it["quantity"],
                it["unit"],
                fmt_amt(_d(it["unit_price"]), sym),
                it["tax_rate"],
                fmt_amt(_d(it["amount"]), sym),
            ]
            for it in items_page1
        ]
        y = _draw_table(c, MARGIN, y, widths, headers, rows, right_align_cols={2, 4, 5, 6})
    elif layout == "B":
        # Layout B: Clean horizontal line header, international style, different col order
        c.setFillColor(colors.HexColor("#222222"))
        c.setFont(_FONT_BOLD, 18)
        c.drawString(MARGIN, y - 16, "INVOICE")
        c.setFont(_FONT_BOLD, 10)
        c.drawRightString(PAGE_WIDTH - MARGIN, y - 16, f"Inv No.: {f['invoice_number']}")
        c.setStrokeColor(colors.HexColor("#222222"))
        c.setLineWidth(1.5)
        c.line(MARGIN, y - 24, PAGE_WIDTH - MARGIN, y - 24)
        y -= 42

        c.setFont(_FONT_BOLD, 9.5)
        c.drawString(MARGIN, y, "From:")
        c.drawString(PAGE_WIDTH / 2 + 10, y, "Bill To:")
        c.setFont(_FONT_BOLD, 10)
        c.drawString(MARGIN, y - 13, f["vendor_name"])
        c.drawString(PAGE_WIDTH / 2 + 10, y - 13, f["buyer_name"])

        c.setFont(_FONT_REG, 8.5)
        v_lines = _wrap_text(c, f["vendor_address"], _FONT_REG, 8.5, 220)
        b_lines = _wrap_text(c, f["buyer_address"], _FONT_REG, 8.5, 220)
        vy, by = y - 25, y - 25
        for line in v_lines:
            c.drawString(MARGIN, vy, line)
            vy -= 11
        c.drawString(MARGIN, vy, f"Tax ID: {f['vendor_tax_id']}")
        vy -= 12
        for line in b_lines:
            c.drawString(PAGE_WIDTH / 2 + 10, by, line)
            by -= 11

        y = min(vy, by) - 14
        meta_pairs = [
            ("Issue Date", _format_date(data["inv_date_obj"], date_style)),
            ("Currency", f["currency"]),
            ("Terms", f["payment_terms"]),
        ]
        if f["due_date"]:
            meta_pairs.append(("Payment Due", _format_date(data["due_date_obj"], date_style)))
        meta_pairs.extend(
            [
                ("Salesperson", data["discovered_fields"]["salesperson"]),
                ("Project Code", data["discovered_fields"]["project_code"]),
                ("Customer Ref", data["discovered_fields"]["customer_ref"]),
            ]
        )
        y = _draw_kv_block(c, MARGIN, y, meta_pairs, label_w=90) - 14

        headers = ["Qty", "Unit", "Item Description", "Unit Rate", "Line Total"]
        widths = [45, 48, 235, 85, 91]
        rows = [
            [
                it["quantity"],
                it["unit"],
                it["description"],
                fmt_amt(_d(it["unit_price"]), sym),
                fmt_amt(_d(it["amount"]), sym),
            ]
            for it in items_page1
        ]
        y = _draw_table(
            c,
            MARGIN,
            y,
            widths,
            headers,
            rows,
            right_align_cols={0, 3, 4},
            header_bg=colors.HexColor("#333333"),
        )
    else:
        # Layout C (unseen holdout): side-by-side Buyer (left) / Seller (right), new labels & col order
        c.setFillColor(colors.HexColor("#1F4E79"))
        c.rect(MARGIN, y - 30, PAGE_WIDTH - 2 * MARGIN, 30, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(_FONT_BOLD, 15)
        c.drawString(MARGIN + 10, y - 21, "COMMERCIAL INVOICE")
        c.setFont(_FONT_BOLD, 10)
        c.drawRightString(PAGE_WIDTH - MARGIN - 10, y - 20, f"Invoice #: {f['invoice_number']}")
        y -= 46

        c.setFillColor(colors.HexColor("#111111"))
        c.setFont(_FONT_BOLD, 9.5)
        c.drawString(MARGIN, y, "Customer:")
        c.drawString(PAGE_WIDTH / 2 + 10, y, "Billed By:")
        c.setFont(_FONT_BOLD, 10)
        c.drawString(MARGIN, y - 13, f["buyer_name"])
        c.drawString(PAGE_WIDTH / 2 + 10, y - 13, f["vendor_name"])

        c.setFont(_FONT_REG, 8.5)
        b_lines = _wrap_text(c, f["buyer_address"], _FONT_REG, 8.5, 220)
        v_lines = _wrap_text(c, f["vendor_address"], _FONT_REG, 8.5, 220)
        by, vy = y - 25, y - 25
        for line in b_lines:
            c.drawString(MARGIN, by, line)
            by -= 11
        if f["buyer_tax_id"]:
            c.drawString(MARGIN, by, f"Customer Tax ID: {f['buyer_tax_id']}")
            by -= 12
        for line in v_lines:
            c.drawString(PAGE_WIDTH / 2 + 10, vy, line)
            vy -= 11
        c.drawString(PAGE_WIDTH / 2 + 10, vy, f"Seller Tax Reg: {f['vendor_tax_id']}")
        vy -= 12

        y = min(by, vy) - 14
        meta_pairs = [
            ("Bill Date", _format_date(data["inv_date_obj"], date_style)),
            ("Invoice Currency", f["currency"]),
            ("Terms of Payment", f["payment_terms"]),
        ]
        if f["due_date"]:
            meta_pairs.append(("Pay By", _format_date(data["due_date_obj"], date_style)))
        if f["po_reference"]:
            meta_pairs.append(("Your PO", f["po_reference"]))
        meta_pairs.extend(
            [
                ("Salesperson", data["discovered_fields"]["salesperson"]),
                ("Project Code", data["discovered_fields"]["project_code"]),
                ("Customer Ref", data["discovered_fields"]["customer_ref"]),
            ]
        )
        if "e_way_bill_no" in data["discovered_fields"]:
            meta_pairs.append(("E-Way Bill No", data["discovered_fields"]["e_way_bill_no"]))
        y = _draw_kv_block(c, MARGIN, y, meta_pairs, label_w=105) - 14

        headers = ["HSN/SAC", "Qty", "Unit", "Unit Price", "Tax %", "Goods / Services", "Net Value"]
        widths = [54, 34, 40, 68, 40, 192, 76]
        rows = [
            [
                it["hsn_sac_code"] or "-",
                it["quantity"],
                it["unit"],
                fmt_amt(_d(it["unit_price"]), sym),
                it["tax_rate"],
                it["description"],
                fmt_amt(_d(it["amount"]), sym),
            ]
            for it in items_page1
        ]
        y = _draw_table(
            c, MARGIN, y, widths, headers, rows, right_align_cols={1, 3, 4, 6}, header_bg=colors.HexColor("#1F4E79")
        )

    if multipage:
        c.setFont(_FONT_REG, 8.5)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawRightString(PAGE_WIDTH - MARGIN, MARGIN + 10, "Continued on Page 2 ->")
        c.showPage()

        # --- PAGE 2 (continuation) ---
        y = PAGE_HEIGHT - MARGIN
        c.setFont(_FONT_BOLD, 11)
        c.setFillColor(colors.HexColor("#333333"))
        c.drawString(MARGIN, y - 12, "Invoice Line Items (Continued)")
        c.setFont(_FONT_REG, 9)
        c.drawRightString(PAGE_WIDTH - MARGIN, y - 12, "Page 2 of 2")
        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.line(MARGIN, y - 18, PAGE_WIDTH - MARGIN, y - 18)
        y -= 34

        if layout == "A":
            rows2 = [
                [
                    it["description"],
                    it["hsn_sac_code"] or "-",
                    it["quantity"],
                    it["unit"],
                    fmt_amt(_d(it["unit_price"]), sym),
                    it["tax_rate"],
                    fmt_amt(_d(it["amount"]), sym),
                ]
                for it in items_page2
            ]
            y = _draw_table(c, MARGIN, y, widths, headers, rows2, right_align_cols={2, 4, 5, 6})
        elif layout == "B":
            rows2 = [
                [
                    it["quantity"],
                    it["unit"],
                    it["description"],
                    fmt_amt(_d(it["unit_price"]), sym),
                    fmt_amt(_d(it["amount"]), sym),
                ]
                for it in items_page2
            ]
            y = _draw_table(
                c,
                MARGIN,
                y,
                widths,
                headers,
                rows2,
                right_align_cols={0, 3, 4},
                header_bg=colors.HexColor("#333333"),
            )
        else:
            rows2 = [
                [
                    it["hsn_sac_code"] or "-",
                    it["quantity"],
                    it["unit"],
                    fmt_amt(_d(it["unit_price"]), sym),
                    it["tax_rate"],
                    it["description"],
                    fmt_amt(_d(it["amount"]), sym),
                ]
                for it in items_page2
            ]
            y = _draw_table(
                c, MARGIN, y, widths, headers, rows2, right_align_cols={1, 3, 4, 6}, header_bg=colors.HexColor("#1F4E79")
            )

        summary_page = 2
    else:
        summary_page = 1

    # Totals block (on summary_page)
    for k in ("subtotal", "tax_total", "discount_total", "shipping_charges", "total_amount", "amount_due"):
        if f[k] is not None:
            field_pages[k] = summary_page
    if f["bank_details"] is not None:
        field_pages["bank_details"] = summary_page

    y -= 18
    tot_x = PAGE_WIDTH - MARGIN - 220
    if layout == "C":
        lbl_sub, lbl_tax, lbl_disc, lbl_ship, lbl_tot, lbl_due = (
            "Taxable Value",
            "GST Amount" if is_indian else "VAT Total",
            "Rebate",
            "Freight",
            "Grand Total",
            "Balance Due",
        )
        bank_lbl = "Remittance Details:"
    else:
        lbl_sub, lbl_tax, lbl_disc, lbl_ship, lbl_tot, lbl_due = (
            "Subtotal",
            "Tax Total",
            "Discount",
            "Shipping",
            "Total Amount",
            "Amount Due",
        )
        bank_lbl = "Bank Details:"

    tot_pairs: List[Tuple[str, str]] = [
        (lbl_sub, fmt_amt(data["subtotal_dec"], sym)),
        (lbl_tax, fmt_amt(data["tax_total_dec"], sym)),
    ]
    if data["discount_dec"] is not None:
        tot_pairs.append((lbl_disc, fmt_amt(data["discount_dec"], sym)))
    if data["shipping_dec"] is not None:
        tot_pairs.append((lbl_ship, fmt_amt(data["shipping_dec"], sym)))
    tot_pairs.append((lbl_tot, fmt_amt(data["total_dec"], sym)))
    tot_pairs.append((lbl_due, fmt_amt(data["amount_due_dec"], sym)))

    cur_y = y
    for idx, (lbl, val) in enumerate(tot_pairs):
        is_grand = lbl in (lbl_tot, lbl_due)
        c.setFont(_FONT_BOLD if is_grand else _FONT_REG, 9.5 if is_grand else 9.0)
        c.setFillColor(colors.HexColor("#111111"))
        c.drawString(tot_x, cur_y, f"{lbl}:")
        c.drawRightString(PAGE_WIDTH - MARGIN, cur_y, val)
        cur_y -= 15

    if f["bank_details"]:
        c.setFont(_FONT_BOLD, 8.5)
        c.drawString(MARGIN, cur_y - 10, bank_lbl)
        c.setFont(_FONT_REG, 8.5)
        c.drawString(MARGIN + 95 if layout == "C" else MARGIN + 72, cur_y - 10, f["bank_details"])

    c.showPage()

    # Ground truth must record only what is visually printed on the PDF:
    # Layout B omits the Tax column, and narrow table cells may be ellipsis-truncated.
    desc_w = 185 if layout == "A" else (235 if layout == "B" else 192)
    gt_items: List[Dict[str, Any]] = []
    for it in items:
        gt_row = dict(it)
        gt_row["description"] = _truncate_table_text(c, str(it["description"]), _FONT_REG, 8.5, desc_w)
        if layout == "B":
            gt_row["tax_rate"] = None
        gt_items.append(gt_row)

    return GeneratedDocument(
        doc_type="invoice",
        num_pages=2 if multipage else 1,
        gt_doc={
            "document_type": "invoice",
            "pages": [1, 2] if multipage else [1],
            "fields": f,
            "field_pages": field_pages,
            "discovered_fields": data["discovered_fields"],
            "line_items": gt_items,
            "line_item_pages": line_item_pages,
        },
    )


def draw_purchase_order(
    c: canvas.Canvas, fake: Faker, rng: random.Random, layout: str = "A", multipage: bool = False
) -> GeneratedDocument:
    """Draw a clean 1- or 2-page Purchase Order and return ground truth."""
    _init_fonts()
    is_indian = (layout == "A") or (layout == "C" and rng.choice([True, False]))
    currency = "INR" if is_indian else "USD"
    sym = _RUPEE_SYMBOL if is_indian else "$"
    fmt_amt = _format_indian_amount if is_indian else _format_intl_amount
    date_style = "indian" if is_indian else "us"

    po_date = date(2026, rng.randint(1, 10), rng.randint(1, 25))
    delivery_date = po_date + timedelta(days=rng.randint(7, 21))

    po_num = f"PO-{rng.randint(2026, 2026)}-{rng.randint(1000, 9999)}"
    buyer_name = fake.company()
    buyer_addr = f"{fake.street_address()}, {fake.city()} {fake.postcode()}"
    supplier_name = fake.company()
    supplier_addr = f"{fake.street_address()}, {fake.city()} {fake.postcode()}"
    ship_to = f"Warehouse {rng.randint(1, 5)}, {fake.city()} Industrial Park"
    bill_to = buyer_addr

    omit_incoterms = is_indian
    omit_req = not is_indian
    incoterms = None if omit_incoterms else rng.choice(["FOB", "CIF", "DDP"])
    req_num = None if omit_req else f"REQ-{rng.randint(400, 999)}"
    approved_by = fake.name() if is_indian else None
    payment_terms = rng.choice(["Net 30 Days", "50% Advance, 50% on Delivery"])

    n_items = 9 if multipage else rng.randint(3, 5)
    catalog = _make_catalog(rng)
    items: List[Dict[str, Any]] = []
    subtotal = Decimal("0.00")
    for idx in range(n_items):
        code, desc, _, uom, base_price = catalog[idx % len(catalog)]
        qty = Decimal(rng.randint(3, 20))
        unit_price = base_price if is_indian else _d(base_price / Decimal("80"))
        amount = _d(qty * unit_price)
        subtotal += amount
        items.append(
            {
                "item_code": code,
                "description": desc,
                "quantity": str(int(qty)),
                "uom": uom,
                "unit_price": f"{unit_price:.2f}",
                "amount": f"{amount:.2f}",
            }
        )

    tax_total = _d(subtotal * Decimal("0.18" if is_indian else "0.08"))
    total_amount = _d(subtotal + tax_total)

    fields = {
        "po_number": po_num,
        "po_date": po_date.isoformat(),
        "buyer_name": buyer_name,
        "buyer_address": buyer_addr,
        "supplier_name": supplier_name,
        "supplier_address": supplier_addr,
        "bill_to": bill_to,
        "ship_to": ship_to,
        "delivery_date": delivery_date.isoformat(),
        "payment_terms": payment_terms,
        "incoterms": incoterms,
        "currency": currency,
        "requisition_number": req_num,
        "subtotal": f"{subtotal:.2f}",
        "tax_total": f"{tax_total:.2f}",
        "total_amount": f"{total_amount:.2f}",
        "approved_by": approved_by,
    }
    field_pages: Dict[str, Optional[int]] = {k: (1 if v is not None else None) for k, v in fields.items()}
    discovered_po = {
        "department_code": f"DEPT-{rng.choice(['OPS', 'ENG', 'MFG', 'LOG'])}",
        "project_code": f"PRJ-{rng.randint(100, 999)}",
        "buyer_contact": fake.name(),
    }
    items_p1 = items[:5] if multipage else items
    items_p2 = items[5:] if multipage else []
    line_item_pages = [1] * len(items_p1) + [2] * len(items_p2)

    y = PAGE_HEIGHT - MARGIN
    if layout == "A":
        c.setFillColor(colors.HexColor("#0E4D45"))
        c.rect(MARGIN, y - 34, PAGE_WIDTH - 2 * MARGIN, 34, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(_FONT_BOLD, 16)
        c.drawString(MARGIN + 10, y - 23, "PURCHASE ORDER")
        y -= 48
        meta = [
            ("PO Number", po_num),
            ("Order Date", _format_date(po_date, date_style)),
            ("Delivery Date", _format_date(delivery_date, date_style)),
            ("Currency", currency),
            ("Payment Terms", payment_terms),
        ]
        if req_num:
            meta.append(("Requisition No", req_num))
        if incoterms:
            meta.append(("Incoterms", incoterms))
        meta.extend(
            [
                ("Department Code", discovered_po["department_code"]),
                ("Project Code", discovered_po["project_code"]),
                ("Buyer Contact", discovered_po["buyer_contact"]),
            ]
        )
    elif layout == "B":
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont(_FONT_BOLD, 17)
        c.drawString(MARGIN, y - 16, "P.O. DOCUMENT")
        c.setFont(_FONT_BOLD, 10)
        c.drawRightString(PAGE_WIDTH - MARGIN, y - 16, f"P.O. #: {po_num}")
        c.line(MARGIN, y - 24, PAGE_WIDTH - MARGIN, y - 24)
        y -= 40
        meta = [
            ("P.O. Date", _format_date(po_date, date_style)),
            ("Expected Delivery", _format_date(delivery_date, date_style)),
            ("Currency", currency),
            ("Terms", payment_terms),
        ]
        if incoterms:
            meta.append(("Incoterms", incoterms))
        meta.extend(
            [
                ("Department Code", discovered_po["department_code"]),
                ("Project Code", discovered_po["project_code"]),
                ("Buyer Contact", discovered_po["buyer_contact"]),
            ]
        )
    else:
        c.setFillColor(colors.HexColor("#2B4C3F"))
        c.rect(MARGIN, y - 30, PAGE_WIDTH - 2 * MARGIN, 30, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(_FONT_BOLD, 14)
        c.drawString(MARGIN + 10, y - 20, "ORDER CONFIRMATION / PURCHASE ORDER")
        c.setFont(_FONT_BOLD, 9.5)
        c.drawRightString(PAGE_WIDTH - MARGIN - 10, y - 20, f"Purchase Order No: {po_num}")
        y -= 46
        meta = [
            ("PO Date", _format_date(po_date, date_style)),
            ("Required By", _format_date(delivery_date, date_style)),
            ("Order Currency", currency),
            ("Credit Terms", payment_terms),
        ]
        if req_num:
            meta.append(("Req No", req_num))
        if incoterms:
            meta.append(("Trade Terms", incoterms))
        meta.extend(
            [
                ("Department Code", discovered_po["department_code"]),
                ("Project Code", discovered_po["project_code"]),
                ("Buyer Contact", discovered_po["buyer_contact"]),
            ]
        )

    y_meta_end = _draw_kv_block(c, MARGIN, y, meta, label_w=105)
    y = y_meta_end - 12

    c.setFont(_FONT_BOLD, 9.5)
    if layout == "C":
        c.drawString(MARGIN, y, "Vendor Name:")
        c.drawString(PAGE_WIDTH / 2 + 10, y, "Ordered By:")
        c.setFont(_FONT_BOLD, 9.5)
        c.drawString(MARGIN, y - 13, supplier_name)
        c.drawString(PAGE_WIDTH / 2 + 10, y - 13, buyer_name)
        c.setFont(_FONT_REG, 8.5)
        sy = y - 25
        for line in _wrap_text(c, supplier_addr, _FONT_REG, 8.5, 220):
            c.drawString(MARGIN, sy, line)
            sy -= 11
        by = y - 25
        for line in _wrap_text(c, buyer_addr, _FONT_REG, 8.5, 220):
            c.drawString(PAGE_WIDTH / 2 + 10, by, line)
            by -= 11
    else:
        c.drawString(MARGIN, y, "Buyer:")
        c.drawString(PAGE_WIDTH / 2 + 10, y, "Supplier / Vendor:")
        c.setFont(_FONT_BOLD, 9.5)
        c.drawString(MARGIN, y - 13, buyer_name)
        c.drawString(PAGE_WIDTH / 2 + 10, y - 13, supplier_name)
        c.setFont(_FONT_REG, 8.5)
        by = y - 25
        for line in _wrap_text(c, buyer_addr, _FONT_REG, 8.5, 220):
            c.drawString(MARGIN, by, line)
            by -= 11
        sy = y - 25
        for line in _wrap_text(c, supplier_addr, _FONT_REG, 8.5, 220):
            c.drawString(PAGE_WIDTH / 2 + 10, sy, line)
            sy -= 11

    y = min(by, sy) - 10
    c.setFont(_FONT_BOLD, 8.5)
    c.drawString(MARGIN, y, "Consignee:" if layout == "C" else "Ship To:")
    c.setFont(_FONT_REG, 8.5)
    c.drawString(MARGIN + 75 if layout == "C" else MARGIN + 55, y, ship_to)
    c.setFont(_FONT_BOLD, 8.5)
    c.drawString(MARGIN, y - 13, "Billing Address:" if layout == "C" else "Bill To:")
    c.setFont(_FONT_REG, 8.5)
    c.drawString(MARGIN + 75 if layout == "C" else MARGIN + 55, y - 13, bill_to)
    y -= 30

    if layout == "A":
        headers = ["Code", "Description", "Qty", "UOM", "Unit Price", "Amount"]
        widths = [60, 200, 40, 44, 78, 82]
        make_row = lambda it: [
            it["item_code"], it["description"], it["quantity"], it["uom"],
            fmt_amt(_d(it["unit_price"]), sym), fmt_amt(_d(it["amount"]), sym),
        ]
        right_cols = {2, 4, 5}
        hbg = colors.HexColor("#0E4D45")
    elif layout == "B":
        headers = ["Description", "Item Code", "UOM", "Qty", "Rate", "Line Total"]
        widths = [200, 62, 44, 40, 78, 80]
        make_row = lambda it: [
            it["description"], it["item_code"], it["uom"], it["quantity"],
            fmt_amt(_d(it["unit_price"]), sym), fmt_amt(_d(it["amount"]), sym),
        ]
        right_cols = {3, 4, 5}
        hbg = colors.HexColor("#333333")
    else:
        headers = ["Qty", "Measure", "Part No", "Product Name", "Unit Cost", "Extended Price"]
        widths = [38, 48, 60, 198, 78, 82]
        make_row = lambda it: [
            it["quantity"], it["uom"], it["item_code"], it["description"],
            fmt_amt(_d(it["unit_price"]), sym), fmt_amt(_d(it["amount"]), sym),
        ]
        right_cols = {0, 4, 5}
        hbg = colors.HexColor("#2B4C3F")

    y = _draw_table(
        c, MARGIN, y, widths, headers, [make_row(it) for it in items_p1],
        right_align_cols=right_cols, header_bg=hbg,
    )

    if multipage:
        c.setFont(_FONT_REG, 8.5)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawRightString(PAGE_WIDTH - MARGIN, MARGIN + 10, "Continued on Page 2 ->")
        c.showPage()
        y = PAGE_HEIGHT - MARGIN
        c.setFont(_FONT_BOLD, 11)
        c.setFillColor(colors.HexColor("#222222"))
        c.drawString(MARGIN, y - 12, "Order Line Items (Continued)")
        c.setFont(_FONT_REG, 9)
        c.drawRightString(PAGE_WIDTH - MARGIN, y - 12, "Page 2 of 2")
        y -= 30
        y = _draw_table(
            c, MARGIN, y, widths, headers, [make_row(it) for it in items_p2],
            right_align_cols=right_cols, header_bg=hbg,
        )
        summary_page = 2
    else:
        summary_page = 1

    for k in ("subtotal", "tax_total", "total_amount", "approved_by"):
        if fields[k] is not None:
            field_pages[k] = summary_page

    y -= 18
    tot_x = PAGE_WIDTH - MARGIN - 210
    for lbl, val, bold in [
        ("Order Subtotal" if layout == "C" else "Subtotal", fmt_amt(subtotal, sym), False),
        ("Total Tax" if layout == "C" else "Tax Total", fmt_amt(tax_total, sym), False),
        ("Order Total" if layout == "C" else "Total Amount", fmt_amt(total_amount, sym), True),
    ]:
        c.setFont(_FONT_BOLD if bold else _FONT_REG, 9.5 if bold else 9.0)
        c.setFillColor(colors.HexColor("#111111"))
        c.drawString(tot_x, y, f"{lbl}:")
        c.drawRightString(PAGE_WIDTH - MARGIN, y, val)
        y -= 15

    if approved_by:
        c.setFont(_FONT_BOLD, 8.5)
        app_lbl = "Authorized By" if layout == "C" else "Approved By"
        c.drawString(MARGIN, y - 10, f"{app_lbl}: {approved_by}")

    po_desc_w = 198 if layout == "C" else 200
    gt_items = [
        {
            **it,
            "description": _truncate_table_text(c, str(it["description"]), _FONT_REG, 8.5, po_desc_w),
        }
        for it in items
    ]

    c.showPage()
    return GeneratedDocument(
        doc_type="purchase_order",
        num_pages=2 if multipage else 1,
        gt_doc={
            "document_type": "purchase_order",
            "pages": [1, 2] if multipage else [1],
            "fields": fields,
            "field_pages": field_pages,
            "discovered_fields": discovered_po,
            "line_items": gt_items,
            "line_item_pages": line_item_pages,
        },
    )


def draw_grn(
    c: canvas.Canvas, fake: Faker, rng: random.Random, layout: str = "A"
) -> GeneratedDocument:
    """Draw a clean 1-page Goods Received Note and return ground truth."""
    _init_fonts()
    date_style = "indian" if layout == "A" else ("us" if layout == "B" else rng.choice(["indian", "us"]))
    grn_date = date(2026, rng.randint(1, 10), rng.randint(1, 25))

    grn_num = f"GRN-{rng.randint(2026, 2026)}-{rng.randint(100, 999)}"
    po_ref = f"PO-2026-{rng.randint(1000, 9999)}"
    supplier_name = fake.company()
    sup_inv = f"SINV-{rng.randint(1000, 9999)}"
    omit_dn = layout == "B"
    delivery_note = None if omit_dn else f"DN-{rng.randint(500, 999)}"
    received_by = fake.name()
    warehouse = f"WH-{rng.choice(['North', 'West', 'Central'])} Dock {rng.randint(1, 6)}"
    omit_vehicle = layout == "A"
    vehicle = None if omit_vehicle else f"MH-12-AB-{rng.randint(1000, 9999)}"
    inspection_status = rng.choice(["Passed", "Passed with minor remarks"])
    remarks = None if layout == "B" else "All cartons intact on arrival"

    catalog = _make_catalog(rng)
    items: List[Dict[str, Any]] = []
    for idx in range(rng.randint(3, 5)):
        code, desc, _, uom, _ = catalog[idx]
        ordered = rng.randint(5, 25)
        received = ordered if idx != 1 else ordered - 1
        rejected = 1 if (idx == 0 and received > 2) else 0
        accepted = received - rejected
        row_remark = "1 damaged seal" if rejected > 0 else "OK"
        items.append(
            {
                "item_code": code,
                "description": desc,
                "ordered_quantity": str(ordered),
                "received_quantity": str(received),
                "accepted_quantity": str(accepted),
                "rejected_quantity": str(rejected),
                "uom": uom,
                "remarks": row_remark,
            }
        )

    fields = {
        "grn_number": grn_num,
        "grn_date": grn_date.isoformat(),
        "po_reference": po_ref,
        "supplier_name": supplier_name,
        "supplier_invoice_number": sup_inv,
        "delivery_note_number": delivery_note,
        "received_by": received_by,
        "warehouse_location": warehouse,
        "vehicle_number": vehicle,
        "inspection_status": inspection_status,
        "remarks": remarks,
    }
    field_pages = {k: (1 if v is not None else None) for k, v in fields.items()}
    discovered_grn = {
        "gate_entry_no": f"GATE-{rng.randint(1000, 9999)}",
        "carrier_name": f"{fake.last_name()} Logistics",
        "shift_code": rng.choice(["SHIFT-A", "SHIFT-B", "SHIFT-C"]),
    }

    y = PAGE_HEIGHT - MARGIN
    if layout == "A":
        c.setFillColor(colors.HexColor("#4A2C6D"))
        c.rect(MARGIN, y - 34, PAGE_WIDTH - 2 * MARGIN, 34, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(_FONT_BOLD, 16)
        c.drawString(MARGIN + 10, y - 23, "GOODS RECEIVED NOTE (GRN)")
        y -= 48
        pairs_left = [
            ("GRN No.", grn_num),
            ("GRN Date", _format_date(grn_date, date_style)),
            ("Against PO", po_ref),
            ("Supplier", supplier_name),
            ("Supplier Inv #", sup_inv),
        ]
        pairs_right = [
            ("Received By", received_by),
            ("Warehouse", warehouse),
            ("Inspection", inspection_status),
        ]
        if delivery_note:
            pairs_right.append(("Delivery Note", delivery_note))
        if vehicle:
            pairs_right.append(("Vehicle No", vehicle))
        pairs_right.extend(
            [
                ("Gate Entry No", discovered_grn["gate_entry_no"]),
                ("Carrier Name", discovered_grn["carrier_name"]),
                ("Shift Code", discovered_grn["shift_code"]),
            ]
        )
        hbg = colors.HexColor("#4A2C6D")
    elif layout == "B":
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont(_FONT_BOLD, 16)
        c.drawString(MARGIN, y - 16, "GOODS RECEIPT VOUCHER")
        c.setFont(_FONT_BOLD, 10)
        c.drawRightString(PAGE_WIDTH - MARGIN, y - 16, f"GRN Ref #: {grn_num}")
        c.line(MARGIN, y - 24, PAGE_WIDTH - MARGIN, y - 24)
        y -= 42
        pairs_left = [
            ("Date Received", _format_date(grn_date, date_style)),
            ("Purchase Order", po_ref),
            ("Vendor Name", supplier_name),
            ("Vendor Inv No", sup_inv),
        ]
        pairs_right = [
            ("Receiver Name", received_by),
            ("Dock / Store", warehouse),
            ("QC Status", inspection_status),
        ]
        if vehicle:
            pairs_right.append(("Truck / Vehicle", vehicle))
        pairs_right.extend(
            [
                ("Gate Entry No", discovered_grn["gate_entry_no"]),
                ("Carrier Name", discovered_grn["carrier_name"]),
                ("Shift Code", discovered_grn["shift_code"]),
            ]
        )
        hbg = colors.HexColor("#333333")
    else:
        c.setFillColor(colors.HexColor("#6D3B1A"))
        c.rect(MARGIN, y - 30, PAGE_WIDTH - 2 * MARGIN, 30, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(_FONT_BOLD, 15)
        c.drawString(MARGIN + 10, y - 21, "WAREHOUSE RECEIPT / GRN")
        c.setFont(_FONT_BOLD, 10)
        c.drawRightString(PAGE_WIDTH - MARGIN - 10, y - 20, f"Receipt No: {grn_num}")
        y -= 46
        pairs_left = [
            ("Receipt Date", _format_date(grn_date, date_style)),
            ("PO #", po_ref),
            ("Consignor", supplier_name),
            ("Challan No", sup_inv),
        ]
        pairs_right = [
            ("Checked By", received_by),
            ("Receiving Dock", warehouse),
            ("Quality Check", inspection_status),
        ]
        if delivery_note:
            pairs_right.append(("Packing Slip No", delivery_note))
        if vehicle:
            pairs_right.append(("Transport Reg No", vehicle))
        pairs_right.extend(
            [
                ("Gate Entry No", discovered_grn["gate_entry_no"]),
                ("Carrier Name", discovered_grn["carrier_name"]),
                ("Shift Code", discovered_grn["shift_code"]),
            ]
        )
        hbg = colors.HexColor("#6D3B1A")

    y1 = _draw_kv_block(c, MARGIN, y, pairs_left, label_w=95)
    y2 = _draw_kv_block(c, PAGE_WIDTH / 2 + 10, y, pairs_right, label_w=95)
    y = min(y1, y2) - 18

    if layout == "C":
        headers = ["Particulars", "Material Code", "PO Qty", "Recd Qty", "Ok Qty", "Short/Rejected", "Measure", "Condition"]
        widths = [150, 56, 44, 48, 44, 62, 42, 58]
        rows = [
            [
                it["description"], it["item_code"],
                it["ordered_quantity"], it["received_quantity"],
                it["accepted_quantity"], it["rejected_quantity"], it["uom"], it["remarks"],
            ]
            for it in items
        ]
        y = _draw_table(c, MARGIN, y, widths, headers, rows, right_align_cols={2, 3, 4, 5}, header_bg=hbg)
    else:
        headers = ["Code", "Description", "UOM", "Ordered", "Received", "Accepted", "Rejected", "Remarks"]
        widths = [54, 156, 36, 46, 48, 48, 46, 70]
        rows = [
            [
                it["item_code"], it["description"], it["uom"],
                it["ordered_quantity"], it["received_quantity"],
                it["accepted_quantity"], it["rejected_quantity"], it["remarks"],
            ]
            for it in items
        ]
        y = _draw_table(c, MARGIN, y, widths, headers, rows, right_align_cols={3, 4, 5, 6}, header_bg=hbg)

    if remarks:
        c.setFont(_FONT_BOLD, 9)
        c.drawString(MARGIN, y - 22, "Remarks:")
        c.setFont(_FONT_REG, 9)
        c.drawString(MARGIN + 58, y - 22, remarks)

    grn_desc_w = 150 if layout == "C" else 156
    grn_rem_w = 58 if layout == "C" else 70
    gt_items = [
        {
            **it,
            "description": _truncate_table_text(c, str(it["description"]), _FONT_REG, 8.5, grn_desc_w),
            "remarks": _truncate_table_text(c, str(it["remarks"]), _FONT_REG, 8.5, grn_rem_w),
        }
        for it in items
    ]

    c.showPage()
    return GeneratedDocument(
        doc_type="grn",
        num_pages=1,
        gt_doc={
            "document_type": "grn",
            "pages": [1],
            "fields": fields,
            "field_pages": field_pages,
            "discovered_fields": discovered_grn,
            "line_items": gt_items,
            "line_item_pages": [1] * len(gt_items),
        },
    )


def draw_bill_of_exchange(
    c: canvas.Canvas, fake: Faker, rng: random.Random, layout: str = "A"
) -> GeneratedDocument:
    """Draw a clean 1-page Bill of Exchange and return ground truth."""
    _init_fonts()
    is_indian = (layout == "A") or (layout == "C" and rng.choice([True, False]))
    currency = "INR" if is_indian else rng.choice(["USD", "EUR"])
    sym = _RUPEE_SYMBOL if currency == "INR" else ("$" if currency == "USD" else "EUR ")
    fmt_amt = _format_indian_amount if is_indian else _format_intl_amount
    date_style = "indian" if is_indian else "us"

    issue_date = date(2026, rng.randint(1, 9), rng.randint(1, 25))
    tenor_days = rng.choice([60, 90, 120])
    maturity_date = issue_date + timedelta(days=tenor_days)

    bill_num = f"BOE-{rng.randint(2026, 2026)}-{rng.randint(100, 999)}"
    place_issue = fake.city()
    drawer = fake.company()
    drawee = fake.company()
    payee = f"{fake.company()} Bank"
    amount_val = _d(rng.randint(12, 95) * 1000 + rng.choice([0, 250, 500]))
    amount_words = _amount_to_words(amount_val, currency)
    tenor = f"{tenor_days} days after sight"
    place_payment = fake.city()
    omit_lc = layout == "B"
    drawn_under = None if omit_lc else f"LC-{rng.randint(10000, 99999)}"
    acceptance_status = rng.choice(["Accepted", "Pending Acceptance"])
    acceptor_sig = "true" if acceptance_status == "Accepted" else "false"
    endorsements = None  # intentionally absent

    fields = {
        "bill_number": bill_num,
        "issue_date": issue_date.isoformat(),
        "place_of_issue": place_issue,
        "drawer": drawer,
        "drawee": drawee,
        "payee": payee,
        "amount_figures": f"{amount_val:.2f}",
        "amount_words": amount_words,
        "currency": currency,
        "tenor": tenor,
        "maturity_date": maturity_date.isoformat(),
        "place_of_payment": place_payment,
        "drawn_under_reference": drawn_under,
        "acceptance_status": acceptance_status,
        "acceptor_signature_present": acceptor_sig,
        "endorsements": endorsements,
    }
    field_pages = {k: (1 if v is not None else None) for k, v in fields.items()}
    discovered_boe = {
        "protest_instructions": rng.choice(["No Protest", "Protest if Dishonored"]),
        "bank_branch_code": f"BR-{rng.randint(100, 999)}",
        "customer_ref": f"CUST-{rng.randint(1000, 9999)}",
    }

    y = PAGE_HEIGHT - MARGIN
    if layout == "A":
        # Formal boxed draft
        c.setStrokeColor(colors.HexColor("#2A3B4C"))
        c.setLineWidth(1.5)
        c.rect(MARGIN, PAGE_HEIGHT - MARGIN - 420, PAGE_WIDTH - 2 * MARGIN, 420, fill=0, stroke=1)
        c.setFillColor(colors.HexColor("#2A3B4C"))
        c.setFont(_FONT_BOLD, 16)
        c.drawCentredString(PAGE_WIDTH / 2, y - 28, "BILL OF EXCHANGE")
        y -= 54

        c.setFont(_FONT_BOLD, 10)
        c.setFillColor(colors.HexColor("#111111"))
        c.drawString(MARGIN + 16, y, f"Bill No: {bill_num}")
        c.drawRightString(PAGE_WIDTH - MARGIN - 16, y, f"For {fmt_amt(amount_val, sym)} ({currency})")
        y -= 18
        c.setFont(_FONT_REG, 9.5)
        c.drawString(MARGIN + 16, y, f"Place of Issue: {place_issue}")
        c.drawRightString(
            PAGE_WIDTH - MARGIN - 16, y, f"Date of Issue: {_format_date(issue_date, date_style)}"
        )
        y -= 28

        body = (
            f"At {tenor} of this Sole Bill of Exchange pay to {payee} or order the sum of "
            f"{amount_words} for value received."
        )
        c.setFont(_FONT_REG, 10)
        for line in _wrap_text(c, body, _FONT_REG, 10, PAGE_WIDTH - 2 * MARGIN - 32):
            c.drawString(MARGIN + 16, y, line)
            y -= 15
        y -= 12

        pairs = [
            ("Tenor", tenor),
            ("Maturity Date", _format_date(maturity_date, date_style)),
            ("Amount in Figures", fmt_amt(amount_val, sym)),
            ("Amount in Words", amount_words),
            ("Currency", currency),
            ("Drawer", drawer),
            ("Drawee", drawee),
            ("Payee", payee),
            ("Place of Payment", place_payment),
            ("Acceptance Status", acceptance_status),
            ("Acceptor Signature Present", "Yes" if acceptor_sig == "true" else "No"),
        ]
        if drawn_under:
            pairs.append(("Drawn Under LC", drawn_under))
        pairs.extend(
            [
                ("Protest Instructions", discovered_boe["protest_instructions"]),
                ("Bank Branch Code", discovered_boe["bank_branch_code"]),
                ("Customer Ref", discovered_boe["customer_ref"]),
            ]
        )
        _draw_kv_block(c, MARGIN + 16, y, pairs, label_w=145, line_h=16, font_size=9.5)
    elif layout == "B":
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont(_FONT_BOLD, 15)
        c.drawString(MARGIN, y - 18, "COMMERCIAL DRAFT / BILL OF EXCHANGE")
        c.line(MARGIN, y - 26, PAGE_WIDTH - MARGIN, y - 26)
        y -= 48

        pairs = [
            ("Draft Ref #", bill_num),
            ("Issue Date", _format_date(issue_date, date_style)),
            ("Place of Issue", place_issue),
            ("Currency", currency),
            ("Amount (Figures)", fmt_amt(amount_val, sym)),
            ("Amount (Words)", amount_words),
            ("Tenor", tenor),
            ("Maturity Date", _format_date(maturity_date, date_style)),
            ("Drawer (Maker)", drawer),
            ("Drawee (Payer)", drawee),
            ("Payee", payee),
            ("Payable At", place_payment),
            ("Acceptance Status", acceptance_status),
            ("Acceptor Signature", "Signed" if acceptor_sig == "true" else "Unsigned"),
            ("Protest Instructions", discovered_boe["protest_instructions"]),
            ("Bank Branch Code", discovered_boe["bank_branch_code"]),
            ("Customer Ref", discovered_boe["customer_ref"]),
        ]
        _draw_kv_block(c, MARGIN, y, pairs, label_w=135, line_h=18, font_size=9.5)
    else:
        c.setFillColor(colors.HexColor("#2A3B4C"))
        c.rect(MARGIN, y - 30, PAGE_WIDTH - 2 * MARGIN, 30, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(_FONT_BOLD, 14)
        c.drawString(MARGIN + 10, y - 21, "NEGOTIABLE BILL OF EXCHANGE")
        c.setFont(_FONT_BOLD, 10)
        c.drawRightString(PAGE_WIDTH - MARGIN - 10, y - 20, f"BOE No: {bill_num}")
        y -= 48

        c.setFillColor(colors.HexColor("#111111"))
        pairs_top = [
            ("Bill Date", _format_date(issue_date, date_style)),
            ("City of Issue", place_issue),
            ("Domicile", place_payment),
            ("Usance", tenor),
            ("Settlement Date", _format_date(maturity_date, date_style)),
            ("Curr", currency),
            ("Sum Payable", fmt_amt(amount_val, sym)),
            ("The Sum Of", amount_words),
            ("Drawn By", drawer),
            ("Acceptor", drawee),
            ("Pay to the Order Of", payee),
            ("Accepted Status", acceptance_status),
            ("Signed by Acceptor", "Yes" if acceptor_sig == "true" else "No"),
        ]
        if drawn_under:
            pairs_top.append(("Contract Ref", drawn_under))
        pairs_top.extend(
            [
                ("Protest Instructions", discovered_boe["protest_instructions"]),
                ("Bank Branch Code", discovered_boe["bank_branch_code"]),
                ("Customer Ref", discovered_boe["customer_ref"]),
            ]
        )
        _draw_kv_block(c, MARGIN, y, pairs_top, label_w=135, line_h=17, font_size=9.5)

    c.showPage()
    return GeneratedDocument(
        doc_type="bill_of_exchange",
        num_pages=1,
        gt_doc={
            "document_type": "bill_of_exchange",
            "pages": [1],
            "fields": fields,
            "field_pages": field_pages,
            "discovered_fields": discovered_boe,
            "line_items": [],
            "line_item_pages": [],
        },
    )


def generate_single_pdf(
    out_pdf: Path,
    doc_type: str,
    seed: int,
    layout: str = "A",
    multipage: bool = False,
) -> Dict[str, Any]:
    """Generate a single-document clean PDF and return its ground-truth payload."""
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    fake = Faker()
    fake.seed_instance(seed)
    rng = random.Random(seed)

    c = canvas.Canvas(str(out_pdf), pagesize=A4)
    if doc_type == "invoice":
        doc = draw_invoice(c, fake, rng, layout=layout, multipage=multipage)
    elif doc_type == "purchase_order":
        doc = draw_purchase_order(c, fake, rng, layout=layout, multipage=multipage)
    elif doc_type == "grn":
        doc = draw_grn(c, fake, rng, layout=layout)
    elif doc_type == "bill_of_exchange":
        doc = draw_bill_of_exchange(c, fake, rng, layout=layout)
    else:
        raise ValueError(f"Unsupported doc_type: {doc_type}")
    c.save()

    return {
        "file": out_pdf.name,
        "condition": "clean",
        "documents": [doc.gt_doc],
    }


def generate_mixed_pdf(
    out_pdf: Path,
    specs: List[Tuple[str, str, bool]],
    seed: int,
) -> Dict[str, Any]:
    """Generate a multi-document clean PDF from (doc_type, layout, multipage) specs."""
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    fake = Faker()
    fake.seed_instance(seed)
    rng = random.Random(seed)

    c = canvas.Canvas(str(out_pdf), pagesize=A4)
    gt_docs: List[Dict[str, Any]] = []
    page_cursor = 1

    for doc_type, layout, multipage in specs:
        if doc_type == "invoice":
            doc = draw_invoice(c, fake, rng, layout=layout, multipage=multipage)
        elif doc_type == "purchase_order":
            doc = draw_purchase_order(c, fake, rng, layout=layout, multipage=multipage)
        elif doc_type == "grn":
            doc = draw_grn(c, fake, rng, layout=layout)
        elif doc_type == "bill_of_exchange":
            doc = draw_bill_of_exchange(c, fake, rng, layout=layout)
        else:
            raise ValueError(f"Unsupported doc_type: {doc_type}")

        # Shift 1-based page numbers to global PDF page positions
        offset = page_cursor - 1
        gt = doc.gt_doc
        gt["pages"] = [p + offset for p in gt["pages"]]
        gt["field_pages"] = {
            k: (v + offset if v is not None else None) for k, v in gt["field_pages"].items()
        }
        gt["line_item_pages"] = [p + offset for p in gt["line_item_pages"]]
        gt_docs.append(gt)
        page_cursor += doc.num_pages

    c.save()
    return {
        "file": out_pdf.name,
        "condition": "clean",
        "documents": gt_docs,
    }


def main() -> None:
    """CLI entry point supporting --seed and --out for single-PDF generation."""
    import json as _json

    parser = argparse.ArgumentParser(description="Generate one synthetic PDF + ground-truth JSON.")
    parser.add_argument("--doc-type", default="invoice", choices=["invoice", "purchase_order", "grn", "bill_of_exchange"])
    parser.add_argument("--layout", default="A", choices=["A", "B", "C"])
    parser.add_argument("--multipage", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("eval/holdout/pdfs/sample.pdf"))
    args = parser.parse_args()

    gt = generate_single_pdf(
        args.out, doc_type=args.doc_type, seed=args.seed, layout=args.layout, multipage=args.multipage
    )
    gt_path = args.out.parent.parent / "ground_truth" / f"{args.out.stem}.json"
    gt_path.parent.mkdir(parents=True, exist_ok=True)
    gt_path.write_bytes((_json.dumps(gt, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(f"Generated {args.out} and {gt_path} (seed={args.seed}, layout={args.layout})")


if __name__ == "__main__":
    main()

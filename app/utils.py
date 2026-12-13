"""Shared timing, hashing, cleanup, text-normalization, and parsing utilities."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
import re
import shutil
import time
from typing import Dict, List, Optional, Sequence, Tuple

from dateutil import parser as dateutil_parser

_OCR_LOOKALIKE_TRANS = str.maketrans(
    {
        "O": "0",
        "o": "0",
        "I": "1",
        "l": "1",
        "S": "5",
        "s": "5",
        "B": "8",
    }
)

_CURRENCY_MAP: Dict[str, str] = {
    "₹": "INR",
    "rs": "INR",
    "rs.": "INR",
    "inr": "INR",
    "rupee": "INR",
    "rupees": "INR",
    "$": "USD",
    "us$": "USD",
    "usd": "USD",
    "dollar": "USD",
    "dollars": "USD",
    "€": "EUR",
    "eur": "EUR",
    "euro": "EUR",
    "euros": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "pound": "GBP",
    "pounds": "GBP",
}

_UNITS: Dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}

_TENS: Dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

_SCALES: Dict[str, int] = {
    "hundred": 100,
    "thousand": 1_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "million": 1_000_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
    "billion": 1_000_000_000,
}

_ISO_DATE_RE = re.compile(r"^\s*(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})\s*$")
_NUMERIC_DATE_RE = re.compile(r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\s*$")
_INLINE_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b")
_ALPHA_MONTH_RE = re.compile(r"[A-Za-z]{3,}")


class Timer:
    """Context manager that measures elapsed milliseconds and logs stage timing."""

    def __init__(
        self,
        stage: str,
        request_id: Optional[str] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.stage = stage
        self.request_id = request_id or "-"
        self.logger = logger or logging.getLogger("intellidocs")
        self.elapsed_ms: int = 0
        self._start: float = 0.0

    def __enter__(self) -> "Timer":
        self._start = time.perf_counter()
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.elapsed_ms = int(round((time.perf_counter() - self._start) * 1000))
        self.logger.info(
            "request_id=%s stage=%s duration_ms=%d",
            self.request_id,
            self.stage,
            self.elapsed_ms,
        )


class RequestTimeoutError(Exception):
    """Raised when total request time exceeds configurable REQUEST_TIMEOUT_S."""

    def __init__(
        self,
        request_id: str,
        stage: str,
        elapsed_s: float,
        timeout_s: float,
    ) -> None:
        self.request_id = request_id
        self.stage = stage
        self.elapsed_s = elapsed_s
        self.timeout_s = timeout_s
        super().__init__(
            f"Request exceeded REQUEST_TIMEOUT_S={timeout_s:.1f}s during '{stage}' "
            f"(elapsed {elapsed_s:.1f}s)."
        )


def check_deadline(
    deadline: Optional[float],
    *,
    request_id: str,
    stage: str,
    timeout_s: float,
    t_start: float,
) -> None:
    """Raise RequestTimeoutError when monotonic deadline has been exceeded."""
    if deadline is not None and time.perf_counter() > deadline:
        raise RequestTimeoutError(
            request_id=request_id,
            stage=stage,
            elapsed_s=time.perf_counter() - t_start,
            timeout_s=timeout_s,
        )


def sha256_bytes(data: bytes) -> str:
    """Return the hex SHA-256 digest of a byte buffer."""
    return hashlib.sha256(data).hexdigest()


def cleanup_old_debug_dirs(
    base_dir: Path = Path("debug_out"), max_age_hours: int = 24
) -> int:
    """Delete subdirectories in debug_out older than max_age_hours; return count removed."""
    if not base_dir.exists() or not base_dir.is_dir():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for child in base_dir.iterdir():
        if child.is_dir():
            try:
                if child.stat().st_mtime < cutoff:
                    shutil.rmtree(child, ignore_errors=True)
                    removed += 1
            except OSError:
                continue
    return removed


def collapse_ws(text: str) -> str:
    """Lowercase text and collapse runs of whitespace/newlines to a single space."""
    return re.sub(r"\s+", " ", text or "").strip().lower()


def strip_ws(text: str) -> str:
    """Lowercase text with all whitespace and line breaks removed."""
    return re.sub(r"\s+", "", text or "").lower()


def strip_punct_ws(text: str) -> str:
    """Lowercase text keeping only alphanumeric characters (ignores whitespace and punctuation)."""
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def map_ocr_lookalikes(text: str) -> str:
    """Map common OCR look-alike characters (O/0, I/l/1, S/5, B/8) and strip whitespace."""
    mapped = (text or "").translate(_OCR_LOOKALIKE_TRANS)
    return re.sub(r"\s+", "", mapped).lower()


def digits_stream(text: str) -> str:
    """Extract only ASCII digit characters from text in order."""
    return re.sub(r"\D", "", text or "")


def parse_amount(raw: Optional[str]) -> Optional[float]:
    """Parse monetary/numeric strings with ₹/$/€/£ symbols and Indian lakh or EU commas."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None

    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1].strip()
    if s.startswith("-"):
        negative = True
        s = s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()

    # Strip currency markers and trailing /-
    s = re.sub(r"(?i)(?<![A-Za-z])(?:us\$|inr|usd|eur|gbp|rs\.?)(?=\s*[\d.,+\-]|\b)", "", s)
    s = s.replace("₹", "").replace("$", "").replace("€", "").replace("£", "")
    s = re.sub(r"/-\s*$", "", s).strip()
    # Collapse spaces around commas/decimals inserted by OCR, reject multiple distinct numbers
    s = re.sub(r"(?<=[,\d])\s+(?=[,\d.])", "", s)
    if not s or not re.search(r"\d", s):
        return None
    if re.search(r"[^\d.,]", s):
        return None

    has_comma = "," in s
    has_dot = "." in s

    if has_comma and has_dot:
        # Decide decimal separator by whichever appears last
        if s.rfind(",") > s.rfind("."):
            # EU style: 1.234,56
            num_str = s.replace(".", "").replace(",", ".")
        else:
            # Standard or Indian lakh style: 1,23,323.40 or 1,234.56
            num_str = s.replace(",", "")
    elif has_comma and not has_dot:
        parts = s.split(",")
        # Indian/US grouping e.g. 1,23,000 or 12,500 vs EU decimal e.g. 123,45
        if len(parts) == 2 and len(parts[1]) in (1, 2) and len(parts[0]) <= 3:
            num_str = f"{parts[0]}.{parts[1]}"
        else:
            num_str = s.replace(",", "")
    elif has_dot:
        # Handle multiple dots used as thousands separators (e.g. 1.234.567)
        if s.count(".") > 1:
            parts = s.split(".")
            if len(parts[-1]) <= 2:
                num_str = "".join(parts[:-1]) + "." + parts[-1]
            else:
                num_str = "".join(parts)
        else:
            num_str = s
    else:
        num_str = s

    try:
        val = float(num_str)
    except ValueError:
        return None
    return -val if negative else val


def format_normalized_amount(val: float) -> str:
    """Format a parsed monetary float cleanly without grouping commas."""
    if abs(val - round(val, 2)) < 1e-6:
        return f"{val:.2f}"
    return f"{val:.4f}".rstrip("0").rstrip(".")


def extract_numeric_tokens_for_grounding(text: str) -> List[Tuple[str, Optional[float]]]:
    """Find numeric spans inside page/evidence text and return (digit_stream, parsed_float)."""
    cleaned = re.sub(r"(?<=\d),\s+(?=\d)", ",", text or "")
    tokens = re.findall(r"\d[\d,.]*\d|\d", cleaned)
    results: List[Tuple[str, Optional[float]]] = []
    for tok in tokens:
        ds = digits_stream(tok)
        if ds:
            results.append((ds, parse_amount(tok)))
    return results


_DOLLAR_CUES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("USD", re.compile(r"(?i)(?:\b(?:usd|united\s+states|usa)\b|u\.s\.a\.?|us\$|\b(?:ein-\d{2}|irs|w-?9|sales\s+tax)\b)")),
    ("USD", re.compile(r"\b(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\s+\d{5}(?:-\d{4})?\b")),
    ("CAD", re.compile(r"(?i)(?:\b(?:cad|canada|canadian|ontario|quebec|british\s+columbia|alberta|toronto|vancouver|montreal|gst/hst|hst)\b|(?:ca|c)\$)")),
    ("AUD", re.compile(r"(?i)(?:\b(?:aud|australia|australian|abn|acn|sydney|melbourne|brisbane|perth)\b|(?:au|a)\$)")),
    ("SGD", re.compile(r"(?i)(?:\b(?:sgd|singapore|uen)\b|sg?\$)")),
    ("NZD", re.compile(r"(?i)(?:\b(?:nzd|new\s+zealand|auckland|wellington)\b|nz\$)")),
    ("HKD", re.compile(r"(?i)(?:\b(?:hkd|hong\s+kong)\b|hk\$)")),
    ("MXN", re.compile(r"(?i)(?:\b(?:mxn|mexico|rfc)\b|mx\$)")),
)

_KRONA_CUES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("SEK", re.compile(r"(?i)\b(?:sek|sweden|swedish|sverige|stockholm|krona|kronor|moms|org\.?\s*nr)\b")),
    ("NOK", re.compile(r"(?i)\b(?:nok|norway|norwegian|norge|oslo|mva)\b")),
    ("DKK", re.compile(r"(?i)\b(?:dkk|denmark|danish|danmark|copenhagen|københavn|cvr)\b")),
    ("ISK", re.compile(r"(?i)\b(?:isk|iceland|icelandic|reykjavik|kennitala)\b")),
)

_YEN_CUES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("JPY", re.compile(r"(?i)(?:\b(?:jpy|japan|japanese|tokyo|osaka|yen)\b|円)")),
    ("CNY", re.compile(r"(?i)(?:\b(?:cny|rmb|china|chinese|beijing|shanghai|yuan)\b|元)")),
)


def normalize_currency(raw: Optional[str]) -> Optional[str]:
    """Normalize currency symbols/names into 3-letter ISO codes when recognized."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    key = s.lower().strip()
    if key in _CURRENCY_MAP:
        return _CURRENCY_MAP[key]
    for sym, code in _CURRENCY_MAP.items():
        if sym in ("₹", "$", "€", "£") and sym in s:
            return code
    if re.fullmatch(r"[A-Za-z]{3}", s):
        return s.upper()
    return None


def _resolve_from_cues(
    cues: Tuple[Tuple[str, re.Pattern[str]], ...], context: str
) -> Optional[str]:
    """Return unique ISO code matched by supporting context cues, else None."""
    if not context.strip():
        return None
    matched = {code for code, pat in cues if pat.search(context)}
    if len(matched) == 1:
        return next(iter(matched))
    return None


def normalize_currency_with_ambiguity(
    raw: Optional[str],
    doc_texts: Sequence[str] = (),
    field_values: Optional[Dict[str, Optional[str]]] = None,
) -> Tuple[Optional[str], bool, bool]:
    """Normalize currency, deferring ambiguous symbols ($, kr, ¥) unless supported by context."""
    if raw is None:
        return None, False, False
    s = str(raw).strip()
    if not s:
        return None, False, False
    key = s.lower().strip().rstrip(".")

    # Explicit 3-letter ISO code or prefixed symbol (e.g., US$, CA$, A$, NZ$, S$, HK$, R$)
    if re.fullmatch(r"[A-Za-z]{3}", s):
        return s.upper(), True, False
    explicit_prefixes: Tuple[Tuple[re.Pattern[str], str], ...] = (
        (re.compile(r"(?i)^us\$$"), "USD"),
        (re.compile(r"(?i)^(?:ca|c)\$$"), "CAD"),
        (re.compile(r"(?i)^(?:au|a)\$$"), "AUD"),
        (re.compile(r"(?i)^nz\$$"), "NZD"),
        (re.compile(r"(?i)^sg?\$$"), "SGD"),
        (re.compile(r"(?i)^hk\$$"), "HKD"),
        (re.compile(r"(?i)^mx\$$"), "MXN"),
        (re.compile(r"(?i)^r\$$"), "BRL"),
    )
    for pat, code in explicit_prefixes:
        if pat.match(s):
            return code, True, False

    unambiguous_words = {
        "₹": "INR",
        "rs": "INR",
        "inr": "INR",
        "rupee": "INR",
        "rupees": "INR",
        "€": "EUR",
        "eur": "EUR",
        "euro": "EUR",
        "euros": "EUR",
        "£": "GBP",
        "gbp": "GBP",
        "pound": "GBP",
        "pounds": "GBP",
    }
    if key in unambiguous_words:
        return unambiguous_words[key], True, False
    for sym, code in (("₹", "INR"), ("€", "EUR"), ("£", "GBP")):
        if sym in s:
            return code, True, False

    context_parts = [t for t in doc_texts if t]
    if field_values:
        context_parts.extend(str(v) for v in field_values.values() if v)
    context = "\n".join(context_parts)

    # Ambiguous symbols requiring a supporting ISO code, country, or tax cue
    if key in {"$", "dollar", "dollars"} or ("$" in s and re.fullmatch(r"[\s$]+", s)):
        resolved = _resolve_from_cues(_DOLLAR_CUES, context)
        if resolved:
            return resolved, True, False
        return None, True, True

    if key in {"kr", "krona", "kronor", "krone", "kroner"}:
        resolved = _resolve_from_cues(_KRONA_CUES, context)
        if resolved:
            return resolved, True, False
        return None, True, True

    if key in {"¥", "￥", "yen", "yuan"}:
        resolved = _resolve_from_cues(_YEN_CUES, context)
        if resolved:
            return resolved, True, False
        return None, True, True

    return None, False, False


def normalize_boolean(raw: Optional[str]) -> Optional[str]:
    """Normalize boolean-like strings (Yes/No, Signed/Unsigned, True/False)."""
    if raw is None:
        return None
    key = collapse_ws(str(raw))
    if key in {"yes", "true", "signed", "present", "y", "1", "ok"}:
        return "true"
    if key in {"no", "false", "unsigned", "absent", "n", "0"}:
        return "false"
    return None


def infer_document_dayfirst(
    date_strings: Sequence[Optional[str]],
    doc_texts: Sequence[str],
    field_values: Dict[str, Optional[str]],
) -> Optional[bool]:
    """Infer DD/MM vs MM/DD date order for a document from unambiguous dates then context."""
    dayfirst_votes = 0
    monthfirst_votes = 0

    def _inspect_pairs(pairs: Sequence[Tuple[str, str]]) -> None:
        nonlocal dayfirst_votes, monthfirst_votes
        for p1_s, p2_s in pairs:
            p1, p2 = int(p1_s), int(p2_s)
            if p1 > 12 and 1 <= p2 <= 12:
                dayfirst_votes += 1
            elif p2 > 12 and 1 <= p1 <= 12:
                monthfirst_votes += 1

    # (a) First inspect extracted date fields
    extracted_pairs: List[Tuple[str, str]] = []
    for ds in date_strings:
        if not ds or _ALPHA_MONTH_RE.search(ds) or _ISO_DATE_RE.match(ds):
            continue
        m = _NUMERIC_DATE_RE.match(ds)
        if m:
            extracted_pairs.append((m.group(1), m.group(2)))
    _inspect_pairs(extracted_pairs)

    # Fallback scan of document text for other unambiguous dates
    if dayfirst_votes == 0 and monthfirst_votes == 0:
        text_pairs: List[Tuple[str, str]] = []
        for txt in doc_texts:
            for m in _INLINE_NUMERIC_DATE_RE.finditer(txt or ""):
                text_pairs.append((m.group(1), m.group(2)))
        _inspect_pairs(text_pairs)

    if dayfirst_votes > monthfirst_votes:
        return True
    if monthfirst_votes > dayfirst_votes:
        return False

    # (b) Currency or tax context across fields and document text
    joined_text = "\n".join(t for t in doc_texts if t)
    curr_norm = normalize_currency(field_values.get("currency"))
    has_gstin_value = bool(
        re.search(r"\b\d{2}[A-Z]{5}\d{4}[A-Z]\dZ[A-Z\d]\b", joined_text)
        or (field_values.get("vendor_tax_id") and "gstin" in joined_text.lower())
        or (field_values.get("buyer_tax_id") and "gstin" in joined_text.lower())
    )
    has_inr_cue = (
        curr_norm == "INR"
        or "₹" in joined_text
        or bool(re.search(r"(?i)\b(?:inr|gstin|cgst|sgst|igst)\b", joined_text))
        or bool(re.search(r"(?i)\brs\.?\s*\d", joined_text))
        or has_gstin_value
    )
    has_usd_cue = (
        curr_norm == "USD"
        or "$" in joined_text
        or bool(re.search(r"(?i)\b(?:usd|ein-\d{2})\b", joined_text))
    )

    if has_inr_cue and not has_usd_cue:
        return True
    if has_usd_cue and not has_inr_cue:
        return False
    if has_inr_cue and has_gstin_value:
        return True
    return None


def parse_date_with_ambiguity(
    raw: Optional[str], inferred_dayfirst: Optional[bool]
) -> Tuple[Optional[str], bool, bool]:
    """Parse a date string to ISO YYYY-MM-DD and report (normalized, format_valid, is_ambiguous)."""
    if raw is None:
        return None, False, False
    s = str(raw).strip()
    if not s:
        return None, False, False

    iso_match = _ISO_DATE_RE.match(s)
    if iso_match:
        try:
            dt = dateutil_parser.parse(s, yearfirst=True)
            return dt.strftime("%Y-%m-%d"), True, False
        except (ValueError, OverflowError):
            return s, False, False

    if _ALPHA_MONTH_RE.search(s):
        try:
            dt = dateutil_parser.parse(s, dayfirst=True)
            return dt.strftime("%Y-%m-%d"), True, False
        except (ValueError, OverflowError):
            return s, False, False

    num_match = _NUMERIC_DATE_RE.match(s)
    if num_match:
        p1, p2 = int(num_match.group(1)), int(num_match.group(2))
        if p1 == 0 or p2 == 0 or (p1 > 12 and p2 > 12):
            return s, False, False

        if p1 > 12:
            dayfirst_choice: Optional[bool] = True
            ambiguous = False
        elif p2 > 12:
            dayfirst_choice = False
            ambiguous = False
        elif p1 == p2:
            dayfirst_choice = True
            ambiguous = False
        elif inferred_dayfirst is not None:
            dayfirst_choice = inferred_dayfirst
            ambiguous = False
        else:
            # Ambiguous numeric date and no document context could disambiguate
            try:
                dateutil_parser.parse(s, dayfirst=True)
            except (ValueError, OverflowError):
                return s, False, False
            return s, True, True

        try:
            dt = dateutil_parser.parse(s, dayfirst=bool(dayfirst_choice))
            return dt.strftime("%Y-%m-%d"), True, ambiguous
        except (ValueError, OverflowError):
            return s, False, False

    # Reject pure plain integers/random words without separators
    if not re.search(r"[/.\-\s]", s):
        return s, False, False
    try:
        dt = dateutil_parser.parse(s, dayfirst=bool(inferred_dayfirst))
        return dt.strftime("%Y-%m-%d"), True, False
    except (ValueError, OverflowError):
        return s, False, False


def _parse_int_words(tokens: Sequence[str]) -> Optional[int]:
    """Parse an English integer word sequence (supporting Indian lakh/crore and Western scales)."""
    if not tokens:
        return None
    total = 0
    current = 0
    matched_any = False

    for tok in tokens:
        if tok == "and":
            continue
        if tok in _UNITS:
            current += _UNITS[tok]
            matched_any = True
        elif tok in _TENS:
            current += _TENS[tok]
            matched_any = True
        elif tok == "hundred":
            current = (current or 1) * 100
            matched_any = True
        elif tok in _SCALES:
            scale = _SCALES[tok]
            current = (current or 1) * scale
            total += current
            current = 0
            matched_any = True
        elif re.fullmatch(r"\d+", tok):
            current += int(tok)
            matched_any = True
        else:
            return None

    return (total + current) if matched_any else None


def words_to_number(text: Optional[str]) -> Optional[float]:
    """Convert English currency amount-in-words (with lakhs/crores/paise/cents) to float."""
    if text is None:
        return None
    s = str(text).lower().strip()
    if not s:
        return None

    # Handle explicit fractional endings like "and 50/100"
    frac_value = 0.0
    slash_frac = re.search(r"\b(?:and\s+)?(\d{1,2})\s*/\s*100\b", s)
    if slash_frac:
        frac_value = int(slash_frac.group(1)) / 100.0
        s = s[: slash_frac.start()].strip()

    s = re.sub(
        r"\b(inr|usd|eur|gbp|rupees?|indian rupees|dollars?|us dollars|euros?|pounds?|only|sum of)\b",
        " ",
        s,
    )
    s = s.replace("-", " ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    tokens = [t for t in s.split() if t]
    if not tokens:
        return None

    # Split optional "... and <minor_words> paise|cents|pence"
    minor_idx = None
    for idx, tok in enumerate(tokens):
        if tok in {"paise", "paisa", "cents", "cent", "pence"}:
            minor_idx = idx
            break

    if minor_idx is not None:
        and_idx = None
        for idx in range(minor_idx - 1, -1, -1):
            if tokens[idx] == "and":
                and_idx = idx
                break
        if and_idx is None:
            return None
        major_val = _parse_int_words(tokens[:and_idx])
        minor_val = _parse_int_words(tokens[and_idx + 1 : minor_idx])
        if major_val is None or minor_val is None:
            return None
        return float(major_val) + float(minor_val) / 100.0 + frac_value

    major_val = _parse_int_words(tokens)
    if major_val is None:
        return None
    return float(major_val) + frac_value

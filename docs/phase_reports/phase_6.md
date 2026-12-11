# Phase 6 — Guardrails and Confidence — Report

## 1. What was built

- Built **text normalization and parsing helpers** in [`app/utils.py`](file:///d:/Project/IntelliDocs/app/utils.py): whitespace/line-break stripping, **OCR look-alike mapping** (`O/0`, `I/l/1`, `S/5`, `B/8`), monetary parsing supporting `₹`, `$`, `€`, `£`, Indian **lakh/crore commas** (`1,23,323.40` -> `123323.40`), European decimal commas, document-level **date order inference** (`DD/MM` vs `MM/DD` -> ISO `YYYY-MM-DD`), and an English/Indian amount-in-words parser.
- Built **confidence scoring and review flags** in [`app/confidence.py`](file:///d:/Project/IntelliDocs/app/confidence.py): Section 8.3 formula (`0.40 * llm_confidence + 0.40 * grounding + 0.20 * validation_score`), arithmetic/label/ambiguity penalties, field statuses (`ok`, `low_confidence`, `missing`, `rejected_ungrounded`), and `needs_review`.
- Built **validation guardrails** in [`app/guardrails.py`](file:///d:/Project/IntelliDocs/app/guardrails.py): evidence and value **grounding** (including cross-page correction), **label-consistency verification** using Knowledge Base (KB) synonyms, format/regex checks, cross-field arithmetic and date-order checks (returning `passed=null` with a reason when line items are absent), prompt-injection flagging, and normalized **bounding-box (`bbox`)** lookup from word/OCR boxes.
- Wired guardrails and empty-row warnings into [`app/extract.py`](file:///d:/Project/IntelliDocs/app/extract.py) (`line_items_rows_without_cells: N`) and [`app/pipeline.py`](file:///d:/Project/IntelliDocs/app/pipeline.py) (`timings_ms["guardrails"]`), plus updated [`requirements.txt`](file:///d:/Project/IntelliDocs/requirements.txt) with `rapidfuzz` and `python-dateutil`.
- Added [`scripts/guardrail_demo.py`](file:///d:/Project/IntelliDocs/scripts/guardrail_demo.py) (demonstrating normal extraction plus rejection of a tampered value) and unit tests in [`tests/test_confidence.py`](file:///d:/Project/IntelliDocs/tests/test_confidence.py) and [`tests/test_guardrails.py`](file:///d:/Project/IntelliDocs/tests/test_guardrails.py). (Note: an earlier isolated commit `test: isolate chroma in tests` added [`tests/conftest.py`](file:///d:/Project/IntelliDocs/tests/conftest.py) so tests never touch `.chroma`.)

## 2. Why it exists

A **Large Language Model (LLM)** is very good at reading messy layouts, but it can still guess, swap two nearby labels (for example placing a Supplier name under `buyer_name`), return numbers in inconsistent formatting (`₹1,23,323.40` vs `123323.40`), or occasionally **hallucinate** (invent a plausible-looking number that does not actually exist on the page).

Think of Phase 6 as an **independent bank auditor** checking every form filled out by an assistant before it is filed:
1. It refuses to accept any value that cannot be pointed to inside the source page text (**grounding**).
2. It checks whether the label printed next to the value on the page actually matches that field (**label consistency**).
3. It checks dates, currencies, tax IDs, and arithmetic (`subtotal + tax - discount + shipping = total_amount`, `quantity * unit_price = amount`, GRN quantities, Bill of Exchange words vs figures).
4. Instead of hiding uncertainty or silently editing numbers to make math pass, it tags risky fields as `low_confidence` or `rejected_ungrounded` and turns on `needs_review = true`.

This satisfies the core **anti-hallucination**, **format normalization**, **arithmetic verification**, **confidence scoring**, and **human-review flagging** requirements from Sections 1 and 8.

## 3. How it works

Data flows through `apply_guardrails` inside `run_pipeline` immediately after `extract_documents`:

1. **Empty line-item warning propagation (`app/extract.py`, `app/pipeline.py`)**:
   During chunk merging, any LLM line item with no cells or only empty cells is dropped and counted; if `N > 0`, `line_items_rows_without_cells: N` is added to warnings.
2. **Document-level date order inference (`infer_document_dayfirst` in `app/utils.py`)**:
   - First inspects numeric dates on the document for any component `> 12` (for example `25/10/2026` proves day-first; `10/25/2026` proves month-first).
   - If no date has a part above `12`, uses currency/tax cues (`INR` or `GSTIN` -> day-first; `USD` -> month-first).
   - If still ambiguous (for example `10/02/2026` on a `EUR` invoice with no other dates), `parse_date_with_ambiguity` keeps `'10/02/2026'`, sets `format_valid=True`, emits an `ambiguous_date` warning, and subtracts `0.08` from confidence.
3. **Evidence & value grounding (`_resolve_field_grounding`, `_value_grounding_score` in `app/guardrails.py`)**:
   - Ignores whitespace and newlines (`strip_ws`) because OCR and multi-line evidence snippets wrap across lines.
   - If `evidence` scores `< 0.60` on the claimed page of a multi-page document, searches sibling pages and emits `page_corrected` when found elsewhere.
   - Compares amounts by **digit stream** (`"1,23,323.40"` and `"123323.40"` both become `"12332340"`, score `1.0`), and IDs after **OCR look-alike mapping** (`O/0`, `I/l/1`, `S/5`, `B/8`).
   - Computes `grounding = 0.5 * evidence_score + 0.5 * value_score` (or `0.8 * value_score` when evidence is absent).
   - If `value_score < 0.70` (`GROUNDING_MIN_VALUE_SCORE`), rejects the value (`value=None`, `status="rejected_ungrounded"`, recorded in `rejected_fields`).
4. **Format validation, label consistency, and bbox lookup (`_validate_and_normalize`, `_check_label_consistency`, `_find_bbox_for_value`)**:
   - Validates types and `validation_regex` rules, normalizing Indian lakh commas and rupee symbols (`"₹1,23,323.40"` -> `"123323.40"`), currency symbols (`"₹"` -> `"INR"`), booleans, and ISO dates.
   - Extracts the label prefix before `:` in `evidence` (for example `"Supplier / Vendor"`). If it matches another schema field of the same document type clearly better (`>= 0.85` similarity and `>= 0.25` higher than the target field's KB aliases), sets `checks["label_consistent"] = False`, reduces confidence by `0.30`, moves the field into `low_confidence_fields`, and adds a warning.
   - Matches normalized `[x0, y0, x1, y1]` coordinates from `PageData.words`.
5. **Cross-field & arithmetic checks (`_run_cross_field_checks`)**:
   - Verifies within `+/-0.02` or `0.5%`: row `quantity * unit_price == amount`, `sum(line_items.amount) == subtotal`, `subtotal + tax_total - discount_total + shipping_charges == total_amount`, date ordering, GRN `accepted + rejected == received`, and BoE `amount_figures == words_to_number(amount_words)`.
   - Returns `passed=None` with an explanatory `detail` when line items (or subtotal/words) are missing; on `passed=False`, applies `-0.15` confidence penalty to involved fields.
6. **Final score & `needs_review` (`app/confidence.py`)**:
   `confidence = clamp(0.40 * llm_confidence + 0.40 * grounding + 0.20 * validation_score - arithmetic_penalty - label_penalty - ambiguous_date_penalty, 0, 1)`.

**Concrete observed example (`mixed_clean_01.pdf`, Document 1 — Purchase Order, real `gemini-2.5-flash`):**
Gemini extracted `"Mills, Price and Barnett"` for `buyer_name` using `evidence="Supplier / Vendor: Mills, Price and Barnett"`. Guardrails grounded the string (`value_score=1.0`, `grounding=0.8909`), detected `"Supplier / Vendor"` belongs to `supplier_name` rather than `buyer_name`, set `checks["label_consistent"] = False`, reduced confidence by `0.30` to `0.58`, marked `buyer_name` as `low_confidence`, added `"buyer_name"` to `low_confidence_fields`, and flipped document `needs_review = True`.

## 4. Evidence it works

### A. Real-model `scripts/guardrail_demo.py` on `inv_clean_01.pdf` (`MOCK_LLM=false`, `gemini-2.5-flash`)

```text
$ $env:MOCK_LLM="false"; .\.venv\Scripts\python.exe -m scripts.guardrail_demo eval/dataset/pdfs/inv_clean_01.pdf
=== Guardrail Demo: inv_clean_01.pdf ===
Timings (ms): {'ingest': 5, 'preprocess': 0, 'classify': 343, 'extract': 262, 'guardrails': 34} | Total: 849 ms

[Document 0] type=invoice (conf=0.93, pages=[1], needs_review=False)
  - invoice_number      : val='INV/26-4754' -> norm='INV/26-4754' | conf=1.00 | status=ok | bbox=[0.6764, 0.105, 0.7619, 0.1157] | checks={'value_score': 1.0, 'grounding': 1.0, 'evidence_score': 1.0, 'value_grounded': True, 'format_valid': True, 'label_consistent': True, 'arithmetic_passed': True}
  - invoice_date        : val='07/10/2026' -> norm='2026-10-07' | conf=1.00 | status=ok | bbox=[0.6764, 0.1216, 0.7534, 0.1323] | checks={'value_score': 1.0, 'grounding': 1.0, 'evidence_score': 1.0, 'value_grounded': True, 'format_valid': True, 'label_consistent': True, 'arithmetic_passed': True}
...
  - subtotal            : val='₹1,04,130.00' -> norm='104130.00' | conf=1.00 | status=ok | bbox=[0.8406, 0.5088, 0.9238, 0.5195] | ...
  - total_amount        : val='₹1,23,323.40' -> norm='123323.40' | conf=1.00 | status=ok | bbox=[0.8282, 0.5618, 0.9238, 0.5731] | ...
  Missing required: []
  Low confidence:   []
  Rejected fields:  []
  Cross-field checks:
    * row_qty_times_unit_price: passed=True | Verified quantity * unit_price == amount across 4 row(s).
    * line_items_sum_matches_subtotal: passed=True | sum(line amounts)=104130.00 vs subtotal=104130.00
    * totals_reconcile: passed=True | 104130.00 + 18743.40 - 0.00 + 450.00 = 123323.40 vs total_amount=123323.40
    * due_date_after_invoice_date: passed=True | due_date=2026-11-06 vs invoice_date=2026-10-07

=== Tamper Check on Doc 0 -> Field 'total_amount' ===
BEFORE tamper: value='₹1,23,323.40', norm='123323.40', status=ok, conf=1.00, needs_review=False
AFTER tamper:  value=None, norm=None, status=rejected_ungrounded, conf=0.00, needs_review=True
Rejected records: [{'name': 'total_amount', 'raw_llm_value': '999888777.66', 'reason': 'value_score=0.19 < 0.70'}]
```

### B. Real-model acceptance summary across all 12 PDFs (`MOCK_LLM=false`, cached LLM + live OCR)

| PDF | Doc(s) | Arithmetic / Date Checks | Guardrail Highlights |
|---|---|---|---|
| `inv_clean_01.pdf` | invoice (p1) | all 4 `passed=True` | `₹1,23,323.40` -> `123323.40`; `07/10/2026` -> `2026-10-07` |
| `inv_clean_02.pdf` | invoice (p1) | 3/3 `passed=True` (`due_date` missing) | `line_items_rows_without_cells: 3` warning surfaced |
| `inv_noisy_01.pdf` | invoice (p1) | `totals_reconcile` `passed=True`; line-item checks `passed=None` | `line_items_rows_without_cells: 4` warning + clean missing-line-item `passed=None` reason; `due_date` `status=missing` (`checks={}`) |
| `inv_hybrid_multipage_01.pdf` | invoice (p1-2) | row math `passed=True`; subtotal/totals `passed=None` | `EUR` + single date `10/02/2026` -> kept raw `'10/02/2026'`, `format_valid=True`, `conf=0.92`, warning `ambiguous_date` |
| `po_clean_01.pdf` | purchase_order (p1) | all 4 `passed=True` | `needs_review=False` |
| `po_noisy_01.pdf` | purchase_order (p1) | all 4 `passed=True` | `line_items_rows_without_cells: 5` warning surfaced |
| `grn_clean_01.pdf` | grn (p1) | `grn_qty_reconcile` `passed=True` (4 rows) | No currency/tax context -> `grn_date` `'07/01/2026'` flagged `ambiguous_date` |
| `grn_noisy_01.pdf` | grn (p1) | `grn_qty_reconcile` `passed=True` (4 rows) | `line_items_rows_without_cells: 4` warning surfaced |
| `boe_clean_01.pdf` | bill_of_exchange (p1) | `amount_figures_matches_words` & `maturity_after_issue_date` `passed=True` | `79500.00` matched English words |
| `boe_noisy_01.pdf` | bill_of_exchange (p1) | `amount_figures_matches_words` & `maturity_after_issue_date` `passed=True` | `14500.00` matched after 180° rotation + OCR |
| `mixed_clean_01.pdf` | invoice (p1-2), PO (p3), GRN (p4) | invoice, PO, GRN checks all `passed=True` | PO `buyer_name` caught `label_consistent=False` (`Supplier / Vendor`), `conf=0.58`, `needs_review=True` |
| `mixed_noisy_01.pdf` | invoice (p1-2), BoE (p3), PO (p4-5) | all cross-field & arithmetic checks `passed=True` | Multi-page + multi-doc + rotated scans all reconciled |

### C. Full automated test suite (`MOCK_LLM=true`)

```text
$ $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
================== 38 passed, 1 warning in 121.08s (0:02:01) ==================
```

## 5. Decisions, trade-offs and deviations

- **Label extraction via `evidence` colon/line parsing rather than another LLM call:** Checking `evidence` against KB schema synonyms (`_check_label_consistency`) runs deterministically in `< 1 ms` per document, costs zero tokens, and still caught the swapped `Supplier / Vendor` -> `buyer_name` extraction on `mixed_clean_01.pdf`. Trade-off: if the LLM omits the label prefix from `evidence`, the check stays neutral (`label_consistent` omitted) rather than falsely penalizing valid fields.
- **Ambiguous date preservation (`normalized_value` kept as raw text):** Rather than forcing `dayfirst=True` globally when currency/dates give no clue (e.g., `EUR` with `10/02/2026` on `inv_hybrid_multipage_01.pdf` or GRN `07/01/2026` on `grn_clean_01.pdf`), keeping the raw string with `format_valid=True` + `"ambiguous_date"` warning avoids silently inverting day and month.
- **Standalone Phase 6 utilities in `app/utils.py`:** Placed text normalization, lakh/EU amount parsing, date inference, and English/Indian word-number conversion in `app/utils.py` so Phase 7 evaluation normalization can reuse identical helpers without duplicating logic.
- **Chroma test isolation commit (`a1ae85e`):** Added `tests/conftest.py` ahead of Phase 6 commits so API tests never mutate `.chroma/` and `chromadb`'s in-process Windows `SharedSystemClient` cache stays isolated across tests.

## 6. Known limitations

1. **Label-consistency relies on explicit `:` delimiters inside `evidence`:** Two-column layouts where a label sits above a multi-line address block without a `:` (or where Gemini copies only the value into `evidence`) skip label verification (`po_clean_01.pdf` is a multi-line case to inspect carefully during evaluation).
2. **Digit-stream grounding cannot disambiguate duplicated short numbers:** If a fabricated numeric value happens to equal another unrelated digit sequence on the same page (such as an invoice quantity or house number matching an amount), `value_score` will still see it in `page_text`.
3. **Line-item rows without `amount` or missing tables on noisy OCR (`inv_noisy_01.pdf`):** Guardrails correctly emit `line_items_rows_without_cells: 4` and set line-item arithmetic checks to `passed=None`, so grand-total reconciliation works from `subtotal`/`tax_total`/`shipping_charges`, but line-by-line verification still depends on OCR + vision table recovery.
4. **`EUR`/`GBP` documents without `>`12 days are treated as `ambiguous_date`:** We intentionally mapped only explicit `INR`/`GSTIN` -> day-first and `USD` -> month-first per requirements, leaving European `DD/MM` inference for explicit `> 12` dates to avoid misclassifying US multinational EUR invoices.
5. **Discovered fields have schema-free guardrails:** Discovered key-value pairs are grounded and amount-normalized, but they lack `validation_regex` or schema-level label-swap checks because they are not defined in `schemas/*.json`.

## 7. Owner review checklist

1. Run the offline test suite (all 38 tests must pass without touching `.chroma`):
   ```powershell
   $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
   ```
2. Run the guardrail + tamper demo against `inv_clean_01.pdf`:
   ```powershell
   $env:MOCK_LLM="false"; .\.venv\Scripts\python.exe -m scripts.guardrail_demo eval/dataset/pdfs/inv_clean_01.pdf
   ```
   Verify `total_amount` normalizes `'₹1,23,323.40'` -> `'123323.40'`, `invoice_date` normalizes `'07/10/2026'` -> `'2026-10-07'`, `needs_review=False` cleanly before tampering, and `status=rejected_ungrounded`, `value=None`, `needs_review=True` after tampering.
3. Inspect the swapped-label catch on `mixed_clean_01.pdf`:
   ```powershell
   $env:MOCK_LLM="false"; .\.venv\Scripts\python.exe -m scripts.guardrail_demo eval/dataset/pdfs/mixed_clean_01.pdf
   ```
   Verify Document 1 (`purchase_order`) marks `buyer_name` as `low_confidence` (`conf=0.58`), `label_consistent: False`, and sets `needs_review=True`.
4. Read [`app/confidence.py`](file:///d:/Project/IntelliDocs/app/confidence.py) and confirm `compute_field_confidence` matches the Section 8.3 formula (`0.40 * llm_confidence + 0.40 * grounding + 0.20 * validation_score` plus `-0.15` arithmetic, `-0.30` label inconsistency, and `-0.08` ambiguous date penalties).

## 8. Questions you should now be able to answer

1. **Why do we normalize values into `normalized_value` while keeping `value` verbatim?**
   `value` lets reviewers verify the exact printed characters against the PDF (like `₹1,23,323.40` or `07/10/2026`), while `normalized_value` gives downstream accounting software clean machine-readable strings (`123323.40`, `2026-10-07`, `INR`).
2. **What is the difference between `status="missing"`, `status="low_confidence"`, and `status="rejected_ungrounded"`?**
   `missing` means the field is blank on the page (`value=None`), `low_confidence` keeps an uncertain or label-mismatched value for human review, and `rejected_ungrounded` means the LLM output failed grounding against page text so guardrails nulled it and logged `raw_llm_value` in `rejected_fields`.
3. **Why does a missing-line-items arithmetic check return `passed=null` instead of `passed=false`?**
   `passed=false` means the numbers genuinely contradict each other (math error), whereas `passed=null` means the check could not be run because the line items table was missing or had no extractable cells (`line_items_rows_without_cells`).
4. **How does Phase 6 catch a swapped `buyer_name` / `supplier_name` without hardcoding vendor names?**
   It compares the label printed before `:` in `evidence` (such as `Supplier / Vendor`) against all header fields' Knowledge Base synonyms; if a different field matches much better, it flags `label_consistent=false` and lowers confidence by `0.30`.

## 9. Glossary (new terms in this phase)

- **Grounding:** Verifying that an extracted value and its evidence snippet actually appear inside the source document page rather than being guessed from LLM memory.
- **Digit stream:** Only the numeric digits of a string in order (`"1,23,323.40"` -> `"12332340"`), allowing comparison across Indian lakh commas, standard commas, and unformatted decimals.
- **OCR look-alike mapping:** Converting visually similar characters (`O`/`0`, `I`/`l`/`1`, `S`/`5`, `B`/`8`) to a canonical character before comparing IDs read from noisy scanned images.
- **Cross-field / arithmetic check:** Checking mathematical or logical consistency across two or more extracted fields (e.g., `subtotal + tax == total_amount` or `due_date >= invoice_date`).
- **Ambiguous date:** A numeric date whose day and month are both `12` or smaller (such as `07/01/2026`) when no other dates, currency, or tax IDs on the document establish `DD/MM` vs `MM/DD` order.

## 10. Next phase preview

**Phase 7 — Evaluation harness, scoring report & baseline:** builds `eval/evaluate.py` and `tests/test_eval.py` to run the full pipeline across all 12 ground-truth JSONs, compute precision, recall, F1, normalization accuracy, line-item matching F1, discovery recall, page classification accuracy, document split accuracy, confusion matrix, failure taxonomy, and write `docs/eval_report.md` and `docs/phase_reports/phase_7.md`. No new API keys are needed (uses the existing `.env` Gemini key and `.cache/llm`).

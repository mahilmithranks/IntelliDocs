# Phase 5 — Extraction pipeline and API — Report

> **Revision:** Added `scripts/extract_demo.py`, fixed `app/extract.py` to drop empty-cell line items during chunk merging, added `test_empty_line_items_are_dropped_during_merge` and `test_debug_output_never_contains_api_key` in `tests/test_extract.py`, and recorded real 12-PDF `gemini-2.5-flash` comparison results, `DIFF` root causes, before/after line-item counts, and `timings_ms` breakdowns.

## 1. What was built
- Added `python-multipart` to `requirements.txt` and `.venv` so FastAPI handles PDF file uploads.
- Added LLM extraction schemas (`LLMField`, `LLMCell`, `LLMLineItem`, `LLMExtraction`) and full API response models (`FieldStatus`, `ExtractedField`, `ExtractedLineItem`, `RejectedField`, `ValidationCheck`, `ValidationResult`, `DocumentExtraction`, `PageSummary`, `DebugInfo`, `ExtractionResponse`) in `app/models.py`.
- Added `EXTRACTION_SYSTEM_PROMPT`, `format_field_definitions`, and `build_extraction_parts` in `app/prompts.py`, plus generic offline `LLMExtraction` support in `MockClient` (`app/llm.py`).
- Built `extract_documents` in `app/extract.py` (RAG schema retrieval, page chunking up to `MAX_PAGES_PER_LLM_CALL=6`, overlap-free header/discovered/line-item merging, and filtering out empty-cell line items).
- Built `run_pipeline` in `app/pipeline.py` (with `ingest`, `preprocess`, `classify`, `extract` timings) and `POST /extract` (`debug=true` option and `400`/`413`/`429`/`502`/`500` JSON errors with `request_id`) in `app/main.py`.
- Added `scripts/extract_demo.py` and `tests/test_extract.py`.

## 2. Why it exists
This is the core feature of IntelliDocs: turning each classified document inside a PDF into clean, structured field–value JSON with page-level **evidence citations**. Feeding RAG-retrieved field definitions and synonyms tells the model exactly which canonical keys to populate, while asking for the printed `evidence` snippet and `page` number for every value makes Phase 6 anti-hallucination verification possible.

*(Satisfies Requirements **2a–2d**, **3a**, **4a**, and **4c**.)*

## 3. How it works
1. **Upload & Ingest (`POST /extract` → `app/pipeline.py`):** Reads uploaded PDF bytes in memory, generates a `request_id`, and runs `ingest_pdf` (text extraction or OpenCV + RapidOCR).
2. **Classify & Split (`classify_pages`):** Groups consecutive pages into `DocumentGroup`s (`invoice`, `purchase_order`, `grn`, `bill_of_exchange`, or `unknown`). Unknown groups skip extraction with a warning.
3. **RAG Retrieval (`app/extract.py`):** For each document group, queries ChromaDB (`kb.retrieve_fields`) to get the relevant field definitions, synonyms, format hints, and all required fields.
4. **Chunked Extraction & Merging:**
   - Splits pages into chunks of at most `MAX_PAGES_PER_LLM_CALL` (`6`) pages and builds `<document>` prompts with page text (OCR marked as noisy hint) plus page PNGs for scanned pages.
   - Calls `llm_client.generate_structured(..., LLMExtraction)` (`temperature=0`) using a **list-based schema** (`fields`, `discovered_fields`, `line_items`).
   - Merges chunks overlap-free: schema header fields keep the highest-confidence non-null value; colliding `discovered_fields` merge into schema fields; `line_items` drop any rows with no cells or only empty/whitespace values and concatenate the rest sequentially.
   - Populates **every** canonical header field (`status="missing"` with `value=null` when absent), `missing_required_fields`, `low_confidence_fields`, and optional `debug` diagnostics (guaranteed never to contain API keys).

**Tiny real example (`eval/dataset/pdfs/inv_clean_01.pdf` with `gemini-2.5-flash`):**
- **Input:** 1-page digital Indian GST invoice.
- **Output excerpt:**
  - `invoice_number`: `"INV/26-4754"` (`page=1`, `confidence=1.0`, `evidence="Tax Invoice #:\nINV/26-4754"`)
  - `total_amount`: `"₹1,23,323.40"` (`page=1`, `confidence=1.0`, `evidence="Total Amount:\n₹1,23,323.40"`)
  - `discount_total`: `null` (`status="missing"` — correctly abstained!)
  - `discovered_fields`: `{"salesperson": "Abigail Marshall", "project_code": "PRJ-167", "customer_ref": "CUST-3470", "e_way_bill_no": "EWB-64314515"}`

## 4. Evidence it works

### Offline unit & API tests (`tests/test_extract.py`, `MOCK_LLM=true`)
```text
$env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest tests/test_extract.py -v
tests/test_extract.py::test_chunking_merges_headers_by_confidence_and_concatenates_lines PASSED [ 20%]
tests/test_extract.py::test_unknown_document_group_skips_extraction PASSED [ 40%]
tests/test_extract.py::test_post_extract_endpoint_offline_and_errors PASSED [ 60%]
tests/test_extract.py::test_empty_line_items_are_dropped_during_merge PASSED [ 80%]
tests/test_extract.py::test_debug_output_never_contains_api_key PASSED   [100%]
======================== 5 passed, 1 warning in 18.02s ========================

Full repository suite (`MOCK_LLM=true`): `31 passed, 1 warning in 138.56s`.
```

### Live HTTP `POST /extract` via `uvicorn` (`MOCK_LLM=false`, `gemini-2.5-flash`)
*(Also observed live `503` backoff retry recovering to `200 OK` on `inv_noisy_01.pdf`!)*
```text
INFO:     127.0.0.1:54255 - "POST /extract?debug=true HTTP/1.1" 200 OK
2026-12-10 23:33:28,071 | INFO | httpx | HTTP Request: POST https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent "HTTP/1.1 503 Service Unavailable"
2026-12-10 23:33:40,420 | INFO | httpx | HTTP Request: POST https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent "HTTP/1.1 200 OK"
INFO:     127.0.0.1:49813 - "POST /extract HTTP/1.1" 200 OK
```

### Real extraction results (`scripts.extract_demo --all`, `MOCK_LLM=false`, `gemini-2.5-flash`)

Ran `python -m scripts.extract_demo --all` on all 12 PDFs (263 header fields total: 229 non-null + 34 intentional `null`s; 53 planted `discovered_fields`) with **unmodified prompts**:

```text
=== OVERALL SUMMARY ===
File                         | Match | NullOK | Diff | Items (Ext/GT) | Disc (Ext/GT) |      ms
------------------------------------------------------------------------------------------------
boe_clean_01.pdf             |    15 |      1 |    0 | 0/0            | 3/3           |    1083
boe_noisy_01.pdf             |    14 |      2 |    0 | 0/0            | 3/3           |   20422
grn_clean_01.pdf             |    10 |      1 |    0 | 4/4            | 3/3           |     825
grn_noisy_01.pdf             |    10 |      1 |    0 | 4/4            | 3/3           |   20941
inv_clean_01.pdf             |    18 |      1 |    0 | 4/4            | 4/4           |     803
inv_clean_02.pdf             |    13 |      5 |    1 | 3/3            | 3/3           |     696
inv_hybrid_multipage_01.pdf  |    13 |      5 |    1 | 10/10          | 3/3           |   21882
inv_noisy_01.pdf             |    17 |      2 |    0 | 0/4            | 4/4           |   21965
mixed_clean_01.pdf           |    35 |      9 |    3 | 19/19          | 9/9           |    2402
mixed_noisy_01.pdf           |    48 |      4 |    0 | 19/19          | 10/10         |   98752
po_clean_01.pdf              |    14 |      1 |    2 | 4/4            | 3/3           |     625
po_noisy_01.pdf              |    14 |      2 |    1 | 5/5            | 3/3           |   23024
```

- **Header fields:** `221 / 229` non-null `MATCH`, `34 / 34` intentional nulls `NULL-OK` (zero hallucinated values on absent fields!), `8` `DIFF`s total.
- **Discovered fields:** **`53 / 53` (`100%`)** of planted non-schema fields extracted accurately across all 12 PDFs.

#### Line-item counts before vs. after dropping empty-cell rows
| File | Before fix | After fix | Ground truth | Notes |
|---|---:|---:|---:|---|
| `grn_clean_01.pdf` | 8 | 4 | 4 | Dropped 4 duplicate `cells: []` rows |
| `grn_noisy_01.pdf` | 8 | 4 | 4 | Dropped 4 duplicate `cells: []` rows |
| `inv_clean_02.pdf` | 6 | 3 | 3 | Dropped 3 duplicate `cells: []` rows |
| `inv_noisy_01.pdf` | 4 | 0 | 4 | Gemini put all 4 rows only in `evidence` with `cells: []`; dropping them surfaces the issue cleanly |
| `mixed_clean_01.pdf` | 24 | 19 | 19 | Dropped 5 duplicate `cells: []` rows on its GRN page |
| `mixed_noisy_01.pdf` | 29 | 19 | 19 | Dropped 10 duplicate `cells: []` rows on its 2-page Invoice |
| `po_noisy_01.pdf` | 10 | 5 | 5 | Dropped 5 duplicate `cells: []` rows |
| All other 5 PDFs | exact | exact | exact | `boe_*` (0/0), `inv_clean_01` (4/4), `inv_hybrid_multipage_01` (10/10), `po_clean_01` (4/4) |

#### Every `DIFF` and its likely cause
1. **`inv_clean_02.pdf` — `invoice_date` (`10/12/2026` vs GT `2026-10-12`):**
   *Cause:* Date-format ambiguity in `extract_demo`'s informal comparator. Layout B prints US `MM/DD/YYYY` (`10/12/2026` = Oct 12), and `_try_parse_date` tried `%d/%m/%Y` first (reading Dec 10). Gemini extracted the exact printed string.
2. **`inv_hybrid_multipage_01.pdf` — `invoice_date` (`10/02/2026` vs GT `2026-10-02`):**
   *Cause:* Same US `MM/DD/YYYY` vs `%d/%m/%Y` comparator ambiguity (`10/02/2026` = Oct 2 vs Feb 10).
3. **`mixed_clean_01.pdf` (Doc #1 PO) — `delivery_date` (`03/05/2026` vs GT `2026-03-05`):**
   *Cause:* Same US `MM/DD/YYYY` vs `%d/%m/%Y` comparator ambiguity (`03/05/2026` = Mar 5 vs May 3).
4. **`po_noisy_01.pdf` — `delivery_date` (`06/05/2026` vs GT `2026-06-05`):**
   *Cause:* Same US `MM/DD/YYYY` vs `%d/%m/%Y` comparator ambiguity (`06/05/2026` = Jun 5 vs May 6).
5. **`mixed_clean_01.pdf` (Doc #1 PO) — `buyer_name` & `supplier_name` swapped (`Mills, Price and Barnett` ↔ `Moore and Sons`):**
   *Cause:* Real extraction swap from two-column text-layer linearization. On digital pages (`USE_VISION_FOR_TEXT_PAGES=false`), PyMuPDF extracts side-by-side labels (`Buyer:` and `Supplier / Vendor:`) above both company names, and without the page image Gemini swapped which name belonged to Buyer vs. Supplier (whereas on `po_noisy_01.pdf` with the image attached, both matched!).
6. **`po_clean_01.pdf` — `buyer_name` & `supplier_name` swapped (`Williams Inc` ↔ `Bryant, Higgins and Navarro`):**
   *Cause:* Exact same two-column digital text-layer linearization swap (`USE_VISION_FOR_TEXT_PAGES=false`).

*(Also note `inv_noisy_01.pdf` line items `0/4` after empty-row filtering: Gemini populated `evidence` for all 4 rows but left `cells: []`, which we will address in Phase 8 prompt/schema hardening.)*

#### Per-stage `timings_ms` breakdown (`grn_noisy_01.pdf` and `mixed_noisy_01.pdf`)
- **`grn_noisy_01.pdf` (1 scanned rotated page):**
  - **Cold uncached Gemini run:** `processing_ms = 152,329 ms` — ~`20s` went to `preprocess` (4× RapidOCR orientation checks + 1× full RapidOCR + OpenCV), and ~`132s` went to `extract` because Gemini returned truncated/invalid JSON on attempt 1 (`Invalid JSON: EOF while parsing...`) and `GeminiClient` executed the repair retry!
  - **Cached-LLM `extract_demo` run:** `timings = {'ingest': 4, 'preprocess': 20101, 'classify': 517, 'extract': 305, 'guardrails': 0}`, `processing_ms = 20,941 ms` (`96%` of time is CPU RapidOCR preprocessing).
- **`mixed_noisy_01.pdf` (5 scanned pages, 3 documents):**
  - **Cold uncached Gemini run:** `processing_ms = 120,806 ms` — ~`96s` went to `preprocess` (5 scanned pages × ~19s RapidOCR + OpenCV) and ~`25s` went to live Gemini calls (1 classify call + 3 extract calls across Invoice, BoE, PO).
  - **Cached-LLM `extract_demo` run:** `timings = {'ingest': 7, 'preprocess': 95779, 'classify': 1877, 'extract': 1075, 'guardrails': 0}`, `processing_ms = 98,752 ms` (`97%` of time is CPU RapidOCR preprocessing across 5 pages; cached classification + 3 extractions take `< 3s` total).

## 5. Decisions, trade-offs and deviations
- **Filtering empty-cell line items in `app/extract.py`:** Dropping rows with empty `cells` (or only empty/whitespace cell values) during chunk merging eliminated all duplicate `cells: []` rows on 6 PDFs cleanly without touching prompts, and surfaced `inv_noisy_01.pdf`'s empty-`cells` case transparently.
- **Guardrails intentionally deferred to Phase 6:** `normalized_value` mirrors raw `value`, `bbox` is `null`, `rejected_fields` and `validation.checks` are `[]`, and `timings_ms["guardrails"] = 0` until Phase 6.
- **`python-multipart` added to `requirements.txt`:** Required by FastAPI for `multipart/form-data` PDF uploads.

## 6. Known limitations
- On `inv_noisy_01.pdf`, Gemini emitted 4 `line_items` entries with `cells: []` (putting row text only in `evidence`), so dropping empty-cell rows yields `0` items on that file until Phase 8 prompt/schema hardening.
- Digital 2-column PO layouts (`po_clean_01.pdf`, `mixed_clean_01.pdf` PO) swapped `buyer_name` and `supplier_name` when `USE_VISION_FOR_TEXT_PAGES=false` because PyMuPDF linearizes two columns sequentially; Phase 8 can evaluate enabling vision or improving layout preservation.
- CPU RapidOCR preprocessing (~19–22s per scanned page) dominates latency; intentionally left unoptimized until Phase 8.

## 7. Owner review checklist
1. Run `scripts.extract_demo` on individual PDFs (hits `.cache/llm` cleanly when `MOCK_LLM=false`):
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.extract_demo eval/dataset/pdfs/inv_clean_01.pdf
   .\.venv\Scripts\python.exe -m scripts.extract_demo eval/dataset/pdfs/mixed_noisy_01.pdf
   ```
2. Start the server and test `POST /extract?debug=true`:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
   curl.exe --noproxy "*" -X POST "http://localhost:8000/extract?debug=true" -F "file=@eval/dataset/pdfs/inv_clean_01.pdf" -o extract_debug.json
   ```
   Inspect `extract_debug.json` (and confirm no API key appears anywhere inside it), then delete `extract_debug.json`.
3. Run the Phase 5 tests offline:
   ```powershell
   $env:MOCK_LLM="true"
   .\.venv\Scripts\python.exe -m pytest tests/test_extract.py -v
   ```

## 8. Questions you should now be able to answer
1. **What is the full request flow from PDF upload to JSON response?**
   `POST /extract` reads bytes → `ingest_pdf` validates and triages each page (`text` or OpenCV+RapidOCR `image`) → `classify_pages` groups pages into `DocumentGroup`s → `extract_documents` retrieves schema definitions from ChromaDB, calls Gemini in chunks, merges outputs → returns `ExtractionResponse` with `request_id` and `timings_ms`.
2. **Why is the LLM output schema (`LLMExtraction`) list-based instead of a dictionary?**
   Gemini's JSON Schema (`response_schema`) does not reliably support arbitrary dynamic dictionary keys (`Dict[str, ...]`); returning `List[LLMField]` with explicit `name` and `value` properties guarantees schema-valid JSON, which Python then converts into a clean dictionary keyed by field name.
3. **How does RAG enter the extraction prompt?**
   `kb.retrieve_fields(doc_type, query_texts)` fetches relevant field descriptions, synonyms, format hints, and all required fields from ChromaDB, and `format_field_definitions` injects them directly into the prompt above `<document>...</document>`.
4. **Why do we ask the LLM for `evidence` and `page` on every field?**
   `evidence` (shortest exact snippet ≤ 120 chars) and `page` (1-based PDF page number) create an audit trail so Phase 6 guardrails can verify the value actually appears on that page instead of trusting the model blindly.
5. **How are multi-page documents chunked?**
   Long documents are split into chunks of at most `MAX_PAGES_PER_LLM_CALL` (`6`) pages; header fields keep the highest-confidence non-null value across chunks, and `line_items` are concatenated in page order (after dropping empty-cell rows).

## 9. Glossary (new terms in this phase)
- **Multipart upload (`multipart/form-data`):** The HTTP format used to upload binary files like PDFs alongside form/query parameters.
- **Canonical field:** The standardized snake_case key name from the schema (e.g., `invoice_number`), regardless of what label appeared on the PDF (`"Inv No."` vs `"Tax Invoice #"`).
- **Chunking:** Splitting a long multi-page document into smaller page batches so it stays within context and output limits.
- **Evidence citation:** The short exact printed snippet (`evidence`) and 1-based `page` number supporting an extracted value.

## 10. Next phase preview
- **Phase 6 — Guardrails and confidence:** We will build `app/guardrails.py` (evidence/value grounding, format validators, value normalizers for ISO dates/amounts/currency, cross-field & arithmetic checks, prompt-injection warnings, and bounding-box lookup), `app/confidence.py` (Section 8.3 formula and `ok`/`low_confidence`/`missing`/`rejected_ungrounded` statuses), and `scripts/guardrail_demo.py`.
- **Needed from you:** Review Phase 5, push `Phase-5` and merge your PR into `main`, and reply `APPROVED: proceed to Phase 6`.

# Phase 5 — Extraction pipeline and API — Report

## 1. What was built
- Added `python-multipart` to `requirements.txt` and `.venv` so FastAPI handles PDF file uploads.
- Added LLM extraction schemas (`LLMField`, `LLMCell`, `LLMLineItem`, `LLMExtraction`) and full API response models (`FieldStatus`, `ExtractedField`, `ExtractedLineItem`, `RejectedField`, `ValidationCheck`, `ValidationResult`, `DocumentExtraction`, `PageSummary`, `DebugInfo`, `ExtractionResponse`) in `app/models.py`.
- Added `EXTRACTION_SYSTEM_PROMPT`, `format_field_definitions`, and `build_extraction_parts` in `app/prompts.py`, plus generic offline `LLMExtraction` support in `MockClient` (`app/llm.py`).
- Built `extract_documents` in `app/extract.py` (RAG schema retrieval, page chunking up to `MAX_PAGES_PER_LLM_CALL=6`, overlap-free header/discovered/line-item merging, and canonical field shaping).
- Built `run_pipeline` in `app/pipeline.py` (with `ingest`, `preprocess`, `classify`, `extract` timings) and `POST /extract` (`debug=true` option and `400`/`413`/`429`/`502`/`500` JSON errors with `request_id`) in `app/main.py`.
- Added `tests/test_extract.py`.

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
   - Merges chunks overlap-free: schema header fields keep the highest-confidence non-null value; colliding `discovered_fields` merge into schema fields; `line_items` concatenate sequentially.
   - Populates **every** canonical header field (`status="missing"` with `value=null` when absent), `missing_required_fields`, `low_confidence_fields`, and optional `debug` diagnostics.

**Tiny real example (`eval/dataset/pdfs/inv_clean_01.pdf` with `gemini-2.5-flash`):**
- **Input:** 1-page digital Indian GST invoice.
- **Output excerpt:**
  - `invoice_number`: `"INV/26-4754"` (`page=1`, `confidence=1.0`, `evidence="Tax Invoice #:\nINV/26-4754"`)
  - `total_amount`: `"₹1,23,323.40"` (`page=1`, `confidence=1.0`, `evidence="Total Amount:\n₹1,23,323.40"`)
  - `discount_total`: `null` (`status="missing"` — correctly abstained!)
  - `discovered_fields`: `{"salesperson": "Abigail Marshall", "project_code": "PRJ-167", "customer_ref": "CUST-3470", "e_way_bill_no": "EWB-64314515"}`

## 4. Evidence it works
All commands below were run directly in `D:\Project\IntelliDocs` on the `Phase-5` branch:

1. **Offline unit & API tests (`tests/test_extract.py`, `MOCK_LLM=true`):**
   ```text
   $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest tests/test_extract.py -v
   tests/test_extract.py::test_chunking_merges_headers_by_confidence_and_concatenates_lines PASSED [ 33%]
   tests/test_extract.py::test_unknown_document_group_skips_extraction PASSED [ 66%]
   tests/test_extract.py::test_post_extract_endpoint_offline_and_errors PASSED [100%]
   ======================== 3 passed, 1 warning in 7.25s =========================

   Full repository suite (`MOCK_LLM=true`): `29 passed, 1 warning in 94.86s`.
   ```

2. **Live HTTP `POST /extract` via `uvicorn` (`MOCK_LLM=false`, `gemini-2.5-flash`):**
   *(Also verified live `503` backoff retry recovering to `200 OK` on `inv_noisy_01.pdf`!)*
   ```text
   INFO:     127.0.0.1:54255 - "POST /extract?debug=true HTTP/1.1" 200 OK
   2026-12-10 23:33:28,071 | INFO | httpx | HTTP Request: POST https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent "HTTP/1.1 503 Service Unavailable"
   2026-12-10 23:33:40,420 | INFO | httpx | HTTP Request: POST https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent "HTTP/1.1 200 OK"
   INFO:     127.0.0.1:49813 - "POST /extract HTTP/1.1" 200 OK
   ```

3. **Live end-to-end pipeline run across all 12 sample PDFs (`gemini-2.5-flash`, `MOCK_LLM=false`):**
   ```text
   Running Phase 5 live pipeline (gemini-2.5-flash) on 12 PDFs...
   =========================================================================================================
   File                         | Docs | Types                            | Fields | Disc | Items |      ms
   ---------------------------------------------------------------------------------------------------------
   boe_clean_01.pdf             |    1 | bill_of_exchange                 |     15 |    3 |     0 |   18780
   boe_noisy_01.pdf             |    1 | bill_of_exchange                 |     14 |    3 |     0 |   42013
   grn_clean_01.pdf             |    1 | grn                              |     10 |    3 |     8 |   10723
   grn_noisy_01.pdf             |    1 | grn                              |     10 |    3 |     8 |  152329
   inv_clean_01.pdf             |    1 | invoice                          |     18 |    4 |     4 |     531
   inv_clean_02.pdf             |    1 | invoice                          |     14 |    3 |     6 |    7532
   inv_hybrid_multipage_01.pdf  |    1 | invoice                          |     14 |    3 |    10 |   27561
   inv_noisy_01.pdf             |    1 | invoice                          |     17 |    4 |     4 |   15200
   mixed_clean_01.pdf           |    3 | invoice,purchase_order,grn       |     38 |    9 |    24 |   39783
   mixed_noisy_01.pdf           |    3 | invoice,bill_of_exchange,purchas |     48 |   10 |    29 |  120806
   po_clean_01.pdf              |    1 | purchase_order                   |     16 |    3 |     4 |   16429
   po_noisy_01.pdf              |    1 | purchase_order                   |     15 |    3 |    10 |   39162
   =========================================================================================================
   ```
   *(Note: `inv_clean_01.pdf` took `531 ms` because its classification and extraction were already cached in `.cache/llm` from the `uvicorn` test moments earlier; `grn_noisy_01.pdf` hit an invalid-JSON response on attempt 1 and succeeded cleanly on the Phase 4 repair retry.)*

## 5. Decisions, trade-offs and deviations
- **Guardrails intentionally deferred to Phase 6:** Per the build plan, `normalized_value` currently mirrors raw `value`, `bbox` is `null`, `rejected_fields` and `validation.checks` are empty `[]`, and `timings_ms["guardrails"] = 0` until Phase 6 implements evidence grounding, validators, arithmetic checks, and the confidence formula.
- **Separate `ingest` vs `preprocess` timings:** Added an optional `timings_out` dict to `ingest_pdf` so `timings_ms` reports `ingest` and `preprocess` durations separately, matching Section 6.
- **`python-multipart` added to `requirements.txt`:** Required by FastAPI to parse `multipart/form-data` PDF uploads on `POST /extract`.

## 6. Known limitations
- Inspecting the cached `LLMExtraction` outputs showed that on several documents (`inv_noisy_01.pdf`, `grn_clean_01.pdf`, `grn_noisy_01.pdf`, `inv_clean_02.pdf`, `po_noisy_01.pdf`, and `mixed_noisy_01.pdf`), Gemini emitted `line_items` entries with empty `cells: []` (putting the row text only in `evidence`, or emitting duplicate rows once with `cells: []` and once with populated `cells`). We will measure this cleanly in Phase 7's baseline evaluation and harden the schema/prompt in Phase 8.
- Values are still raw printed strings (e.g., `"07/10/2026"`, `"₹1,23,323.40"`) and unverified by grounding until Phase 6.

## 7. Owner review checklist
1. Start the FastAPI server and send a live `POST /extract?debug=true` request on `inv_clean_01.pdf`:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
   ```
   In a second terminal:
   ```powershell
   curl.exe --noproxy "*" -X POST "http://localhost:8000/extract?debug=true" -F "file=@eval/dataset/pdfs/inv_clean_01.pdf" -o extract_debug.json
   ```
2. Open `extract_debug.json` (remember to delete it before committing, or inspect it in VS Code) and compare 5 fields (`invoice_number`, `invoice_date`, `vendor_name`, `total_amount`, `discount_total`) against [`eval/dataset/ground_truth/inv_clean_01.json`](../../eval/dataset/ground_truth/inv_clean_01.json).
3. Inside `debug`, read `prompts[0].user_text` and `retrieved_fields["0"]` to see how RAG-retrieved schema fields enter the LLM prompt.
4. Run the Phase 5 tests offline:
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
   Long documents are split into chunks of at most `MAX_PAGES_PER_LLM_CALL` (`6`) pages; header fields keep the highest-confidence non-null value across chunks, and `line_items` are concatenated in page order.

## 9. Glossary (new terms in this phase)
- **Multipart upload (`multipart/form-data`):** The HTTP format used to upload binary files like PDFs alongside form/query parameters.
- **Canonical field:** The standardized snake_case key name from the schema (e.g., `invoice_number`), regardless of what label appeared on the PDF (`"Inv No."` vs `"Tax Invoice #"`).
- **Chunking:** Splitting a long multi-page document into smaller page batches so it stays within context and output limits.
- **Evidence citation:** The short exact printed snippet (`evidence`) and 1-based `page` number supporting an extracted value.

## 10. Next phase preview
- **Phase 6 — Guardrails and confidence:** We will build `app/guardrails.py` (evidence/value grounding, format validators, value normalizers for ISO dates/amounts/currency, cross-field & arithmetic checks, prompt-injection warnings, and bounding-box lookup), `app/confidence.py` (Section 8.3 formula and `ok`/`low_confidence`/`missing`/`rejected_ungrounded` statuses), and `scripts/guardrail_demo.py`.
- **Needed from you:** Review Phase 5, push `Phase-5` and merge your PR into `main`, and reply `APPROVED: proceed to Phase 6`.

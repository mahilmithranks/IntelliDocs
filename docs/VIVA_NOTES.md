# IntelliDocs — Viva & Interview Preparation Notes

## (a) 60-Second Project Pitch

IntelliDocs is a production-structured PDF extraction service for business trade packets—Invoices, Purchase Orders, Goods Received Notes, and Bills of Exchange—that handles digital, scanned, and hybrid multi-document PDFs end-to-end. A multi-page PDF uploaded to `POST /extract` is validated and triaged page-by-page: native-text pages stay digital for millisecond ingest, while image-only or scanned pages undergo OpenCV orientation recovery (0/90/180/270 degrees), border cropping, deskewing, CLAHE contrast enhancement, and RapidOCR recognition. Next, a three-signal classifier (multimodal Gemini Flash, schema keywords, and ChromaDB profile embeddings) splits packets into coherent documents, retrieves per-field schema definitions via ChromaDB RAG, and extracts header fields, dynamic `discovered_fields`, and line-item tables in structured JSON with `evidence` snippets and page numbers. Every output then passes deterministic guardrails—fuzzy/digit-stream evidence grounding, label-consistency detection, date/currency/numeric normalization, cross-field arithmetic checks, and `bbox` lookup—assigning calibrated confidences and `needs_review` flags. Across synthetic dev, hold-out, and frozen unseen test suites, document classification reaches **100%** and hallucination stays at **0%**, while real-document testing surfaced table-ordering, bare currency, and review-flag calibration lessons fixed in Phase 11.

---

## (b) 5-Minute Walkthrough (Following the Pipeline Stages)

1. **API & Request Orchestration (`app/main.py`, `app/pipeline.py`):**
   - FastAPI initializes `SchemaKB` via `lifespan` and serves `/health`, `/schemas`, `/schemas/{doc_type}`, `/kb/reindex`, and `POST /extract`.
   - Each request gets a 12-char `request_id`, wall-clock `Timer` metrics (`timings_ms`: `ingest`, `preprocess`, `classify`, `extract`, `guardrails`), and enforces `REQUEST_TIMEOUT_S` (`300s` default -> HTTP `504` with `request_id`).
2. **Stage 1 — PDF Ingest & Per-Page Triage (`app/ingest.py`):**
   - Rejects non-`%PDF`, corrupt files (`400`), `> 30` pages (`400`), or `> 20 MB` (`413`).
   - Checks PyMuPDF `get_text()`: pages with `>= 50` chars and `>= 0.50` alphanumeric share enter `text` mode; others enter `image` mode.
   - On `text` pages, `COLUMN_ORDERING=true` applies vertical grouping **strictly to header/party blocks** and automatically stops before table headers (`>= 3` column-header words), multi-column horizontal baseline rows, or numeric/currency blocks so right-aligned table amounts stay attached to their rows.
3. **Stage 2 — OpenCV Preprocessing & RapidOCR (`app/preprocess.py`):**
   - Renders `image` pages at `200 DPI`, downscales for orientation voting (`RapidOCR(use_cls=False)`, horizontal boxes, with a `0°` fast-path when `>= 8` lines, `>= 80%` horizontal, `mean_conf >= 0.88`), crops dark scanner margins (`<= 25%` area), deskews within `±15°`, denoises + CLAHE, caps longest side at `2000 px`, and runs full `RapidOCR` to recover text + `[0, 1]` `WordBox` spans.
4. **Stage 3 — Three-Signal Classification & Document Splitting (`app/classify.py`):**
   - Combines multimodal Gemini Flash (`0.60`, rendered at `100 DPI` per page) + weighted `schemas/*.json` keywords (`0.25`) + Chroma `doc_type_profiles` cosine similarity (`0.15`). Scores `< 0.40` become `unknown`.
   - Consecutive pages stay grouped into one `DocumentGroup` unless `final_type` changes or Gemini marks `starts_new_document=true`.
5. **Stage 4 — ChromaDB Schema RAG & Structured Extraction (`app/kb.py`, `app/extract.py`, `app/llm.py`):**
   - `SchemaKB` stores `field_definitions` (`84` fields across `4` schemas, IDs `{doc_type}:{section}:{name}`) and `doc_type_profiles` in persistent ChromaDB using local MiniLM ONNX embeddings, with self-healing recovery on missing/corrupt HNSW segments.
   - `extract_documents` chunks long documents by `MAX_PAGES_PER_LLM_CALL=6`, retrieves top semantic + all required fields, calls `GeminiClient` (`temperature=0`, SHA-256 `diskcache`, `MAX_RETRY_BACKOFF_S=60` capped exponential backoff logged at `INFO`, 2 JSON-repair retries, 1 empty-cell line-item repair retry), and merges chunks by max confidence. Prompt inputs wrap untrusted document text cleanly after stripping injection patterns (`sanitize_untrusted_text`).
6. **Stage 5 — Deterministic Guardrails, Calibration & Review Flags (`app/guardrails.py`, `app/confidence.py`, `app/utils.py`):**
   - **Grounding:** Checks both `evidence` and `value` against cited page text using fuzzy partial matching, digit-stream matching (`1,23,323.40` == `123323.40`), and OCR look-alike tolerance (`O/0`, `I/l/1`, `S/5`, `B/8`); `value_score < 0.70` nulls the field as `rejected_ungrounded`.
   - **Label consistency:** Detects when an `evidence` label (`Supplier:`) matches a sibling header field better (`-0.30` confidence + `low_confidence`), and detects same-kind party name/address `duplicate_citation` collisions.
   - **Normalizers & Checks:** Infers `DD/MM` vs `MM/DD` from unambiguous dates/currency/GSTIN/EIN cues (leaving `<= 12` ties raw as `ambiguous_date`), leaves un-cued `$`/`kr`/`¥` raw (`ambiguous_currency_symbol`), enforces `row * qty == amount`, `sum(rows) == subtotal`, `subtotal + tax - discount + shipping == total`, `due_date >= invoice_date`, GRN `accepted + rejected == received`, line-item evidence contiguity, and vertical row-band alignment (`row_cell_misaligned`), and computes field confidence (`0.4*llm + 0.4*grounding + 0.2*validation` minus penalties) and `needs_review`.

---

## (c) Complete Glossary

- **Virtual environment (`.venv`) / Lock file (`requirements.lock.txt`):** Self-contained Python 3.10 environment and `pip freeze` snapshot (exact transitive pins) vs direct dependencies in `requirements.txt`.
- **FastAPI / Uvicorn / `lifespan` / Endpoint:** Async Python web framework (`app/main.py`) served by the Uvicorn ASGI server, initializing `SchemaKB` once on startup via `lifespan`.
- **Pydantic / `pydantic-settings` / Structured output:** Runtime type-validation library (`BaseModel`) enforcing typed `.env` config (`Settings`) and strict Gemini JSON output (`response_schema`).
- **`.env` vs `.env.example` vs `.gitignore`:** Secret API key storage (git-ignored) vs safe template committed to Git.
- **Seed / Ground truth (`GT`):** Fixed RNG seed for reproducible synthetic PDFs (`reportlab` + `faker` + seeded scan noise) and exact JSON answer keys.
- **Text layer vs Image-only PDF / Page triage / DPI:** Native selectable PyMuPDF text (`text` mode) vs pixel-only raster pages (`image` mode rendered at 200 DPI for OCR/extraction or 100 DPI for classification).
- **OpenCV preprocessing / Skew / Gaussian blur / Salt-and-pepper noise / Perspective warp:** Image deskew (`±15°` `minAreaRect`), blur/speckle/perspective simulation (`make_noisy.py`) and cleanup (Otsu border crop, median/bilateral denoise, CLAHE contrast enhancement).
- **OCR / RapidOCR / Bounding box (`bbox`):** Pip-only ONNX Runtime OCR (`rapidocr-onnxruntime`) producing text and normalized `[x0, y0, x1, y1]` (`[0, 1]`) coordinates (`WordBox`).
- **RAG (Retrieval-Augmented Generation) / Embedding / Vector DB / Cosine similarity / Upsert / Idempotent:** Fetching per-field schema definitions (`field_definitions`) from ChromaDB using MiniLM embeddings (`upsert` keyed by `{doc_type}:{section}:{name}` so reindexing never creates duplicates).
- **Temperature / Disk cache / Exponential backoff:** `temperature=0` greedy decoding, SHA-256 `diskcache` (`.cache/llm`, bypassed by `MockClient`), and bounded retry sleeps (`MAX_RETRY_BACKOFF_S=60`) logged at `INFO`.
- **Ensemble / Multi-doc splitting / Chunking:** Combining LLM + keyword + embedding scores for page types, splitting whenever type changes or `starts_new_document=true`, and batching long documents (`<= 6` pages/call).
- **Prompt injection:** Untrusted text inside a PDF trying to override system instructions (stripped by `sanitize_untrusted_text`).
- **Canonical field / Evidence citation / Discovered fields:** Standardized snake_case schema keys vs verbatim supporting snippets (`<= 120` chars) and non-schema key-value pairs in `discovered_fields`.
- **Grounding / Digit stream / OCR look-alike mapping:** Proving LLM outputs exist in the source page via fuzzy match, stripped digit sequences, and `O/0`, `I/l/1`, `S/5`, `B/8` equivalence.
- **Cross-field / Arithmetic checks / `ambiguous_date` / `ambiguous_currency_symbol`:** Deterministic checks (`subtotal + tax == total`, `row_cell_misaligned`, etc.) plus refusing to guess ambiguous `DD/MM` dates or bare `$`/`kr` symbols without context cues.
- **Baseline / Hold-out set / Final unseen set / Overfitting / Doc-sync test:** Untouched historical snapshots (`baseline_results.json`, `holdout_baseline.json`), development generalization set (`eval/holdout/`), single-shot frozen test set (`eval/test_final/`), and `pytest` check verifying markdown docs match JSON metrics.
- **Session-scoped fixture / Pytest marker (`@pytest.mark.slow`):** Shared test Chroma fixture (`tests/conftest.py`) and fast subset filter (`pytest -m "not slow"`).

---

## (d) Questions by Phase (`Phase 0` – `Phase 11`)

### Phase 0 — Scaffold
1. **What is FastAPI?** Modern Python web framework for HTTP APIs with automatic Pydantic request/response validation and OpenAPI UI at `/docs`.
2. **What is a virtual environment (`.venv`)?** Isolated Python folder preventing dependency conflicts across projects.
3. **Why do secrets go in `.env` instead of Python code?** Code enters Git history; keeping keys in git-ignored `.env` prevents leaks while `.env.example` documents required variables.
4. **What does Pydantic do?** Validates schemas and types at runtime (both config loading and API/LLM JSON payloads).

### Phase 1 — Sample Data & Ground Truth
1. **What is ground truth?** Verified answer-key JSON per document (`document_type`, `pages`, normalized `fields`, `null`s, `line_items`, `discovered_fields`).
2. **Why is synthetic data acceptable here, and what are its limits?** Enables exact, typo-free GT across layouts/noise in seconds, but cannot reproduce messy real-world handwriting, overlapping rubber stamps, or arbitrary real-world tables.
3. **What is the difference between a text-layer PDF and an image-only PDF?** Digital PDFs store character strings readable via `get_text()`, while scanned PDFs hold raster pixels requiring OCR and vision.
4. **Which noise types were simulated in `make_noisy.py`?** 90/180/270 rotation, ±3.5–7° skew, perspective warp, dark scanner borders, Gaussian blur, salt-and-pepper + Gaussian noise, contrast drop, and JPEG artifacts.

### Phase 2 — PDF Ingest & Preprocessing
1. **What is OCR?** Converting pixel images of text into machine-readable strings and word bounding boxes.
2. **How do you decide whether a page is scanned vs digital?** `is_text_page`: `>= 50` chars and `>= 50%` alphanumeric non-space share -> `text` mode; otherwise `image` mode.
3. **How do orientation detection and deskew work?** Downscaled 0/90/180/270 `RapidOCR(use_cls=False)` sums horizontal-box confidence (with a `0°` fast-path); `deskew_image` dilates letters into lines and fits `cv2.minAreaRect` within `±15°`.
4. **Why run OCR even though Gemini Vision sees the image?** Enables local keyword/embedding classification without extra API calls, `[0, 1]` `bbox` lookup, and independent guardrail grounding verification.

### Phase 3 — Schema KB (RAG)
1. **What is RAG, and how is it used here?** Fetching relevant `schemas/*.json` field definitions/synonyms from ChromaDB at runtime before prompting Gemini.
2. **What are an embedding and a vector database?** Numeric semantic vectors stored in ChromaDB (`field_definitions`, `doc_type_profiles`) for cosine-similarity lookup.
3. **Why retrieve definitions instead of pasting all 84 fields into every prompt?** Saves tokens, prevents cross-type field confusion (e.g. GRN fields on an Invoice), and scales cleanly to more document types.
4. **How do you add a new document type (e.g. Packing List)?** Drop `schemas/packing_list.json` and call `POST /kb/reindex`—no `app/kb.py` code edits required.

### Phase 4 — LLM Client & Classification
1. **What are an LLM API call and structured output?** HTTPS model call constrained via `response_schema` + `response_mime_type="application/json"` to emit schema-valid JSON.
2. **Why set `temperature=0`?** Picks highest-probability tokens for repeatable factual extraction.
3. **Why combine three signals (LLM + keywords + embeddings)?** Prevents single-signal failures (e.g. continuation pages lacking headers or sharing generic vocabulary) from misclassifying/mis-splitting.
4. **What do disk caching and retry-with-backoff solve?** SHA-256 `diskcache` makes repeated runs instant and quota-free; bounded exponential backoff handles transient `429`/`503` spikes without hanging.
5. **How are documents split inside a mixed PDF?** Consecutive pages stay grouped only while `final_type` is unchanged and `starts_new_document` is `False`.

### Phase 5 — Extraction Pipeline & API
1. **What is the full request flow from upload to JSON?** `POST /extract` -> `ingest_pdf` -> `classify_pages` -> `extract_documents` (RAG + chunked Gemini) -> `apply_guardrails` -> `ExtractionResponse` with `request_id` & `timings_ms`.
2. **Why is `LLMExtraction` list-based instead of a dict?** Gemini `response_schema` handles `List[LLMField]` reliably whereas dynamic dictionary keys drop fields or fail schema validation.
3. **How does RAG enter the prompt?** `kb.retrieve_fields(doc_type, query_texts)` formats descriptions, synonyms, format hints, and all required fields above `<document>...</document>`.
4. **Why request `evidence` and `page` per field?** Provides a verifiable audit trail for Phase 6 grounding and multi-page citations.
5. **How are multi-page documents chunked?** Split into `<= 6`-page batches; header fields keep highest-confidence non-null values and `line_items` concatenate cleanly.

### Phase 6 — Guardrails & Confidence
1. **Why preserve `value` verbatim while normalizing `normalized_value`?** Human reviewers check exact printed text (`₹1,23,323.40`, `07/10/2026`), while downstream systems consume `123323.40`, `2026-10-07`, `INR`.
2. **What is the difference between `missing`, `low_confidence`, and `rejected_ungrounded`?** `missing` = blank (`value=None`); `low_confidence` = uncertain or label-mismatched value kept for review; `rejected_ungrounded` = failed grounding check (`value_score < 0.70`), nulled and logged in `rejected_fields`.
3. **Why do missing-line-item arithmetic checks return `passed=null` instead of `passed=false`?** `null` means skipped due to absent inputs (triggers `needs_review`), whereas `false` signals a genuine math contradiction.
4. **How does `guardrails.py` catch buyer/supplier swaps without hardcoding names?** Matches the label prefix before `:` in `evidence` against all header KB synonyms; a better sibling match sets `label_consistent=false` (`-0.30` confidence + `low_confidence`).

### Phase 7 — Evaluation Harness & Baseline
1. **Why can a wrong non-null prediction lower BOTH Precision and Recall?** Predicting `"Wrong Co"` instead of `"Right Co"` incurs both `FP` (wrong emission) and `FN` (missed GT value).
2. **What is the difference between Abstention Accuracy and F1?** `F1` scores extractable non-null GT fields; Abstention Accuracy scores how often `GT == null` fields remain `null` (`100%` -> `0%` hallucination).
3. **Why did Phase 7 baseline have `100%` `needs_review` precision but `14.29%` recall?** Only `1/7` error documents fired a trigger (`label_consistent=false`), while 6 others (ambiguous dates, swapped columns without label in snippet, missing table rows) stayed `status=ok`.

### Phase 8 — Error Analysis & Generalization
1. **Why build `eval/holdout/` BEFORE Phase 8 fixes?** Measures whether dev fixes generalize to unseen layouts and seeds without overfitting.
2. **Why choose column-aware PyMuPDF ordering over `USE_VISION_FOR_TEXT_PAGES=true`?** Eliminated `100%` of 2-column buyer/supplier swaps (`4/4` dev, `14/14` holdout) at `~1 ms` CPU cost and `$0` vision tokens (later refined in Phase 11 so tables aren't split).
3. **Why wasn't `tax_rate` forced to `10%` on Layout B dev invoices?** Unprinted values violate non-hallucination and grounding guarantees (`null` was right; GT generator had the bug).
4. **How did `0°` fast-path speed up OCR safely?** Requires `>= 8` lines, `>= 80%` horizontal boxes, and `mean_conf >= 0.88`, which `90°`/`180°`/`270°` scans never hit simultaneously.

### Phase 9 — Final Test, Docs & Ground-Truth Corrections
1. **Why evaluate `eval/test_final/` (`--seed 9000`) once after Phase 8?** Gives an unbiased measurement without selection bias from dev/hold-out tuning.
2. **Why leave `baseline_results.json` and `holdout_baseline.json` untouched?** Preserves the exact historical pre-Phase-8 record when documenting ground-truth corrections separately.
3. **Why use `google-genai` and `chromadb` directly instead of LangChain?** Direct SDK calls preserve Gemini `response_schema`, exact image-byte SHA-256 disk caching, repair retries, and full `debug=true` visibility.
4. **Why `curl.exe --noproxy "*"` in PowerShell?** `curl` aliases `Invoke-WebRequest` in PowerShell, and `--noproxy "*"` bypasses local proxy interception on `localhost`.

### Phase 10 — Reliability & Clean-Clone Verification
1. **Why did Chroma intermittently fail with HNSW `InternalError` and how was it fixed?** Per-test temp Chroma creation + cache clearing left stale segment state; `SchemaKB` now validates non-empty collections and rebuilds once from `schemas/*.json` on HNSW `InternalError`, while tests share one session-scoped temp KB (`tests/conftest.py`).
2. **Why separate `pytest -m "not slow"` from full `pytest`?** Marks heavy OCR/real-PDF tests `slow` so developers get a fast unit/API loop while CI runs full coverage.
3. **Difference between `requirements.txt` and `requirements.lock.txt`?** Top-level human-maintained dependencies vs exact `pip freeze` pinned transitive closure.
4. **Why is `eval/real/` in `.gitignore`?** Real external PDFs used for `smoke_real.py` must never leak into a public repository.

### Phase 11 — Real-Doc Fixes, Latency Guards & Final Audit
1. **Why did column-aware ordering break a real invoice table and how was it fixed?** Header columns and right-aligned table amount columns look horizontally separated; restricting `COLUMN_ORDERING` strictly to header/party blocks (stopping at table headers/multi-column baselines/numeric columns) + adding `evidence_contiguous` and vertical row-band checks stopped row shifting.
2. **Why wasn't bare `"$"` safe to normalize to `"USD"`?** Bare `"$"` also means `CAD`, `AUD`, `SGD`, `NZD`, etc.—e.g., a public sample invoice with a watermark and non-US location cues would be mislabeled as `"USD"` without ISO/country/tax context cues, so Phase 11.3 defers bare `$`/`kr`/`¥` symbols cleanly.

---

## (e) Cheat Sheet of Headline Numbers & Honest Weaknesses

| Dataset | Role & Timing | Doc Type Acc | Field Acc / F1 | Abstain / Halluc | Line-Item Row F1 | Cell Acc | `needs_review` P / R | Mean s/doc |
|---|---|---|---|---|---|---|---|---|
| **Dev** (`eval/dataset/`, 12 PDFs, 16 docs) | Dev set (Layouts A/B, Phase 11 final, warm cache) | **100.00%** (16/16) | **99.24% / 99.13%** | **100.00% / 0.00%** | **100.00%** (76/76) | **100.00%** (477/477) | **100.00% / 100.00%** (2/2) | **7.278s** |
| **Hold-out** (`eval/holdout/`, 12 PDFs, 16 docs) | Phase 8 dev set (`holdout_phase11.json`, warm cache) | **100.00%** (16/16) | **98.10% / 97.87%** | **100.00% / 0.00%** | **97.99%** (73/76) | **100.00%** (470/470) | **100.00% / 100.00%** (5/5) | **8.429s** |
| **Final Unseen** (`eval/test_final/`, seed 9000) | Frozen Phase 9 **measured before Phase 11 fixes** (cold) | **100.00%** (16/16) | **99.62% / 99.57%** | **100.00% / 0.00%** | **100.00%** (72/72) | **99.16%** (472/476) | **50.00% / 40.00%** (flagged=4, err=5) | **55.854s** |
| **Final unseen set after Phase 11** (`eval/test_final2/`, seed 11000) | Post-fix **unseen** (Layout C + 2-line EUR + splits, cold) | **100.00%** (16/16) | **97.72% / 97.42%** | **100.00% / 0.00%** | **100.00%** (85/85) | **100.00%** (537/537) | **75.00% / 75.00%** (`6/233` wrong `ok`) | **30.876s** |
| **Multiline2 Before** (`eval/multiline2/`, seed 8000) | Faithful 2-line + right-aligned EUR + page break (`d81c3c3`) | **100.00%** (6/6) | **95.61% / 96.73%** | **97.22% / 2.78%** | **70.77%** (46/56, fp=28) | **73.48%** (169/230) | **100.00% / 66.67%** (`rejected=3`, `dup=3`) | 20.882s |
| **Multiline2 After** (`eval/multiline2/`, seed 8000) | After Phase 11 A–D fixes (`87999d4`, `0` swaps, `0` rejected) | **100.00%** (6/6) | **98.25% / 97.44%** | **100.00% / 0.00%** | **100.00%** (56/56) | **100.00%** (280/280) | **0.00% / 0.00%** (`flagged=2`, `err=1`) | 20.132s |
| **Multiline After** (`eval/multiline/`, seed 7000) | Earlier 2-line suite after Phase 11 fixes (`0` swaps) | **100.00%** (6/6) | **99.09% / 98.72%** | **100.00% / 0.00%** | **100.00%** (29/29) | **100.00%** (174/174) | **N/A / 0.00%** (`flagged=0`, `dup=0`) | **8.566s** |

**Honest Weaknesses & Causes:**
- **Confidence scores vs protection & silent wrapped-address errors (`test_final2`):** Confidence scores are model-reported and mostly high (`>= 0.80` on `100%` of non-null synthetic predictions across dev, hold-out, `test_final`, and `test_final2`), so they are weak evidence of correctness; what protects the user is grounding, validation checks, and the `needs_review` flag, which still misses silent value errors. On unseen `eval/test_final2/`, two wrapped two-column addresses on `inv_clean_02.pdf` interleaved and were not flagged—the same failure class as the earlier buyer/supplier swap, where every fragment exists on the page so grounding cannot catch it (`vendor_address` assembled from adjacent-line fragments at `confidence=0.96`, `status=ok`; `buyer_address` truncated after `"Apt. 424,"` at `confidence=1.0`, `status=ok`, leaving wrapped addresses a weak spot).
- **Small-sample `needs_review`, false alarms, & unguessed dates:** On `eval/test_final2/`, `needs_review` precision and recall were **75.00% and 75.00%** over only **4 documents** (`flagged=4`, `with_error=4`), with `1` false `line_item_row_inconsistent` warning on scanned `inv_noisy_01.pdf` and `4` ambiguous numeric dates kept as printed and flagged (`ambiguous_date`), not guessed. (Pre-Phase-11 `eval/test_final/` scored `50.00%` P / `40.00%` R; `eval/multiline2/` scored `0.00%` / `0.00%`.)
- **Real-world sample test findings (3 public digital sample invoices checked by eye, NO real scanned PDF tested yet):**
  1. **A public sample invoice with a 28-line table spanning two pages:** Extracted `12/19` schema fields + `1` discovered field + `28` rows passing all 3 arithmetic checks (`needs_review=False`), except `amount_due` was left empty on one real invoice even though a `'TOTAL DUE'` line was printed: a missed field, not a wrong value.
  2. **A public sample invoice with two-line item rows:** Before Phase 11, column ordering split the right-aligned amount column away from the rows, shifting rows `2–4`, blanking `unit_price`, and producing `42` alternating half-empty rows for `21` items once column ordering was fixed. After Phase 11 Changes B–D, extraction returned the exact **`21` consolidated rows** (`type=invoice` `0.65`, all rows contiguous & vertically aligned, `row_qty_times_unit_price=False` catching row 2's arithmetic discrepancy, `needs_review=True` due to `missing_required=['total_amount']`).
  3. **A public sample invoice with a watermark:** `duplicate_citation` falsely flagged `amount_due` + `currency` sharing one total-due span, bare `"$"` was silently normalized to `'USD'` despite non-US cues, and `vendor_address` dropped to `rejected_ungrounded` (`value_score=0.58`) when strict contiguous ordering checked non-contiguous multi-line addresses. After Changes B–D, **`vendor_address` grounded at `conf=0.88` (`ok`)**, `currency` kept its printed symbol with `normalized_value=None` (`ambiguous_currency_symbol`), `1` row passed all `4` checks, and `needs_review=False`.
  4. **Low classification confidence (`0.64–0.65`) on obvious digital invoices:** The two-line invoice (`0.65`) and 28-line two-page invoice (`0.64`) lack exact synthetic `classification_keywords` or `doc_type_profiles` wording, pulling `0.60*llm + 0.25*kw + 0.15*emb` down (the watermarked invoice scored `0.89`).
  5. **Uncached CPU latency & clean-clone hypothesis:** Digital pages take only **seconds**, whereas scanned pages take roughly **10 to 25 seconds per scanned page** on CPU (`test_final2` averaged `22.5 s/page`, median `16 s/doc`). With the default `REQUEST_TIMEOUT_S=300` s timeout, **scans longer than about 12 pages may return HTTP `504`; raise `REQUEST_TIMEOUT_S` for long scans**. Both measured uncached main-project runs (`97.8 s` and `86.4 s`) had **`0` retries** (`0.0 s` backoff), and adding `WARMUP_ON_STARTUP=true` (`3,477 ms` lifespan preload) brought a fresh-process cold first request on 5-page `mixed_noisy_01.pdf` to **`84.57 s`** (`0` retries). For the Phase 10 `546.9 s` clean-clone run, the clean-clone log attributed about `467 s` to RapidOCR preprocessing; the retry-backoff explanation was not confirmed. Note also `eval/test_final/` numbers predate Phase 11 fixes, while `eval/test_final2/` (`seed 11000`) is the post-fix unseen evaluation.

---

## (f) Main Design Decisions & Trade-offs

1. **Why not LangChain?** Direct `google-genai` SDK + `chromadb` calls keep structured output (`response_schema`), SHA-256 disk caching over exact image + prompt bytes, multi-stage `Timer` logs, repair retries, and `debug=true` inspection transparent without framework abstraction bugs. Trade-off: supporting a new LLM provider requires implementing `LLMClient._call_uncached`.
2. **Why is evidence grounding the main hallucination defense?** Requiring an exact `<= 120`-char `evidence` quote per field and verifying `value_score >= 0.70` (with Phase 11 Change D's line-by-line + token-share multi-line scoring) catches fabricated values deterministically (`0.00%` hallucination across dev, hold-out, `test_final`, `multiline`, and `multiline2`) without paying a second LLM-as-judge call, while preventing false rejections on wrapped column addresses (`vendor_address` `0.58 -> 0.88 ok` on a public sample invoice with a watermark).
3. **Why was column-aware text ordering chosen over sending page images on digital PDFs—and how did it break a real table?** Sending `USE_VISION_FOR_TEXT_PAGES=false` digital text saved image tokens, Gemini latency, and `503` spikes, and `_extract_column_ordered_text` fixed 100% of side-by-side buyer/supplier swaps (`4/4` dev, `14/14` hold-out). However, treating **any** horizontally separated x-gap on a page as a vertical column split a right-aligned amount column from two-line item rows on a real invoice! Restricting `COLUMN_ORDERING` strictly to header/party regions, adding a worked two-line prompt example + complementary-row consolidation (`_consolidate_fragmented_rows`), and adding vertical row-band + fragmentation guardrails pushed faithful `eval/multiline2/` from `70.77% -> 100.00%` row F1 (`73.48% -> 100.00%` cell acc) and consolidated the public sample invoice with two-line item rows from `42` split rows to `21` exact items.
4. **What the Phase 9 ground-truth correction was and why it was legitimate:** Phase 8 uncovered two generator bugs where GT expected unprinted strings: (a) Layout B invoices did not render a `Tax` column, yet GT recorded `"tax_rate": "10%"` on 23 rows (`dev`), and (b) ReportLab's `_draw_table` clipped `"1 damaged seal"` to `"1 damaged..."` on 3 Layout C GRN cells (`hold-out`). We fixed `scripts/generate_samples.py` and regenerated **only** GT JSONs (`--gt-only`), proving all 24 PDFs remained SHA-256 byte-identical and preserving untouched `baseline_results.json` and `holdout_baseline.json`—ensuring metrics didn't reward guessing unprinted text.

---

## (g) What I Would Do Next

1. **Real scanned benchmark:** Collect 20–50 anonymized real scanned invoices/POs/GRNs/BoEs with human ground truth to test real-world handwriting, stamps, creases, and OCR errors.
2. **Human-in-the-loop review UI:** Build the Phase 12 Vite+React workspace rendering page PNGs with clickable `bbox` highlights prioritizing `needs_review=true` documents and fields.
3. **Async job queue & Batch API:** Move `run_pipeline` off blocking HTTP workers onto Celery/ARQ with Redis caching and signed object-store URLs so multi-page scans never block Uvicorn or time out browsers.
4. **Active learning from corrected fields:** Log reviewer corrections on `low_confidence` / `needs_review` fields to enrich `schemas/*.json` synonyms, keyword weights, and few-shot/Chroma retrieval examples.
5. **Expand schemas & recalibrate classifier:** Add Packing Lists, Bills of Lading, and Credit Notes (`schemas/*.json`), and recalibrate classification keyword/embedding normalization so real digital invoices score `>= 0.85` instead of `0.62–0.65`.

---

## (h) Tricky Follow-Up Questions an Interviewer Might Ask

1. **Why not just send page images on every PDF so column-aware ordering isn't needed?**
   Sending 200 DPI PNGs on every digital page adds substantial image-token cost, increases Gemini latency (e.g. from `0.5s` cached / `~2s` digital to multi-second vision calls), increases exposure to rate limits/503s, and loses exact native PyMuPDF character precision (`WordBox` coordinates). Restricting `COLUMN_ORDERING` strictly to header/party regions gives the best of both worlds, with `USE_VISION_FOR_TEXT_PAGES=true` as an explicit fallback toggle.
2. **How did you fix two-line invoice tables being split into 42 half-empty rows without over-merging distinct single-line items?**
   Rule 8 now teaches a generic two-line worked example plus image fallback for noisy OCR, `_consolidate_fragmented_rows` only merges adjacent rows when one misses description/amount and the next misses the complementary cells on consecutive evidence lines (never merging two rows that both carry a `description`), and `_check_line_items_fragmented` flags `line_items_fragmented: N rows` if `> 30%` of rows hold fewer than half of populated table columns. That restored `eval/multiline2/` to `100.00%` (`56/56` rows, `280/280` cells) and consolidated the public sample invoice with two-line item rows to `21` exact rows (`row_qty_times_unit_price` then cleanly flagged row 2's arithmetic discrepancy).
3. **Your `[0, 0.5)` and `[0.5, 0.8)` confidence buckets have 0 samples in dev/holdout/test_final—how do you know confidence calibration actually works?**
   Empirical buckets above `0.80` match actual accuracy (`97.45%–99.57%`), and unit tests (`tests/test_confidence.py`, `tests/test_eval.py`) verify the exact `-0.15` arithmetic, `-0.30` label-mismatch, `-0.08` ambiguous-date penalties, and `< 0.70` rejection threshold. On real-world noisy PDFs with label swaps or OCR noise, those lower buckets would populate naturally.
4. **Why is `pytest` offline mode trustworthy when `MockClient` doesn't call Gemini?**
   `MockClient` specifically avoids testing LLM accuracy (that's what `eval/run_eval.py` with `MOCK_LLM=false` measures!); instead, offline `pytest` thoroughly tests FastAPI routing, error handling (`400/413/504`), OpenCV/RapidOCR geometry, ChromaDB RAG recovery, chunk merging, repair retries, disk-cache isolation, every guardrail check, metric math, and doc-sync integrity deterministically.
5. **How did you guarantee you didn't leak `GEMINI_API_KEY` or tune specifically on `eval/real/`?**
   `.env` and `eval/real/` are git-ignored and verified absent from `git ls-files`; `test_debug_output_never_contains_api_key` asserts keys never appear even in `debug=true` output; and every Phase 11 fix (header-only column cutoff, same-kind `duplicate_citation`, bare-symbol currency context rules) uses domain-general rules verified by synthetic regression suites (`eval/multiline/`, `tests/`).


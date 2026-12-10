# Phase 4 — LLM client and document classification — Report

> **Revision:** Valid Google AI Studio `GEMINI_API_KEY` verified live (`gemini-2.5-flash` available), `MockClient` simplified to generic offline plumbing (bypassing the disk cache so mock responses can never leak to `GeminiClient`), cache isolation test added (`6 passed`), `.cache/llm` cleared, and `scripts.classify_demo` run end-to-end against live `gemini-2.5-flash` (`MOCK_LLM=false`).

## 1. What was built
- Added `google-genai`, `tenacity`, and `diskcache` to `requirements.txt` and installed them into `.venv`.
- Added classification and grouping **Pydantic** models (`ClassificationLabel`, `PageClassification`, `ClassificationResult`, `PageClassificationVotes`, `DocumentGroup`) in `app/models.py`.
- Implemented `LLMClient`, `GeminiClient`, generic `MockClient` (for offline plumbing tests only, bypassing the disk cache), SHA-256 disk caching (keyed by `provider`, `model_name`, `schema` name, `system`, and prompt/image hashes), **retry-with-backoff**, and JSON repair prompts in `app/llm.py`.
- Implemented classification prompts (`CLASSIFICATION_SYSTEM_PROMPT`, `build_classification_parts`) and **prompt-injection** sanitization (`sanitize_untrusted_text`) in `app/prompts.py`.
- Implemented the 3-signal page classifier and document splitter (`compute_keyword_scores`, `classify_pages`, `group_classified_pages`) in `app/classify.py`.
- Created `scripts/classify_demo.py` and `tests/test_classify.py`.

## 2. Why it exists
Before extracting fields, the system must identify *what document type* each page belongs to (Invoice, Purchase Order, GRN, or Bill of Exchange) and *where one document ends and the next begins* inside a mixed PDF. Combining three independent signals—a multimodal LLM, weighted schema keywords, and ChromaDB profile embeddings—makes classification reliable. Disk caching keyed by `(provider, model, schema, system, parts)` prevents re-burning API quota on re-runs and keeps mock and real runs strictly isolated, while `MockClient` supports offline plumbing tests.

*(Satisfies Requirements **1a** and **1b**.)*

## 3. How it works
1. **LLM Client (`app/llm.py`):**
   - `LLMClient.generate_structured()` builds a SHA-256 cache key over `(provider, model, response_model.__name__, system, parts)` (including SHA-256 digests of image bytes) and reads/writes `.cache/llm` (`diskcache`) when `cache_enabled=True`.
   - `GeminiClient` calls Google's `google-genai` SDK with `temperature=0`, `response_mime_type="application/json"`, and `response_schema=response_model`. Transient HTTP `429`/`5xx` errors retry automatically with exponential backoff (`tenacity`, up to 5 attempts), and invalid JSON triggers up to 2 repair prompts.
   - `MockClient` is a minimal, generic offline stub (`cache_enabled=False` so it never shares cache entries with `GeminiClient`).
2. **Classification Prompt (`app/prompts.py`):**
   - Wraps the first 1,500 chars of each page inside `<document>...</document>` delimiters (`=== PAGE n ===`), neutralizes instruction-override lines (`sanitize_untrusted_text`), and attaches `CLASSIFY_DPI=100` downscaled PNGs for `image`-mode pages.
3. **3-Signal Ensemble & Splitting (`app/classify.py`):**
   - **LLM vote (`0.60`):** One call per PDF predicts `doc_type`, `confidence`, `starts_new_document`, and `reason` per page.
   - **Keyword vote (`0.25`):** Matches `classification_keywords` from `schemas/*.json`.
   - **Embedding vote (`0.15`):** Queries Chroma's `doc_type_profiles` collection.
   - Combines `0.60*llm + 0.25*keyword + 0.15*embedding`. Scores `< 0.40` become `"unknown"`.
   - `group_classified_pages()` starts a new `DocumentGroup` whenever `final_type` changes or `starts_new_document=True` (for non-unknown pages).

**Tiny real example (`mixed_noisy_01.pdf`):**
- **Input:** 5-page scanned PDF containing a 2-page Invoice, 1-page Bill of Exchange, and 2-page Purchase Order.
- **Output groups (live `gemini-2.5-flash`):** `[(invoice, [1, 2]), (bill_of_exchange, [3]), (purchase_order, [4, 5])]`.

## 4. Evidence it works

### Available Flash models and key verification
Verified the `.env` `GEMINI_API_KEY` (never printed or logged) via `google-genai`:
```text
Available Flash models:
  models/gemini-2.5-flash
  models/gemini-2.5-flash-image
  models/gemini-2.5-flash-lite
  models/gemini-2.5-flash-native-audio-latest
  models/gemini-2.5-flash-native-audio-preview-09-2025
  models/gemini-2.5-flash-native-audio-preview-12-2025
  models/gemini-2.5-flash-preview-tts
  models/gemini-3-flash-preview
  models/gemini-3.1-flash-image
  models/gemini-3.1-flash-image-preview
  models/gemini-3.1-flash-lite
  models/gemini-3.1-flash-lite-image
  models/gemini-3.1-flash-lite-preview
  models/gemini-3.1-flash-live-preview
  models/gemini-3.1-flash-tts-preview
  models/gemini-3.5-flash
  models/gemini-3.5-flash-lite
  models/gemini-3.6-flash
  models/gemini-3.7-flash
  models/gemini-3.8-flash
  models/gemini-3.8-flash-lite-tts
  models/gemini-3.8-flash-tts
  models/gemini-flash-latest
  models/gemini-flash-lite-latest
  models/gemini-omni-1.1-flash
  models/gemini-omni-1.2-flash
  models/gemini-omni-flash-preview
Configured GEMINI_MODEL: gemini-2.5-flash
Tiny test call: KEY OK
```
`gemini-2.5-flash` is active and available, so no model-name change was needed.

### Offline unit tests (`tests/test_classify.py`, `MOCK_LLM=true`)
```text
$env:MOCK_LLM="true"
.\.venv\Scripts\python.exe -m pytest tests/test_classify.py -v
tests/test_classify.py::test_keyword_scoring_picks_right_type_for_four_fixtures PASSED [ 16%]
tests/test_classify.py::test_grouping_splits_mixed_and_back_to_back_documents PASSED [ 33%]
tests/test_classify.py::test_classify_pages_offline_mock_mixed_and_unknown PASSED [ 50%]
tests/test_classify.py::test_llm_disk_cache_hits_on_repeat_call PASSED   [ 66%]
tests/test_classify.py::test_gemini_client_repair_and_retry_logic PASSED [ 83%]
tests/test_classify.py::test_mock_never_shares_cache_with_gemini PASSED  [100%]
============================= 6 passed in 24.71s ==============================
```

### Real LLM results (`scripts.classify_demo`, `MOCK_LLM=false`, `gemini-2.5-flash`)
Cleared `.cache/llm` and ran `python -m scripts.classify_demo` against the live Gemini model across all 12 sample PDFs (20 pages total):

```text
Classification Demo (provider=gemini, model=gemini-2.5-flash, mock_llm=False, cache_enabled=True)
====================================================================================================================
File                         | Pg | LLM Vote              | Keyword Vote          | Embed Vote            | Final (Conf)        | Grp
--------------------------------------------------------------------------------------------------------------------
boe_clean_01.pdf             |  1 | bill_of_excha(1.00)   | bill_of_excha(1.00)   | bill_of_excha(0.51)   | bill_of_excha(0.93) | 0*
boe_noisy_01.pdf             |  1 | bill_of_excha(1.00)   | bill_of_excha(1.00)   | bill_of_excha(0.52)   | bill_of_excha(0.93) | 0*
grn_clean_01.pdf             |  1 | grn(1.00)             | grn(1.00)             | grn(0.52)             | grn(0.93)           | 0*
grn_noisy_01.pdf             |  1 | grn(1.00)             | grn(1.00)             | grn(0.51)             | grn(0.93)           | 0*
inv_clean_01.pdf             |  1 | invoice(1.00)         | invoice(1.00)         | invoice(0.51)         | invoice(0.93)       | 0*
inv_clean_02.pdf             |  1 | invoice(1.00)         | invoice(1.00)         | invoice(0.45)         | invoice(0.92)       | 0*
inv_hybrid_multipage_01.pdf  |  1 | invoice(1.00)         | invoice(0.57)         | invoice(0.42)         | invoice(0.81)       | 0*
inv_hybrid_multipage_01.pdf  |  2 | invoice(1.00)         | invoice(0.43)         | invoice(0.45)         | invoice(0.78)       | 0 
inv_noisy_01.pdf             |  1 | invoice(1.00)         | invoice(1.00)         | invoice(0.47)         | invoice(0.92)       | 0*
mixed_clean_01.pdf           |  1 | invoice(1.00)         | invoice(0.57)         | invoice(0.38)         | invoice(0.80)       | 0*
mixed_clean_01.pdf           |  2 | invoice(1.00)         | invoice(0.43)         | invoice(0.48)         | invoice(0.78)       | 0 
mixed_clean_01.pdf           |  3 | purchase_orde(1.00)   | purchase_orde(1.00)   | bill_of_excha(0.12)   | purchase_orde(0.86) | 1*
mixed_clean_01.pdf           |  4 | grn(1.00)             | grn(1.00)             | grn(0.37)             | grn(0.91)           | 2*
mixed_noisy_01.pdf           |  1 | invoice(1.00)         | invoice(1.00)         | invoice(0.54)         | invoice(0.93)       | 0*
mixed_noisy_01.pdf           |  2 | invoice(1.00)         | invoice(0.71)         | invoice(0.42)         | invoice(0.84)       | 0 
mixed_noisy_01.pdf           |  3 | bill_of_excha(1.00)   | bill_of_excha(1.00)   | bill_of_excha(0.52)   | bill_of_excha(0.93) | 1*
mixed_noisy_01.pdf           |  4 | purchase_orde(1.00)   | purchase_orde(1.00)   | purchase_orde(0.38)   | purchase_orde(0.91) | 2*
mixed_noisy_01.pdf           |  5 | purchase_orde(1.00)   | invoice(0.14)         | invoice(0.27)         | purchase_orde(0.67) | 2 
po_clean_01.pdf              |  1 | purchase_orde(1.00)   | purchase_orde(1.00)   | purchase_orde(0.27)   | purchase_orde(0.89) | 0*
po_noisy_01.pdf              |  1 | purchase_orde(1.00)   | purchase_orde(1.00)   | bill_of_excha(0.23)   | purchase_orde(0.88) | 0*
====================================================================================================================
Page-level accuracy : 20/20 (100.0%)
Document split exact: 12/12 PDFs
Pass 1 time: 81370 ms | Pass 2 (cached) time: 12995 ms (cache_hits=12/12)
```

- **Accuracy:** `20/20` (`100.0%`) page classification accuracy and `12/12` exact multi-document boundary splits, with zero prompt or weight tweaks.
- **Cache speedup:** Pass 1 (12 live Gemini API calls) took `81,370 ms` (`81.4s`); Pass 2 hit `.cache/llm` (`cache_hits=12/12`) and finished in `12,995 ms` (`13.0s`, **6.3× faster** with zero API calls).
- **Vote disagreements (why the ensemble worked):**
  - `mixed_clean_01.pdf` p3 & `po_noisy_01.pdf` p1: Embedding vote leaned weakly toward `bill_of_exchange` (`0.12` / `0.23`) due to shared payment/currency vocabulary, while `gemini-2.5-flash` (`1.00`) + keywords (`1.00`) won decisively (`0.86` / `0.88`).
  - `mixed_noisy_01.pdf` p5 (`Order Line Items (Continued)`): Because no `"Purchase Order"` title repeats on Page 2, local keyword (`0.14`) and embedding (`0.27`) votes leaned weakly toward `invoice`, while `gemini-2.5-flash` saw the multi-page context from Page 4 (`purchase_order`, `starts_new_document=False`, `1.00`), yielding final `purchase_order (0.67)` and keeping Pages 4–5 in Group `2`.

## 5. Decisions, trade-offs and deviations
- **`MockClient` bypasses disk cache (`cache_enabled=False`):** Guarantees mock outputs can never be written to `.cache/llm` or accidentally returned to `GeminiClient`, in addition to including `provider_name`, `model_name`, and `response_model.__name__` inside `_build_cache_key`.
- **Generic `MockClient`:** Stripped any sample-specific header strings from `MockClient`; it uses only `schemas/*.json` keywords and a generic `"continued"` check solely for offline plumbing tests.
- **Unmodified prompts/weights:** Kept the exact `0.60 / 0.25 / 0.15` ensemble weights and `< 0.40` threshold from Section 4.

## 6. Known limitations
- `scripts/classify_demo.py` still runs RapidOCR ingestion on all 10 scanned pages before classifying (~6 minutes of CPU preprocessing across 12 files), whereas classification + embedding itself takes `81.4s` uncached and `13.0s` cached.
- Live `429` retry was not triggered during the 12-call demo (all 12 succeeded cleanly); retry/backoff and JSON repair remain verified via mocked unit tests (`test_gemini_client_repair_and_retry_logic`).

## 7. Owner review checklist
1. Re-run `scripts.classify_demo` with `MOCK_LLM=false` (should hit the cache from Pass 1 in ~13s after ingestion, or inspect `.cache/llm`!):
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.classify_demo
   ```
2. Run the offline unit tests (including the cache isolation test):
   ```powershell
   $env:MOCK_LLM="true"
   .\.venv\Scripts\python.exe -m pytest tests/test_classify.py -v
   ```
3. Inspect [`app/llm.py`](../../app/llm.py), [`app/prompts.py`](../../app/prompts.py), and [`app/classify.py`](../../app/classify.py), and verify `.env` is **not** tracked (`git status --short`).

## 8. Questions you should now be able to answer
1. **What are an LLM API call and structured output?**
   An LLM API call sends a prompt (and optional images) over HTTPS to a model server. **Structured output** (`response_schema` + `response_mime_type="application/json"`) forces the model to reply in an exact Pydantic JSON shape instead of free-form prose.
2. **Why do we set `temperature=0`?**
   Temperature controls randomness; `0` makes the model pick the most deterministic, repeatable tokens for factual classification and extraction.
3. **Why combine three signals (LLM + keywords + embeddings)?**
   If one signal is confused (for example, embeddings leaning slightly toward `invoice` on a PO continuation page), the stronger signals outvote it and keep classification accurate.
4. **What do disk caching and retry-with-backoff solve?**
   **Disk caching** saves responses on disk (keyed by provider, model, schema, system prompt, and parts/image hashes) so repeat runs are fast and free; **retry-with-backoff** pauses progressively (`2s, 4s, 8s...`) on temporary `429` rate-limit or `5xx` errors.
5. **How are documents split inside a mixed PDF?**
   Consecutive pages stay in the same `DocumentGroup` only while `final_type` stays identical **and** `starts_new_document` is `False`; any type change or new document header starts a new group.

## 9. Glossary (new terms in this phase)
- **Structured output:** Constraining an LLM's JSON response to match a strict Pydantic schema.
- **Temperature:** A randomness setting for text generation (`0` = most deterministic).
- **Ensemble:** Combining multiple independent scoring signals (LLM + keywords + embeddings) into one decision.
- **Disk cache:** Storing API results on disk keyed by a hash of provider, model, schema, and input so repeat runs are instant and free.
- **Retry with exponential backoff:** Waiting progressively longer between retries after temporary server/rate-limit errors.
- **Prompt injection:** Malicious text hidden inside a document trying to trick the AI into ignoring its rules.

## 10. Next phase preview
- **Phase 5 — Extraction pipeline and API:** We will implement `app/extract.py` (chunked per-document extraction using RAG-retrieved schemas + page images + OCR hints), full response models in `app/models.py`, `app/pipeline.py`, and `POST /extract` (with `debug=true` mode) in `app/main.py`.
- **Needed from you:** Review Phase 4, push `Phase-4` and merge your PR into `main`, and reply `APPROVED: proceed to Phase 5`.

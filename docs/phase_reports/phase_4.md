# Phase 4 — LLM client and document classification — Report

## 1. What was built
- Added `google-genai`, `tenacity`, and `diskcache` to `requirements.txt` and installed them into `.venv`.
- Added classification and grouping **Pydantic** models (`ClassificationLabel`, `PageClassification`, `ClassificationResult`, `PageClassificationVotes`, `DocumentGroup`) in `app/models.py`.
- Implemented `LLMClient`, `GeminiClient`, `MockClient`, disk caching, **retry-with-backoff**, and JSON repair prompts in `app/llm.py`.
- Implemented classification prompts (`CLASSIFICATION_SYSTEM_PROMPT`, `build_classification_parts`) and **prompt-injection** sanitization (`sanitize_untrusted_text`) in `app/prompts.py`.
- Implemented the 3-signal page classifier and document splitter (`compute_keyword_scores`, `classify_pages`, `group_classified_pages`) in `app/classify.py`.
- Created `scripts/classify_demo.py` and `tests/test_classify.py`.

## 2. Why it exists
Before extracting fields, the system must know *what type* each page is (Invoice, Purchase Order, GRN, or Bill of Exchange) and *where one document ends and the next begins* inside a mixed PDF. Relying on a single guess is brittle, so we combine three independent signals—an LLM reading text + low-DPI page images, weighted schema keywords, and ChromaDB profile embeddings—and group consecutive pages into logical documents. Disk caching prevents burning API quota on re-runs, and `MockClient` keeps tests and development working offline.

*(Satisfies Requirements **1a** and **1b**.)*

## 3. How it works
1. **LLM Client (`app/llm.py`):**
   - `LLMClient.generate_structured()` hashes `(provider, model, schema, system, prompt text, SHA-256 of image bytes)` and checks `.cache/llm` (`diskcache`) before calling any model.
   - `GeminiClient` calls Google's `google-genai` SDK with `temperature=0`, `response_mime_type="application/json"`, and `response_schema=response_model`. Transient HTTP `429`/`5xx` errors retry automatically with exponential backoff (`tenacity`, up to 5 attempts), and invalid JSON triggers up to 2 repair prompts.
   - `MockClient` runs offline (`MOCK_LLM=true`) using deterministic keyword and continuation-header logic.
2. **Classification Prompt (`app/prompts.py`):**
   - Wraps the first 1,500 chars of each page inside `<document>...</document>` markers (`=== PAGE n ===`), strips suspicious instruction-override lines (`sanitize_untrusted_text`), and attaches `CLASSIFY_DPI=100` downscaled PNGs for `image`-mode pages.
3. **3-Signal Ensemble & Splitting (`app/classify.py`):**
   - **LLM vote (`0.60`):** One call across the PDF predicts `doc_type`, `confidence`, `starts_new_document`, and `reason` per page.
   - **Keyword vote (`0.25`):** Matches `classification_keywords` from `schemas/*.json`.
   - **Embedding vote (`0.15`):** Queries Chroma's `doc_type_profiles` collection.
   - Combines `0.60*llm + 0.25*keyword + 0.15*embedding`. If the highest score `< 0.40`, the page becomes `"unknown"`.
   - `group_classified_pages()` starts a new `DocumentGroup` whenever `final_type` changes or `starts_new_document=True` (for non-unknown pages).

**Tiny real example (`mixed_noisy_01.pdf`):**
- **Input:** 5-page scanned PDF containing a 2-page Invoice, 1-page Bill of Exchange, and 2-page Purchase Order.
- **Output groups:** `[(invoice, [1, 2]), (bill_of_exchange, [3]), (purchase_order, [4, 5])]`.

## 4. Evidence it works
All commands below were run directly in `D:\Project\IntelliDocs` on the `Phase-4` branch:

1. **Live `GEMINI_API_KEY` check (key never printed/logged):**
   The key currently in `.env` starts with `AQ` (`len=54`, not an `AIza...` Google AI Studio key). Both standard Gemini API and Vertex Express mode in `google-genai` rejected it with `401 UNAUTHENTICATED`:
   ```text
   google.genai.errors.ClientError: 401 UNAUTHENTICATED. {'error': {'code': 401, 'message': 'API key not valid. Please pass a valid API key.', 'status': 'UNAUTHENTICATED', 'details': [{'@type': 'type.googleapis.com/google.rpc.ErrorInfo', 'reason': 'ACCESS_TOKEN_TYPE_UNSUPPORTED', ...}]}}
   ```
   Because of this, live Flash model listing (`client.models.list()`) could not succeed yet, `gemini-2.5-flash` remains configured as default, and `classify_demo` was verified in `MOCK_LLM=true` mode (while `GeminiClient`'s retry & repair paths were verified via unit tests).

2. **Phase 4 unit tests (`tests/test_classify.py`):**
   ```text
   $env:MOCK_LLM="true"
   .\.venv\Scripts\python.exe -m pytest tests/test_classify.py -v
   tests/test_classify.py::test_keyword_scoring_picks_right_type_for_four_fixtures PASSED [ 20%]
   tests/test_classify.py::test_grouping_splits_mixed_and_back_to_back_documents PASSED [ 40%]
   tests/test_classify.py::test_classify_pages_offline_mock_mixed_and_unknown PASSED [ 60%]
   tests/test_classify.py::test_llm_disk_cache_hits_on_repeat_call PASSED   [ 80%]
   tests/test_classify.py::test_gemini_client_repair_and_retry_logic PASSED [100%]
   ============================= 5 passed in 23.18s ==============================
   ```

3. **Full 12-PDF classification demo (`scripts/classify_demo.py`, `MOCK_LLM=true`):**
   ```text
   Classification Demo (provider=mock, model=mock-deterministic-v1, mock_llm=True, cache_enabled=True)
   ====================================================================================================================
   File                         | Pg | LLM Vote              | Keyword Vote          | Embed Vote            | Final (Conf)        | Grp
   --------------------------------------------------------------------------------------------------------------------
   boe_clean_01.pdf             |  1 | bill_of_excha(0.95)   | bill_of_excha(1.00)   | bill_of_excha(0.51)   | bill_of_excha(0.90) | 0*
   boe_noisy_01.pdf             |  1 | bill_of_excha(0.95)   | bill_of_excha(1.00)   | bill_of_excha(0.52)   | bill_of_excha(0.90) | 0*
   grn_clean_01.pdf             |  1 | grn(0.95)             | grn(1.00)             | grn(0.52)             | grn(0.90)           | 0*
   grn_noisy_01.pdf             |  1 | grn(0.95)             | grn(1.00)             | grn(0.51)             | grn(0.90)           | 0*
   inv_clean_01.pdf             |  1 | invoice(0.95)         | invoice(1.00)         | invoice(0.51)         | invoice(0.90)       | 0*
   inv_clean_02.pdf             |  1 | invoice(0.89)         | invoice(1.00)         | invoice(0.45)         | invoice(0.85)       | 0*
   inv_hybrid_multipage_01.pdf  |  1 | invoice(0.80)         | invoice(0.57)         | invoice(0.42)         | invoice(0.69)       | 0*
   inv_hybrid_multipage_01.pdf  |  2 | invoice(0.86)         | invoice(0.43)         | invoice(0.45)         | invoice(0.69)       | 0 
   inv_noisy_01.pdf             |  1 | invoice(0.95)         | invoice(1.00)         | invoice(0.47)         | invoice(0.89)       | 0*
   mixed_clean_01.pdf           |  1 | invoice(0.80)         | invoice(0.57)         | invoice(0.38)         | invoice(0.68)       | 0*
   mixed_clean_01.pdf           |  2 | invoice(0.86)         | invoice(0.43)         | invoice(0.48)         | invoice(0.70)       | 0 
   mixed_clean_01.pdf           |  3 | purchase_orde(0.95)   | purchase_orde(1.00)   | bill_of_excha(0.12)   | purchase_orde(0.83) | 1*
   mixed_clean_01.pdf           |  4 | grn(0.95)             | grn(1.00)             | grn(0.37)             | grn(0.88)           | 2*
   mixed_noisy_01.pdf           |  1 | invoice(0.95)         | invoice(1.00)         | invoice(0.54)         | invoice(0.90)       | 0*
   mixed_noisy_01.pdf           |  2 | invoice(0.86)         | invoice(0.71)         | invoice(0.42)         | invoice(0.76)       | 0 
   mixed_noisy_01.pdf           |  3 | bill_of_excha(0.95)   | bill_of_excha(1.00)   | bill_of_excha(0.52)   | bill_of_excha(0.90) | 1*
   mixed_noisy_01.pdf           |  4 | purchase_orde(0.95)   | purchase_orde(1.00)   | purchase_orde(0.38)   | purchase_orde(0.88) | 2*
   mixed_noisy_01.pdf           |  5 | purchase_orde(0.86)   | invoice(0.14)         | invoice(0.27)         | purchase_orde(0.59) | 2 
   po_clean_01.pdf              |  1 | purchase_orde(0.95)   | purchase_orde(1.00)   | purchase_orde(0.27)   | purchase_orde(0.86) | 0*
   po_noisy_01.pdf              |  1 | purchase_orde(0.95)   | purchase_orde(1.00)   | bill_of_excha(0.23)   | purchase_orde(0.85) | 0*
   ====================================================================================================================
   Page-level accuracy : 20/20 (100.0%)
   Document split exact: 12/12 PDFs
   Pass 1 time: 5080 ms | Pass 2 (cached) time: 4665 ms (cache_hits=12/12)
   ```

## 5. Decisions, trade-offs and deviations
- **Live Gemini API blocked by key format (`ACCESS_TOKEN_TYPE_UNSUPPORTED`):** The token currently in `.env` (`AQ...`) was rejected with `401 UNAUTHENTICATED` by Gemini API; we did not alter `.env` and verified Phase 4 offline via `MOCK_LLM=true` plus mocked `GeminiClient` retry/repair unit tests. Once an `AIza...` Google AI Studio key is placed in `.env`, live classification and model listing will work immediately.
- **Why the 3 votes disagreed on 3 pages (expected behavior):**
  - `mixed_clean_01.pdf` p3 & `po_noisy_01.pdf` p1: Embedding vote picked `bill_of_exchange` weakly (`0.12` / `0.23`) because generic commercial terms ("payment", "USD", "terms") sit near the BoE profile, while LLM + keywords strongly chose `purchase_order` (`0.83` / `0.85`).
  - `mixed_noisy_01.pdf` p5: This is Page 2 of a Purchase Order (`OrderLineItems(Continued)`) with no `"Purchase Order"` title; keyword and embedding votes weakly picked `invoice` (`0.14` / `0.27`), while the LLM saw the continuation context and voted `purchase_order` (`0.86`), yielding final `purchase_order(0.59)` and preserving Group `2`.
- **Cache key includes SHA-256 of image bytes:** Hashing raw image bytes instead of object pointers ensures identical scanned PDFs hit `.cache/llm` across separate runs.

## 6. Known limitations
- Live `GeminiClient` end-to-end call against Google's servers has not yet been verified because `.env` needs a valid Google AI Studio (`AIza...`) key.
- In `MOCK_LLM=true` mode, Pass 1 and Pass 2 runtimes look similar (`5.08s` vs `4.67s`) because `MockClient` takes `< 1ms` while Chroma's MiniLM embeddings run locally on all 20 pages in both passes; with live Gemini API, caching eliminates 12 network calls on Pass 2.

## 7. Owner review checklist
1. **Replace `GEMINI_API_KEY` in `.env`** with an `AIza...` key from [Google AI Studio](https://aistudio.google.com/apikey), then test one tiny call:
   ```powershell
   .\.venv\Scripts\python.exe -c "from google import genai; from app.config import get_settings; s=get_settings(); c=genai.Client(api_key=s.gemini_api_key); print([m.name for m in c.models.list() if 'flash' in m.name.lower()][:5]); print(c.models.generate_content(model=s.gemini_model, contents='Reply OK').text)"
   ```
2. Run the offline Phase 4 tests and demo:
   ```powershell
   $env:MOCK_LLM="true"
   .\.venv\Scripts\python.exe -m pytest tests/test_classify.py -v
   .\.venv\Scripts\python.exe -m scripts.classify_demo
   ```
3. Inspect [`app/prompts.py`](../../app/prompts.py) and [`app/classify.py`](../../app/classify.py) and review the table printed for `mixed_noisy_01.pdf`.
4. Confirm `.env` is **not** tracked by Git (`git status --short`).

## 8. Questions you should now be able to answer
1. **What are an LLM API call and structured output?**
   An LLM API call sends a prompt (and optional images) over HTTPS to a model server. **Structured output** (`response_schema` + `response_mime_type="application/json"`) forces the model to reply in an exact Pydantic JSON shape instead of free-form prose.
2. **Why do we set `temperature=0`?**
   Temperature controls randomness; `0` makes the model pick the most deterministic, repeatable tokens for factual classification and extraction.
3. **Why combine three signals (LLM + keywords + embeddings)?**
   If one signal is confused (e.g., an embedding slightly prefers BoE on a PO), the other two signals outvote it and raise overall reliability.
4. **What do disk caching and retry-with-backoff solve?**
   **Disk caching** saves responses on disk so re-running evaluations or demos costs zero API quota; **retry-with-backoff** pauses briefly (`2s, 4s, 8s...`) and retries automatically if the free tier returns temporary `429` rate-limit or `5xx` errors.
5. **How are documents split inside a mixed PDF?**
   Consecutive pages stay in the same `DocumentGroup` only while `final_type` remains identical **and** `starts_new_document` is `False`; any type change or new document header starts a new group.

## 9. Glossary (new terms in this phase)
- **Structured output:** Constraining an LLM's JSON response to match a strict Pydantic schema.
- **Temperature:** A randomness setting for text generation (`0` = most deterministic).
- **Ensemble:** Combining multiple independent scoring signals (LLM + keywords + embeddings) into one decision.
- **Disk cache:** Storing API results on disk keyed by a hash of the input so repeat runs are instant and free.
- **Retry with exponential backoff:** Waiting progressively longer between retries after temporary server/rate-limit errors.
- **Prompt injection:** Malicious text hidden inside a document trying to trick the AI into ignoring its rules.

## 10. Next phase preview
- **Phase 5 — Extraction pipeline and API:** We will implement `app/extract.py` (chunked per-document extraction using RAG-retrieved schemas + page images + OCR hints), full response models in `app/models.py`, `app/pipeline.py`, and `POST /extract` (with `debug=true` mode) in `app/main.py`.
- **Needed from you:** Review Phase 4, update `.env` with a valid Google AI Studio (`AIza...`) `GEMINI_API_KEY` if you want live Gemini calls in Phase 5, push/merge `Phase-4` into `main`, and reply `APPROVED: proceed to Phase 5`.

# Phase 13 — Optional Groq Fallback — Report

> **Status note:** `GroqClient` (`LLM_PROVIDER=groq`) is **implemented and smoke-tested, not evaluated; accuracy is not claimed.**

## 1. What was built

- **Groq backend client ([`app/llm.py`](../../app/llm.py)):** Added `GroqClient` behind the existing `LLMClient` interface and refactored shared retry-with-capped-backoff (`_run_with_backoff`) and 2-attempt JSON validation repair (`_run_with_repair`) + API-key redaction (`_redact_secret`) helpers reused by both `GeminiClient` and `GroqClient`:
  - Uses Groq's OpenAI-compatible Chat Completions endpoint (`https://api.groq.com/openai/v1/chat/completions`) via `httpx` with `temperature=0.0` and strict JSON Schema (`_pydantic_to_strict_json_schema`, gracefully falling back to `strict: False` / `json_object` if a model rejects strict schemas).
  - Isolates `diskcache` keys automatically by `"provider": "groq"` and `"model": cfg.groq_model` inside `_build_cache_key`.
  - Redacts `GROQ_API_KEY`, `Bearer` tokens, and `gsk_` prefixes from logs and error exceptions (`RateLimitQuotaError`, `LLMResponseError`).
- **Configuration & health reporting ([`app/config.py`](../../app/config.py), [`.env.example`](../../.env.example), [`app/main.py`](../../app/main.py)):** Added `GROQ_MODEL` (default `qwen/qwen3.8-27b`) and updated `GET /health` so `model` reflects `current.groq_model` when `LLM_PROVIDER=groq`.
- **Vision-to-OCR fallback warning ([`app/llm.py`](../../app/llm.py), [`app/pipeline.py`](../../app/pipeline.py)):** Checked Groq's live documentation (`console.groq.com/docs/models`, `console.groq.com/docs/structured-outputs`, `console.groq.com/docs/deprecations`) and live `/openai/v1/models`: legacy Llama 4 vision models were deprecated, while `qwen/qwen3.8-27b` supports both `image_url` and strict `json_schema` (subject to a `7,000` ITPM / `1,000` OTPM free-tier ceiling) and `openai/gpt-oss-120b` is text-only with strict `json_schema` (`8,000` TPM). When a non-vision model (or runtime `400`/`413` image rejection) runs on scanned pages, `GroqClient` logs a clear warning, drops `ImagePart`s to rely on text + OCR only, and `run_pipeline` attaches the fallback warning to both packet and document `warnings`.
- **Offline stubbed tests ([`tests/test_groq.py`](../../tests/test_groq.py)):** Added 5 unit/pipeline tests using `httpx.MockTransport` covering provider selection/missing key error, `/health` model reporting, provider+model cache isolation and hits, `503`/`429` retry + JSON repair + key redaction, and scanned-page text/OCR fallback warnings.

## 2. Why it exists

Relying on a single hosted LLM vendor risks outage or quota blocks. Implementing `GroqClient` behind `LLMClient` provides a drop-in fallback controlled purely by `.env` (`LLM_PROVIDER=groq`) without changing prompts, guardrails, schemas, or evaluation files.

## 3. How it works

1. `get_llm_client()` instantiates `GroqClient(settings)` when `LLM_PROVIDER=groq` and `MOCK_LLM=false`.
2. `_build_cache_key()` hashes `("groq", model_name, schema_name, system, parts)` so Groq entries never collide with Gemini or `MockClient`.
3. For each call, `_pydantic_to_strict_json_schema()` inlines `$defs`/`$ref` and marks `additionalProperties: false`. If the model rejects images (`not supports_vision`, or HTTP `400` / `413` / input-token limit on attached PNGs), `GroqClient` strips `ImagePart`s and retries text+OCR only while recording `used_ocr_fallback=True`.
4. `run_pipeline` emits a clear warning when scanned (`image`-mode) pages fall back to OCR-only extraction.

## 4. Evidence it works

- **Offline stubbed HTTP + full backend test suite (`MOCK_LLM=true`):** `$env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v` -> **`62 passed, 1 warning in 222.62s (0:03:42)`** (including all `5` new `tests/test_groq.py` stubbed-HTTP tests and `test_docs_headline_numbers_match_results_json`).
- **Live Groq smoke run (`MOCK_LLM=false`, `LLM_PROVIDER=groq`) on 3 PDFs from `eval/dataset/pdfs/`:**
  1. **`GROQ_MODEL=openai/gpt-oss-120b` (`reasoning_effort="low"`, `max_completion_tokens=4096`):**
     - **Clean digital (`inv_clean_01.pdf`):** `6.70s` (`6696ms`), `type=invoice` (`0.92`), `4` line items, `4` discovered fields, `invoice_number='INV/26-4754' (1.00, ok)`, `invoice_date='07/10/2026' (1.00, ok)`, `due_date='06/11/2026' (1.00, ok)`, `vendor_address='0839 Samantha Oval Apt. 571, Jamesland 58855' (1.00, ok)`.
     - **Scanned noisy (`inv_noisy_01.pdf`):** `19.18s` (`19175ms`), `type=invoice` (`0.91`), `4` line items, `4` discovered fields, `invoice_number='INV/26-1949' (1.00, ok)`, `vendor_tax_id='19ERJSW0313O4ZY' (1.00, ok)`, `buyer_name='Long-Lee' (1.00, ok)`; emitted explicit warning `"Groq model 'openai/gpt-oss-120b' does not support vision; fell back to text and OCR only for scanned pages."` + caught arithmetic discrepancy (`expected total 88889.40 != total_amount 89339.40`).
     - **Mixed packet (`mixed_clean_01.pdf`, 4 pages, 3 docs):** Detected all 3 documents cleanly (`doc[0] invoice` `0.78` `[1, 2]` with `INV-95689`, `doc[1] purchase_order` `0.85` `[3]` with `PO-2026-8246`, `doc[2] grn` `0.90` `[4]` with `GRN-2026-663`, plus `line_items_fragmented` / `label_consistent` review flags); uncached multi-doc extraction took `94.16s` due to `8,000` TPM `429` retry waits (`1.56s` warm cached).
  2. **`GROQ_MODEL=qwen/qwen3.8-27b` (multimodal vision + strict JSON):**
     - Succeeded on single-page `inv_clean_01.pdf` (`5.67s`, `invoice` `0.92`, `4` line items, `review=False`) and single-page scanned `inv_noisy_01.pdf` (`invoice`, `4` line items, vision enabled), but hit Groq free-tier's `429` limit (`OTPM: Limit 1000, Requested 1952`) on multi-page `mixed_clean_01.pdf`.

## 5. Decisions, trade-offs and deviations

- **Used `httpx` directly instead of adding the `groq` SDK package:** `httpx` (`0.29.0`) is already installed, keeps dependencies minimal, lets offline tests stub HTTP cleanly with `httpx.MockTransport`, and exposes exact status codes + `Retry-After` / `x-ratelimit-reset-tokens` headers.
- **Set `reasoning_effort="low"` and `max_completion_tokens=4096` for `gpt-oss` models:** Live testing showed default settings caused `openai/gpt-oss-120b` to exhaust its default completion budget on hidden reasoning before finishing JSON; constraining `reasoning_effort="low"` resolved it without altering prompts.
- **Did not evaluate Groq on full benchmarks:** Per Phase 13 scope, Groq fallback is documented honestly as **implemented and smoke-tested, not evaluated; accuracy is not claimed**, leaving all Phase 11 headline numbers and `eval/` files untouched.

## 6. Known limitations

- On Groq's free `on_demand` tier, `qwen/qwen3.8-27b` enforces `7,000` ITPM and `1,000` OTPM ceilings, causing multi-page documents or rapid bursts to hit `429`; `openai/gpt-oss-120b` avoids the `1,000` OTPM cap (`8,000` TPM) but lacks vision and processes scanned pages via RapidOCR text only.
- Accuracy against `eval/dataset/`, `eval/holdout/`, `eval/multiline2/`, or `eval/test_final2/` was not measured on Groq.

## 7. Owner review checklist

1. Confirm [`app/prompts.py`](../../app/prompts.py), `eval/`, and headline numbers are completely unchanged:
   ```powershell
   git diff main -- app/prompts.py eval/ docs/EVALUATION_REPORT.md
   ```
2. Run offline backend tests (including stubbed HTTP `GroqClient` tests):
   ```powershell
   $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
   ```
3. Optional live check with your `.env`: temporarily set `LLM_PROVIDER=groq` and query `GET /health` or `POST /extract`.

## 8. Questions you should now be able to answer

1. **How does `GroqClient` keep cached answers isolated from Gemini and Mock mode?**
   `LLMClient._build_cache_key` includes `provider_name`, `model_name`, `schema`, `system`, and serialized parts/image hashes before SHA-256 hashing.
2. **What happens when `LLM_PROVIDER=groq` uses a text-only model on a scanned PDF?**
   `GroqClient.supports_vision` returns `False`, strips `ImagePart`s cleanly (preserving OCR text), sets `used_ocr_fallback=True`, logs a warning, and `run_pipeline` attaches a warning to the response and document objects.
3. **Why use `httpx` instead of another OpenAI/Groq wrapper SDK?**
   It reuses an existing project dependency, gives direct control over strict JSON Schema payloads and rate-limit headers, and makes offline HTTP stubbing (`httpx.MockTransport`) deterministic.

## 9. Glossary (new terms in this phase)

- **Strict JSON Schema (`strict: true`):** Constrained decoding mode supported by Groq's `qwen/qwen3.8-27b` and `openai/gpt-oss-120b` requiring inlined definitions, `additionalProperties: false`, and every property listed under `required`.
- **ITPM / OTPM:** Input Tokens Per Minute and Output Tokens Per Minute free-tier rate limits returned by Groq's API headers and `429` payloads.
- **`httpx.MockTransport`:** In-memory stub transport for `httpx.Client` allowing full HTTP request/header/retry/error-body testing completely offline.


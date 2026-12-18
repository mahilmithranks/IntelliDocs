# IntelliDocs — Intelligent Multi-Document Extraction System

IntelliDocs is a FastAPI extraction service that ingests multi-page digital, scanned, or hybrid business PDFs (Invoices, Purchase Orders, Goods Received Notes, and Bills of Exchange), automatically classifies and splits mixed document packets, retrieves schema definitions from a local ChromaDB knowledge base, extracts structured header fields, dynamic `discovered_fields`, and line-item tables using Google Gemini Flash, and verifies every output with deterministic evidence-grounding, normalization, and arithmetic guardrails plus page citations and word bounding boxes.

**Documentation:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md) | [demo/DEMO.md](demo/DEMO.md) | [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | [docs/FINAL_CHECKLIST.md](docs/FINAL_CHECKLIST.md) | [docs/VIVA_NOTES.md](docs/VIVA_NOTES.md)

## Quickstart (Windows PowerShell, Python 3.10)

```powershell
python -m venv .venv          # or: py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt   # or: pip install -r requirements.lock.txt for exact pinned versions
Copy-Item .env.example .env       # add your GEMINI_API_KEY (or set MOCK_LLM=true for offline tests)
python -m uvicorn app.main:app --reload
```

Verify health and extract a sample PDF in a second terminal (`curl` in PowerShell is an alias for `Invoke-WebRequest`, so always use `curl.exe --noproxy "*"`):

```powershell
curl.exe --noproxy "*" "http://localhost:8000/health"
curl.exe --noproxy "*" --max-time 300 -X POST "http://localhost:8000/extract" -F "file=@eval/dataset/pdfs/mixed_noisy_01.pdf"
```

## Evaluation Headline Numbers

Results below come directly from `eval/results/results.json` (dev), `eval/results/holdout_phase11.json` (hold-out), `eval/results/test_final_results.json` (`test_final`, `--seed 9000`, **measured before the Phase 11 fixes**), and `eval/results/test_final2_results.json` (`test_final2`, `--seed 11000`, **evaluated once on frozen code after Phase 11**).

> **Development disclosure:** **`dev` (`eval/dataset/`), `hold-out` (`eval/holdout/`), and `multiline2` (`eval/multiline2/`) were all used during development**, so **only `test_final2` (`eval/test_final2/`) is a post-fix unseen number** (and the older `test_final` remains frozen as measured before the Phase 11 fixes).

> **Known weak spots & caveats:** `needs_review` scored **75.00% precision / 75.00% recall** (`flagged=4`, `with_error=4`; **`6 / 233`** wrong predictions stayed `status=ok`, `4` of them unguessed ambiguous dates and `2` wrapped address interleavings) on the post-fix unseen `test_final2` set (and **50.00% / 40.00%** on pre-Phase-11 `test_final`, **0.00% / 0.00%** on `eval/multiline2/`). All benchmark datasets are **synthetically generated** (`reportlab` + `faker` + seeded OpenCV scan degradations); real-world testing so far covers only 3 public digital sample invoices inspected by eye (no real scanned PDF tested yet).

| Dataset | Doc Type | Page Class | Split (all / mixed) | Field Acc | Field P / R / F1 | Abstain / Halluc | Line-Item F1 | Cell Acc | Discovery P / R / F1 | Page Cite | Wrong w/ `ok` | `needs_review` P / R | Mean s/doc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Dev** (`eval/dataset/`, Phase 11) | **100.00%** (16/16) | **100.00%** (20/20) | **100.00% / 100.00%** (12/12; 2/2) | **99.24%** (261/263) | **99.13% / 99.13% / 99.13%** | **100.00% / 0.00%** (34/34) | **100.00%** (76/76) | **100.00%** (477/477) | **100.00% / 100.00% / 100.00%** (51/51) | **100.00%** (227/227) | `2/229` | **100.00% / 100.00%** | **7.278s** *(warm)* |
| **Hold-out** (`eval/holdout/`, Phase 11) | **100.00%** (16/16) | **100.00%** (20/20) | **100.00% / 100.00%** (12/12; 2/2) | **98.10%** (258/263) | **97.87% / 97.87% / 97.87%** | **100.00% / 0.00%** (28/28) | **97.99%** (73/76) | **100.00%** (470/470) | **100.00% / 100.00% / 100.00%** (51/51) | **100.00%** (230/230) | `5/235` | **100.00% / 100.00%** | **8.429s** *(warm)* |
| **Final unseen set before Phase 11 fixes** (`test_final`, `--seed 9000`) | **100.00%** (16/16) | **100.00%** (20/20) | **100.00% / 100.00%** (12/12; 2/2) | **99.62%** (262/263) | **99.57% / 99.57% / 99.57%** | **100.00% / 0.00%** (28/28) | **100.00%** (72/72) | **99.16%** (472/476) | **100.00% / 100.00% / 100.00%** (51/51) | **100.00%** (234/234) | `1/235` | **50.00% / 40.00%** | **55.854s** *(cold)* |
| **Final unseen set after Phase 11** (`test_final2`, `--seed 11000`) | **100.00%** (16/16) | **100.00%** (22/22) | **100.00% / 100.00%** (12/12; 2/2) | **97.72%** (257/263) | **97.42% / 97.42% / 97.42%** | **100.00% / 0.00%** (30/30) | **100.00%** (85/85) | **100.00%** (537/537) | **100.00% / 100.00% / 100.00%** (45/45) | **100.00%** (227/227) | `6/233` | **75.00% / 75.00%** | **30.876s** *(cold)* |

On the Phase 11 6-PDF `eval/multiline2/` development suite (numbered two-line items with right-aligned `Amount [EUR]` and cross-page splits), Line-Item Row F1 improved from **70.77% -> 100.00%** (`46/56 -> 56/56`), Line-Item Cell Accuracy improved from **73.48% -> 100.00%** (`169/230 -> 280/280`), rejected multi-line addresses dropped from `3 -> 0`, and buyer/supplier swaps stayed **0**. That generalization held at **100.00%** Row F1 (`85/85`) and **100.00%** Cell Accuracy (`537/537`) on the unseen `test_final2` suite.

Full breakdowns, failure modes, real-document findings, and calibration tables live in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md) and [demo/DEMO.md](demo/DEMO.md).

## Architecture

```mermaid
flowchart TD
  A["PDF upload (POST /extract)"] --> B["Ingest: PyMuPDF per-page triage"]
  B -->|text page| C1["Header/party column-ordered text + word boxes"]
  B -->|image page| C2["OpenCV: 0/90/180/270 orientation, border crop, deskew, denoise"]
  C2 --> C3["RapidOCR: text + line boxes"]
  C1 --> D["3-signal page classifier: Gemini (0.60) + keywords (0.25) + Chroma profile (0.15)"]
  C3 --> D
  D --> E["Group consecutive pages into documents"]
  E --> F["RAG: retrieve field definitions from ChromaDB"]
  F --> G["Multimodal LLM extraction: Gemini Flash JSON schema output"]
  G --> H["Guardrails: evidence grounding, row-band check, validators, arithmetic, bbox"]
  H --> I["Confidence scoring + field status + needs_review flags"]
  I --> J["JSON response with page citations and optional bbox"]
  K[("ChromaDB: field_definitions, doc_type_profiles")] --> F
  K --> D
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for component details, design trade-offs, confidence math, and scaling notes.

## Prerequisites & Configuration

- **OS:** Windows 10/11 (PowerShell)
- **Python:** 3.10 (tested on Python 3.10.11)
- **System dependencies:** None — PDF rendering, OpenCV preprocessing, RapidOCR, and ChromaDB embeddings are all `pip`-installed (no Tesseract or Poppler required).
- **API key:** Google AI Studio `GEMINI_API_KEY` in `.env` (or `MOCK_LLM=true` for offline mode). Optional fallback: set `LLM_PROVIDER=groq`, `GROQ_API_KEY`, and `GROQ_MODEL` (`qwen/qwen3.8-27b` for multimodal vision + strict JSON or `openai/gpt-oss-120b` for text-only + OCR fallback with a warning on scanned pages; **implemented and smoke-tested, not evaluated; accuracy is not claimed**).
- **First online run:** ChromaDB downloads its default MiniLM ONNX embedding model (~80 MB) once and persists collections under `.chroma/`.

## Running the Service & API Examples

Start the server (`python -m uvicorn app.main:app --reload`), open Swagger UI at `http://localhost:8000/docs`, or query from PowerShell:

```powershell
curl.exe --noproxy "*" "http://localhost:8000/health"
curl.exe --noproxy "*" "http://localhost:8000/schemas"
curl.exe --noproxy "*" -X POST "http://localhost:8000/extract" -F "file=@eval/dataset/pdfs/mixed_noisy_01.pdf"
```

### Expected processing time

- **Digital (native-text) pages:** Take only **seconds** (`~0.5–3 s` cached, `~5–7 s` uncached with live Gemini latency; `preprocess: 0 ms`).
- **Scanned / noisy pages:** Take **roughly 10 to 25 seconds per scanned page** on CPU (cold uncached `test_final2` averaged **`22.5 s` per page**, median **`16 s` per document**, combining RapidOCR/OpenCV preprocessing and live Gemini calls). Across two measured uncached runs of 5-page `mixed_noisy_01.pdf` (`4` noisy scans + `1` text page), total time was **97.8 s** and **86.4 s** with **`0` retries**. For the Phase 10 `546.9 s` clean-clone run, the clean-clone log attributed about `467 s` to RapidOCR preprocessing; the retry-backoff explanation was not confirmed.
- **Start-up warm-up & cold first request:** With `WARMUP_ON_STARTUP=true` (default), FastAPI's `lifespan` preloads ChromaDB's MiniLM embedder and RapidOCR ONNX models at boot (**`3.48 s` / `3,477 ms`** measured), and the immediate cold first `POST /extract` on `mixed_noisy_01.pdf` (`CACHE_ENABLED=false`) took **`84.57 s`** (`0` retries).
- **300-second timeout (~12-page scan ceiling):** At `~22.5 s` per scanned page, **scans longer than about 12 pages may return HTTP `504` with the default `300` s timeout; raise `REQUEST_TIMEOUT_S` for long scans** (`MAX_RETRY_BACKOFF_S=60` caps retry waits; exceeding `REQUEST_TIMEOUT_S` returns HTTP `504` with `request_id`). Browser Swagger UI (`/docs`) can also time out on slow scans, so use `curl.exe` with `--max-time`:

```powershell
curl.exe --noproxy "*" --max-time 300 -X POST "http://localhost:8000/extract" -F "file=@eval/dataset/pdfs/mixed_noisy_01.pdf"
```

## Web UI

A single-page React + Vite inspection UI lives in [`frontend/`](frontend/).

1. **Start the FastAPI backend first** (Terminal 1, from repo root):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   python -m uvicorn app.main:app --reload
   ```
2. **Install dependencies and start the Vite dev server** (Terminal 2):
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
3. Open `http://localhost:5173/`. Vite proxies `/extract` (with a 6-minute timeout) and `/health` to `http://127.0.0.1:8000`, so drag-and-drop PDF upload, elapsed-time status, colour-coded confidence tables, evidence snippets, validation checks, and JSON download/inspection work without CORS configuration.

## Deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for single-container deployment (serving FastAPI + built `frontend/dist/` together from [`Dockerfile`](Dockerfile) so no CORS setup is needed and 300 s scan timeouts are supported) on **Google Cloud Run (recommended)**, **Railway**, **local Docker**, or **split Vercel + backend hosting**:

```powershell
# Local single-container test
docker build -t intellidocs:latest .
docker run -p 8000:8000 --env-file .env intellidocs:latest
```

### Sample Response (shortened from `demo/outputs/inv_clean_01.json`)

```json
{
  "request_id": "25106e71a805",
  "filename": "inv_clean_01.pdf",
  "num_pages": 1,
  "processing_ms": 495,
  "timings_ms": {"ingest": 9, "preprocess": 0, "classify": 227, "extract": 218, "guardrails": 41},
  "pages": [
    {"page": 1, "mode": "text", "rotation_applied": 0, "deskew_angle": 0.0, "border_cropped": false, "document_index": 0}
  ],
  "documents": [
    {
      "document_index": 0,
      "document_type": "invoice",
      "type_confidence": 0.9246,
      "pages": [1],
      "needs_review": false,
      "fields": {
        "invoice_number": {
          "value": "INV/26-4754",
          "normalized_value": "INV/26-4754",
          "confidence": 1.0,
          "status": "ok",
          "page": 1,
          "evidence": "Tax Invoice #: INV/26-4754",
          "bbox": [0.6764, 0.105, 0.7619, 0.1157],
          "source": "schema",
          "checks": {"value_score": 1.0, "grounding": 1.0, "evidence_score": 1.0, "value_grounded": true, "format_valid": true, "label_consistent": true, "arithmetic_passed": true}
        },
        "buyer_tax_id": {
          "value": null,
          "normalized_value": null,
          "confidence": 0.0,
          "status": "missing",
          "page": null,
          "evidence": null,
          "bbox": null,
          "source": "schema",
          "checks": {}
        }
      },
      "discovered_fields": {
        "salesperson": {"value": "Ashley Miller", "normalized_value": "Ashley Miller", "confidence": 1.0, "status": "ok", "page": 1, "evidence": "Salesperson: Ashley Miller", "source": "discovered"}
      },
      "line_items": [
        {"row": 1, "page": 1, "confidence": 1.0, "evidence": "Pneumatic Actuator Cylinder 63mm 8412 10 PCS ₹2,190.00 18% ₹21,900.00", "cells": {"description": "Pneumatic Actuator Cylinder 63mm", "quantity": "10", "unit_price": "₹2,190.00", "amount": "₹21,900.00"}}
      ],
      "missing_required_fields": [],
      "low_confidence_fields": [],
      "rejected_fields": [],
      "validation": {"checks": [{"name": "row_qty_times_unit_price", "passed": true}, {"name": "line_items_sum_matches_subtotal", "passed": true}, {"name": "totals_reconcile", "passed": true}]},
      "warnings": []
    }
  ],
  "warnings": [],
  "debug": null
}
```

## Demo, Evaluation, Samples, and Tests

- **Run the 12-PDF demo** (writes `demo/outputs/*.json` and `demo/DEMO.md`):
  ```powershell
  python -m scripts.run_demo
  ```
- **Smoke-test local real PDFs** (git-ignored under `eval/real/`, printing first `N` line items and validation checks):
  ```powershell
  python -m scripts.smoke_real --items 3
  ```
- **Run evaluation** (writes `eval/results/results.json`, `eval/results/errors.csv`, and updates tables in `docs/EVALUATION_REPORT.md`):
  ```powershell
  python -m eval.run_eval
  ```
- **Regenerate synthetic datasets** (`eval/dataset/` uses `--seed 0`; `--seed 5000` for hold-out, `--seed 9000` for `test_final`):
  ```powershell
  python -m scripts.build_dataset
  ```
- **Run unit & API tests offline (`MOCK_LLM=true`)**:
  ```powershell
  $env:MOCK_LLM="true"
  python -m pytest -m "not slow" -v   # fast subset (excludes OCR/real-PDF tests)
  python -m pytest -v                 # full suite
  ```

### Offline `MOCK_LLM` Mode & Optional Groq Fallback

Setting `MOCK_LLM=true` switches `app/llm.py` from `GeminiClient` to `MockClient`, which classifies pages using `schemas/*.json` keywords and extracts schema fields via generic regex matching without network calls or an API key. `MockClient` disables disk caching so mock outputs never contaminate `.cache/llm`.

Setting `LLM_PROVIDER=groq` selects `GroqClient` behind the same `LLMClient` interface (using `httpx` against Groq's OpenAI-compatible Chat Completions endpoint with strict JSON Schema output, shared SHA-256 disk caching isolated by provider + model, `MAX_RETRY_BACKOFF_S`-capped backoff, 2 JSON repair retries, API-key redaction, and automatic fallback to text + OCR only with a warning when scanned pages hit a non-vision model such as `openai/gpt-oss-120b`). Note: Groq fallback is **implemented and smoke-tested, not evaluated; accuracy is not claimed**.

## Project Structure

```text
IntelliDocs/
├── app/                   # FastAPI service, ingest, OpenCV/RapidOCR, Chroma KB, Gemini client, guardrails
├── schemas/               # JSON document schemas (invoice, purchase_order, grn, bill_of_exchange)
├── scripts/               # Dataset generators, stage demos, smoke_real.py, and scripts/run_demo.py
├── eval/
│   ├── dataset/           # 12 dev PDFs + ground-truth JSONs
│   ├── holdout/           # 12 Layout-C holdout PDFs + ground-truth JSONs
│   ├── multiline/         # 6 multiline-table PDFs + ground-truth JSONs (seed 7000)
│   ├── multiline2/        # 6 faithful 2-line + right-aligned Amount [EUR] + page-break PDFs (seed 8000)
│   ├── test_final/        # 12 final unseen PDFs (--seed 9000, evaluated once before Phase 11 fixes)
│   ├── test_final2/       # 12 post-Phase-11 unseen PDFs (--seed 11000, Layout C + 2-line Amount [EUR])
│   ├── results/           # results.json, errors.csv, frozen baselines, holdout_phase11.json, multiline*.json, test_final*_results.json
│   └── run_eval.py        # End-to-end evaluation harness
├── demo/
│   ├── DEMO.md            # Reproduction guide and 12-PDF summary table
│   └── outputs/           # 12 ExtractionResponse JSON outputs
├── frontend/              # Optional React + Vite single-page extraction inspector
├── docs/
│   ├── ARCHITECTURE.md    # <=2-page architecture & design decisions note
│   ├── EVALUATION_REPORT.md
│   ├── FINAL_CHECKLIST.md # Honest Section 15 audit
│   ├── VIVA_NOTES.md      # Pitch, walkthrough, glossary & interview Q&A
│   └── phase_reports/     # Phase-by-phase build reports (phase_0.md .. phase_13.md)
├── tests/                 # Offline pytest suite (MOCK_LLM=true)
├── .env.example
├── requirements.txt
├── requirements.lock.txt
└── pytest.ini
```

## Limitations

- **Synthetic vs real-world evaluation:** All benchmark suites were generated via `reportlab` + `faker` + seeded OpenCV scan degradations. Real-world validation covers only 3 public digital sample invoices checked by eye: a public sample invoice with two-line item rows (fixed from `42` alternating split rows / shifted amounts to `21` aligned rows), a public sample invoice with a watermark (fixed from `duplicate_citation`, bare `"$"` auto-normalization, and false `vendor_address` rejection at `0.58`), and a public sample invoice with a 28-line table spanning two pages (`28` rows passing all 3 arithmetic checks; `amount_due` was left empty on one real invoice even though a `'TOTAL DUE'` line was printed: a missed field, not a wrong value); **no real scanned PDF has been tested yet**.
- **Confidence scores vs user protection & silent wrapped-address errors (`test_final2`):** Confidence scores are model-reported and mostly high, so they are weak evidence of correctness; what protects the user is grounding, validation checks, and the `needs_review` flag, which still misses silent value errors. On unseen `eval/test_final2/`, two wrapped two-column addresses on `inv_clean_02.pdf` interleaved and were not flagged—the same failure class as the earlier buyer/supplier swap, where every fragment exists on the page so grounding cannot catch it (`vendor_address` was assembled from fragments of two adjacent lines at `confidence=0.96`, `status=ok`, and `buyer_address` was truncated after `"Apt. 424,"` at `confidence=1.0`, `status=ok`, so wrapped addresses remain a weak spot).
- **`needs_review` small-sample variance & false/ambiguous triggers (`test_final2`):** On `eval/test_final2/`, `needs_review` precision and recall were **75.00% and 75.00%** on only **4 documents** (`flagged=4`, `with_error=4`), including `1` false `line_item_row_inconsistent` warning on scanned `inv_noisy_01.pdf` (`100%` of its rows/cells/fields matched) and `4` ambiguous numeric dates (`<= 12` both day and month) kept as printed and flagged (`ambiguous_date`), not guessed. (Pre-Phase-11 `eval/test_final/` scored `50.00% / 40.00%`; `eval/multiline2/` scored `0.00% / 0.00%`; un-cued `$` / `kr` / `¥` currency symbols also intentionally remain unnormalized with warnings.)
- **CPU scan latency & timeout limit:** Scanned pages take roughly **10 to 25 seconds per page** on CPU (`test_final2` averaged `22.5 s/page`, median `16 s/doc`), so **scans longer than about 12 pages may return HTTP `504` with the default `300` s timeout; raise `REQUEST_TIMEOUT_S` for long scans**. Digital pages default to `USE_VISION_FOR_TEXT_PAGES=false` and limit `COLUMN_ORDERING` strictly to header/party blocks.
- **Uncached LLM variance & rate limits:** Determinism checks reflect the warm `.cache/llm` disk cache; live uncached Gemini calls can still vary across runs or hit `429`/`503` spikes (guarded by `MAX_RETRY_BACKOFF_S=60`, `WARMUP_ON_STARTUP=true`, and `REQUEST_TIMEOUT_S=300`).


Done by Mahil Mithran K S


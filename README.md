# IntelliDocs — Intelligent Multi-Document Extraction System

IntelliDocs is a FastAPI extraction service that ingests multi-page digital, scanned, or hybrid business PDFs (Invoices, Purchase Orders, Goods Received Notes, and Bills of Exchange), automatically classifies and splits mixed document packets, retrieves schema definitions from a ChromaDB knowledge base, extracts structured header fields, discovered key-value pairs, and line-item tables using Google Gemini Flash, and verifies every output through deterministic evidence-grounding, format, and arithmetic guardrails with page-level citations and bounding boxes.

## Architecture

```mermaid
flowchart TD
  A["PDF upload (POST /extract)"] --> B["Ingest: PyMuPDF per-page triage"]
  B -->|text page| C1["Column-ordered native text + word boxes"]
  B -->|image page| C2["OpenCV: 0/90/180/270 orientation, border crop, deskew, denoise"]
  C2 --> C3["RapidOCR: text + line boxes"]
  C1 --> D["3-signal page classifier: Gemini (0.60) + keywords (0.25) + Chroma profile (0.15)"]
  C3 --> D
  D --> E["Group consecutive pages into documents"]
  E --> F["RAG: retrieve field definitions from ChromaDB"]
  F --> G["Multimodal LLM extraction: Gemini Flash JSON schema output"]
  G --> H["Guardrails: evidence grounding, label check, validators, arithmetic, bbox"]
  H --> I["Confidence scoring + field status + needs_review flags"]
  I --> J["JSON response with page citations and optional bbox"]
  K[("ChromaDB: field_definitions, doc_type_profiles")] --> F
  K --> D
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for component details, design trade-offs, confidence math, and scaling notes.

## Prerequisites

- **OS:** Windows 10/11 (PowerShell)
- **Python:** 3.10 (tested on Python 3.10.11)
- **System dependencies:** None — PDF rendering, OpenCV preprocessing, RapidOCR, and ChromaDB embeddings are all `pip`-installed (no Tesseract or Poppler required).
- **API key:** A Google AI Studio `GEMINI_API_KEY` (free tier works), or run offline in `MOCK_LLM=true` mode.
- **First online run:** ChromaDB downloads its default local MiniLM ONNX embedding model (~80 MB) once and persists collections under `.chroma/`.

## Setup (Windows PowerShell)

```powershell
python -m venv .venv          # or: py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt   # or: pip install -r requirements.lock.txt for exact pinned versions
Copy-Item .env.example .env
```

Edit `.env` and set your key (never commit `.env`):

```ini
GEMINI_API_KEY=your_google_ai_studio_key_here
GEMINI_MODEL=gemini-2.5-flash
```

## Running the Service & API Examples

Start the FastAPI server:

```powershell
python -m uvicorn app.main:app --reload
```

Open interactive Swagger docs at `http://localhost:8000/docs`, or query from PowerShell using `curl.exe --noproxy "*"` (note: in PowerShell, `curl` is an alias for `Invoke-WebRequest`, so always use `curl.exe`):

```powershell
curl.exe --noproxy "*" "http://localhost:8000/health"
curl.exe --noproxy "*" "http://localhost:8000/schemas"
curl.exe --noproxy "*" -X POST "http://localhost:8000/extract" -F "file=@eval/dataset/pdfs/mixed_noisy_01.pdf"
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
- **Run evaluation** (writes `eval/results/results.json`, `eval/results/errors.csv`, and updates tables in `docs/EVALUATION_REPORT.md`; re-runs are fast and free of API quota thanks to the `.cache/llm` disk cache):
  ```powershell
  python -m eval.run_eval
  ```
- **Regenerate synthetic datasets** (dev set `eval/dataset/` uses `--seed 0`; unseen layouts use `--seed <offset> --out <dir>`):
  ```powershell
  python -m scripts.build_dataset
  ```
- **Run unit & API tests offline (`MOCK_LLM=true`)**:
  ```powershell
  $env:MOCK_LLM="true"
  python -m pytest -m "not slow" -v   # fast subset (excludes OCR/real-PDF tests)
  python -m pytest -v                 # full suite
  ```

### Offline `MOCK_LLM` Mode

Setting `MOCK_LLM=true` switches `app/llm.py` from `GeminiClient` to `MockClient`, which classifies pages using `schemas/*.json` keywords and extracts schema fields via generic regex matching without network calls or an API key. `MockClient` disables disk caching so mock outputs never contaminate `.cache/llm`.

## Evaluation Headline Numbers

Results below are copied directly from `eval/results/results.json` (dev set), `eval/results/holdout_results.json` (hold-out set), and `eval/results/test_final_results.json` (final unseen set). Note: the **dev** and **hold-out** sets were both used during development (Phases 1–8), whereas the **final unseen set** (`eval/test_final/`, `--seed 9000`) was generated and evaluated **once** after all code changes with no tuning afterwards.

| Metric | Dev (`eval/results/results.json`) | Hold-out (`eval/holdout/`) | Final Unseen Set (`eval/test_final/`) |
|---|---|---|---|
| Document-type accuracy | **100.00%** (16/16) | 100.00% (16/16) | **100.00%** (16/16) |
| Page classification accuracy | **100.00%** (20/20) | 100.00% (20/20) | **100.00%** (20/20) |
| Document split accuracy (all / mixed) | **100.00% / 100.00%** (12/12; 2/2) | 100.00% / 100.00% (12/12; 2/2) | **100.00% / 100.00%** (12/12; 2/2) |
| Field accuracy (all slots incl. nulls) | **99.24%** (261/263) | 98.10% (258/263) | **99.62%** (262/263) |
| Field Precision / Recall / F1 | **99.13% / 99.13% / 99.13%** | 97.87% / 97.87% / 97.87% | **99.57% / 99.57% / 99.57%** |
| Abstention accuracy / Hallucination rate | **100.00% / 0.00%** (34/34) | 100.00% / 0.00% (28/28) | **100.00% / 0.00%** (28/28) |
| Line-item row F1 | **100.00%** (76/76) | 97.37% (74/76) | **100.00%** (72/72) |
| Line-item cell accuracy | **100.00%** (477/477) | 99.59% (480/482) | **99.16%** (472/476) |
| Discovery P / R / F1 | **100.00% / 100.00% / 100.00%** (51/51) | 98.04% / 98.04% / 98.04% (50/51) | **100.00% / 100.00% / 100.00%** (51/51) |
| Page-citation accuracy | **100.00%** (227/227) | 100.00% (230/230) | **100.00%** (234/234) |
| `needs_review` precision / recall | **100.00% / 100.00%** | 100.00% / 100.00% | **50.00% / 40.00%** |
| Mean latency (s/doc) | **7.437s** *(warm cache)* | 8.641s *(warm cache)* | **55.854s** *(cold uncached)* |

Full breakdowns, failure modes, and calibration tables live in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md) and [demo/DEMO.md](demo/DEMO.md).

## Project Structure

```text
IntelliDocs/
├── app/                   # FastAPI service, ingest, OpenCV/RapidOCR, Chroma KB, Gemini client, guardrails
├── schemas/               # JSON document schemas (invoice, purchase_order, grn, bill_of_exchange)
├── scripts/               # Dataset generators, stage demos, and scripts/run_demo.py
├── eval/
│   ├── dataset/           # 12 dev PDFs + ground-truth JSONs
│   ├── holdout/           # 12 Layout-C holdout PDFs + ground-truth JSONs (used in Phase 8)
│   ├── test_final/        # 12 final unseen PDFs (--seed 9000, evaluated once)
│   ├── results/           # results.json, errors.csv, frozen baselines, test_final_results.json
│   └── run_eval.py        # End-to-end evaluation harness
├── demo/
│   ├── DEMO.md            # Reproduction guide and 12-PDF summary table
│   └── outputs/           # 12 ExtractionResponse JSON outputs
├── docs/
│   ├── ARCHITECTURE.md    # <=2-page architecture & design decisions note
│   ├── EVALUATION_REPORT.md
│   └── phase_reports/     # Phase-by-phase build reports
├── tests/                 # Offline pytest suite (MOCK_LLM=true)
├── .env.example
├── requirements.txt
└── pytest.ini
```

## Limitations

- **Synthetic evaluation sets:** All three 12-PDF suites were generated via `reportlab` + `faker` + seeded OpenCV scan degradations; real-world documents with handwritten notes, complex merged cells, or dense watermarks will experience higher variance.
- **Ambiguous numeric dates:** Slash/dash dates where both day and month are `<= 12` without currency or unambiguous-date cues (e.g., `07/01/2026`) stay unnormalized (`ambiguous_date` warning + `needs_review=true`) rather than guessing `DD/MM` vs `MM/DD`.
- **Single-column OCR & CPU latency:** RapidOCR preprocessing averages ~11.4s–13.5s per noisy scanned page on CPU; digital pages default to `USE_VISION_FOR_TEXT_PAGES=false` and assume readable native text with at most two-column party blocks.
- **Uncached LLM variance & rate limits:** Determinism checks reflect the warm `.cache/llm` disk cache; live uncached Gemini calls can still vary slightly or hit transient `429`/`503` spikes under free-tier quotas.


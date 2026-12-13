# IntelliDocs Architecture

## 1. Problem & Approach

Business packets often bundle mixed document types (Invoices, Purchase Orders, GRNs, Bills of Exchange) across digital and rotated/noisy scanned pages. IntelliDocs handles this as a staged pipeline: deterministic PDF triage and OpenCV/RapidOCR cleanup first, three-signal classification and page grouping second, ChromaDB schema RAG + Gemini Flash structured extraction third, and deterministic grounding/validation guardrails last.

```mermaid
flowchart TD
  A["PDF Upload (POST /extract)"] --> B["Ingest: PyMuPDF Triage (app/ingest.py)"]
  B -->|text page| C1["Column-Ordered Native Text + Word Boxes"]
  B -->|image page| C2["OpenCV: 0/90/180/270 Orientation, Border Crop, Deskew, Denoise"]
  C2 --> C3["RapidOCR: Ordered Text + Line Boxes"]
  C1 --> D["Classify Pages: Gemini (0.60) + Keywords (0.25) + Chroma (0.15)"]
  C3 --> D
  D --> E["Group Consecutive Pages into Documents"]
  E --> F["RAG: Retrieve Schema Fields from ChromaDB (app/kb.py)"]
  F --> G["Extract: Gemini Flash List Schema (app/extract.py)"]
  G --> H["Guardrails: Grounding, Label Check, Validators, Arithmetic, Bbox"]
  H --> I["Confidence Formula + Field Status + needs_review"]
  I --> J["ExtractionResponse JSON with Citations"]
  K[("ChromaDB: field_definitions & doc_type_profiles")] --> F
  K --> D
```

## 2. Components

| Stage | Module(s) | Responsibility & Implementation |
|---|---|---|
| API & Orchestration | `app/main.py`, `app/pipeline.py` | FastAPI lifespan KB init, `/health`, `/schemas`, `/kb/reindex`, `/extract` with `request_id` and stage `Timer` metrics. |
| Ingest & Triage | `app/ingest.py` | Validates `%PDF`, size (`<= 20 MB`), pages (`<= 30`). Pages with `>= 50` chars and `>= 0.5` alnum share use `text` mode + column-aware line ordering; others enter `image` mode. |
| Image Preprocessing | `app/preprocess.py` | `200 DPI` render -> `0/90/180/270` orientation (with `0°` fast-path) -> `<=25%` scanner border crop -> `±15°` deskew (`>=0.3°`) -> color-preserving denoise + CLAHE -> `2000 px` cap -> RapidOCR. |
| Schema KB (RAG) | `app/kb.py`, `schemas/*.json` | Persistent ChromaDB (`field_definitions`, `doc_type_profiles`, cosine space) using local MiniLM ONNX embeddings. Retrieval filters by `doc_type` and always includes `required` fields. |
| Classification & Split | `app/classify.py` | Single multimodal call (`CLASSIFY_DPI=100`) combined with weighted schema keywords and Chroma profile similarity; `< 0.40` -> `unknown`. Splits whenever type changes or `starts_new_document=true`. |
| LLM Extraction | `app/llm.py`, `app/extract.py`, `app/prompts.py` | `GeminiClient` (`google-genai`, `temperature=0`, capped backoff on 429/5xx, `diskcache` SHA-256 cache, 2 JSON repair retries, 1 empty-cell retry), optional `GroqClient` (`LLM_PROVIDER=groq`, strict `json_schema` over `httpx` + OCR-only scan fallback with warning; **implemented and smoke-tested, not evaluated; accuracy is not claimed**), + `MockClient`; chunks by `MAX_PAGES_PER_LLM_CALL=6`. |
| Guardrails & Confidence | `app/guardrails.py`, `app/confidence.py`, `app/utils.py` | Fuzzy evidence/value grounding, label consistency, date/amount/currency/regex normalization, cross-field arithmetic, prompt-injection stripping, `bbox` lookup, confidence & `needs_review`. |
| Web UI *(Phase 12)* | `frontend/` (React + Vite) | Single-page drag-and-drop PDF upload, Vite dev proxy (`/extract`, `/health` -> `127.0.0.1:8000`), elapsed timer, 6-minute timeout, error display (`request_id`), colour-coded field/discovered/line-item tables, evidence column, validation summary, and JSON export. |

## 3. Key Design Decisions & Trade-offs

- **Direct `google-genai` SDK & ChromaDB instead of LangChain:** Calling Gemini's native structured output (`response_schema`) and ChromaDB directly eliminates wrapper indirection, simplifies prompt/image byte inspection in `debug=true`, and makes SHA-256 caching and JSON/empty-cell repair deterministic. Trade-off: adding a new provider requires implementing `LLMClient._call_uncached` directly.
- **Local ChromaDB MiniLM embeddings:** Zero embedding API cost, offline repeatability after the initial ~80 MB ONNX download, and idempotent upsert IDs (`{doc_type}:{section}:{name}`). Trade-off: first cold start needs network access to fetch the ONNX weights.
- **Evidence grounding as the primary hallucination defense:** Asking Gemini for an `evidence` snippet (`<= 120` chars) and checking `value_score >= GROUNDING_MIN_VALUE_SCORE` (`0.70`) against page text catches fabricated numbers deterministically without a second LLM call. Trade-off: genuine values severely mangled by OCR can be rejected if look-alike/fuzzy matching falls below `0.70`.
- **List-based LLM output schema (`LLMExtraction`):** Gemini structured output handles `List[LLMField]` and `List[LLMLineItem]` (`List[LLMCell]`) reliably, whereas free-form `dict` schemas fail or drop optional keys. Extraction merges lists into canonical dicts (`missing` placeholders for absent fields).
- **OCR text for grounding while Vision reads scanned images:** On `image` pages, Gemini receives both the cleaned PNG and the RapidOCR text labelled `(noisy OCR hint)`. Vision resolves visually degraded glyphs and table boundaries, while RapidOCR text + `WordBox` spans ground the extraction and locate `bbox` coordinates.
- **Column-aware PyMuPDF text ordering over `USE_VISION_FOR_TEXT_PAGES=true`:** `_extract_column_ordered_text` uses line bounding boxes to emit side-by-side left/right party blocks vertically rather than interleaved row-by-row. This eliminated all 2-column buyer/supplier swaps at ~1 ms CPU cost vs extra image tokens and API latency.
- **Three-signal classification (`0.60*llm + 0.25*keyword + 0.15*embedding`):** Combines global multi-page layout reasoning (continuation detection) with deterministic domain keywords and semantic profile similarity so weak single-signal votes on continuation pages do not mis-split packets.

## 4. Confidence Formula & Status Assignment

Per field (`app/confidence.py`):

$$\text{confidence} = \text{clamp}_{[0,1]}\!\left(0.40 \cdot c_{\text{llm}} + 0.40 \cdot g + 0.20 \cdot v_{\text{fmt}} - 0.15 \cdot \mathbb{I}_{\text{arith}} - 0.30 \cdot \mathbb{I}_{\text{label}} - 0.08 \cdot \mathbb{I}_{\text{amb\_date}}\right)$$

where $g = 0.5\,\text{evidence\_score} + 0.5\,\text{value\_score}$ (or $0.8\,\text{value\_score}$ if evidence is absent) and $v_{\text{fmt}} = 1.0$ if `format_valid` is `True`/`None` else `0.4`. Statuses: `rejected_ungrounded` (`value_score < 0.70`, value nulled), `missing` (`value` null), `ok` (`confidence >= 0.80` and `label_consistent` not `False`), else `low_confidence`. Document `needs_review=true` if `document_type == "unknown"`, `type_confidence < 0.6`, any required/low-confidence/rejected field exists, any arithmetic check fails (or line items are missing for one), or `ambiguous_date` / `line_items_rows_without_cells` / duplicate citation triggers fire.

## 5. Production Scaling Notes & Known Limitations

- **Scaling:** Move `run_pipeline` behind an async task queue (Celery/ARQ) with object-store PDF keys; batch multi-PDF backfills via Gemini Batch API; replace local `diskcache`/Chroma files with Redis + managed vector/Postgres stores; build a human-review UI prioritizing `needs_review=true` docs with `bbox` overlays; version `schemas/*.json` (`schema_version` in responses); and redact/encrypt PII (`vendor_tax_id`, `bank_details`, addresses) before writing logs or LLM caches.
- **Limitations:** Digital text pages assume <=2-column blocks and `USE_VISION_FOR_TEXT_PAGES=false`; CPU RapidOCR dominates noisy-page latency (~11.4s–13.5s/page); numeric dates with both parts `<= 12` and no currency/calendar hint stay unnormalized (`ambiguous_date`); synthetic evaluation sets under-represent handwritten annotations and merged cells.

## 6. Deviations from the Plan

1. **RapidOCR orientation voting (`use_cls=False`, horizontal boxes) & `0°` fast-path:** `use_cls=True` flipped upside-down lines internally, hiding 180° rotations; disabling `use_cls` during voting and adding a `0°` fast-path (`>= 8` lines, `>= 80%` horizontal, `mean_conf >= 0.88`) restored accuracy and cut noisy OCR time.
2. **Border crop before deskew:** Cropping scanner frames before small-angle deskew keeps borders axis-aligned and avoids dark replicated edge wedges.
3. **Chroma ID includes section (`{doc_type}:{section}:{name}`):** Prevents ID collision on `grn.json`, which defines `remarks` in both `header` and `line_item`.
4. **`MockClient` bypasses disk cache & FastAPI `lifespan`:** Prevents mock runs from polluting `.cache/llm`; replaced deprecated `@app.on_event("startup")` with `lifespan`.
5. **Phase 8 hardening additions:** Added column-aware PyMuPDF ordering (`app/ingest.py`), empty-cell line-item repair retry (`app/extract.py`), deterministic label-consistency & duplicate-citation checks (`app/guardrails.py`, `app/confidence.py`), and `ambiguous_date` preservation over forced `DD/MM` guessing.
6. **Phase 12–13 optional extensions:** Implemented the Phase 12 single-page React + Vite UI (`frontend/`) using the Vite dev proxy rather than backend CORS middleware (showing quoted `evidence` strings rather than raw-PDF `bbox` overlays), and added the Phase 13 `GroqClient` fallback (`LLM_PROVIDER=groq`, **implemented and smoke-tested, not evaluated; accuracy is not claimed**) reusing the `LLMClient` cache, backoff, repair, and key-redaction path via `httpx`.


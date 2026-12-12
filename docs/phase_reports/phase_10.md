# Phase 10 — Tests, Chroma Hardening & Clean-Clone Verification — Report

## 1. What was built

- **Item 0 — Root-cause ChromaDB hardening & session KB fixture ([`app/kb.py`](../../app/kb.py), [`tests/conftest.py`](../../tests/conftest.py), [`tests/test_kb.py`](../../tests/test_kb.py)):** Added `_ensure_collection_ready`, `_rebuild_from_schemas`, and `_query_with_recovery` in `SchemaKB` so `retrieve_fields`, `search_fields`, and `query_doc_type_profiles` reload empty collections from `schemas/*.json` and rebuild once (never looping more than once, logging a warning) on Chroma `InternalError` (`Error creating hnsw segment reader: Nothing found on disk`). Replaced per-test Chroma directories with a single session-scoped `session_kb` / `session_chroma_dir` fixture in `tests/conftest.py` (never touching `.chroma/`), and added `test_kb_recovers_from_empty_collection_and_hnsw_segment_error`.
- **Item 1 — Test hygiene (`@pytest.mark.slow`) ([`pytest.ini`](../../pytest.ini), [`tests/test_preprocess.py`](../../tests/test_preprocess.py), [`tests/test_ingest.py`](../../tests/test_ingest.py)):** Registered the `slow` marker in `pytest.ini` and tagged the 3 OCR/real-PDF heavy tests (`test_orientation_and_skew_correction_on_synthetic_image`, `test_noisy_rotated_samples_are_corrected`, `test_ingest_text_and_image_pages`) so `pytest -m "not slow"` runs a fast 43-test subset.
- **Item 2 — Extended doc-sync test ([`tests/test_eval.py`](../../tests/test_eval.py)):** Extended `test_docs_headline_numbers_match_results_json` to verify **all three** datasets (`eval/results/results.json`, `eval/results/holdout_results.json`, `eval/results/test_final_results.json`), including `needs_review` precision and recall, in both [`README.md`](../../README.md) and [`docs/EVALUATION_REPORT.md`](../EVALUATION_REPORT.md).
- **Item 3 — Dependency freeze ([`requirements.lock.txt`](../../requirements.lock.txt)):** Audited all third-party imports across `app/`, `scripts/`, `eval/`, and `tests/`, confirmed [`requirements.txt`](../../requirements.txt) is complete, and froze all 119 working packages into `requirements.lock.txt`.
- **Item 4 — Clean-clone verification ([`README.md`](../../README.md)):** Cloned `Phase-10` into `..\IntelliDocs_clean`, built a fresh Python 3.10.11 venv from `requirements.txt`, copied `.env` without printing it, verified `GET /health`, a live `POST /extract` on `mixed_noisy_01.pdf` (`curl.exe --noproxy "*"`), and `pytest -m "not slow"`, updated `README.md` with `py -3.10`, `requirements.lock.txt`, and `-m "not slow"` notes, and deleted `..\IntelliDocs_clean`.
- **Item 5 — Real-document smoke script ([`scripts/smoke_real.py`](../../scripts/smoke_real.py), [`.gitignore`](../../.gitignore)):** Added `smoke_real.py` to run any PDFs in a local folder (default `eval/real/`, added to `.gitignore`) through the pipeline without ground truth, printing detected types, populated fields, and review flags.

## 2. Why it exists

- **Eliminate Windows ChromaDB test flakiness:** Creating ~18 temporary Chroma databases per test run while calling `SharedSystemClient.clear_system_cache()` between every test triggered intermittent `Error creating hnsw segment reader: Nothing found on disk` errors and wasted ~31s+ rebuilding embeddings. Sharing one session-scoped temporary KB plus single-retry recovery makes tests both fast and reliable.
- **Reproducibility for collaborators (Deliverable D1):** A clean-clone check on Windows + Python 3.10 proves anyone cloning the repository can follow [`README.md`](../../README.md) from zero and extract real documents without undocumented steps.

## 3. How it works

1. **KB recovery flow (`_query_with_recovery`):** Before any query, `_ensure_collection_ready` verifies schemas are loaded and `count() > 0`. If `col.query(...)` raises `chromadb.errors.InternalError` / `NotFoundError` (or an `hnsw`/`nothing found on disk` message), `_query_with_recovery` logs a warning, calls `_rebuild_from_schemas()` (drops stale collections, clears `SharedSystemClient`, runs `reindex()` from `schemas/*.json`), and executes the query **once** more. If that second attempt still fails, the exception propagates (no infinite retry loop).
2. **Session-scoped isolation:** `tests/conftest.py` sets `CHROMA_DIR` to `tmp_path_factory.mktemp("session_chroma")` for the full pytest session and provides `session_kb`, ensuring the project's `.chroma/` directory is never modified.
3. **Real-PDF smoke test (`scripts/smoke_real.py`):** Iterates sorted `*.pdf` files in `eval/real/` (or a CLI path), calls `run_pipeline(..., debug=False)`, and prints document types, `needs_review`, `missing_required_fields`, `low_confidence_fields`, `rejected_fields`, populated schema/discovered fields, and line-item counts.

## 4. Evidence it works

- **Item 0 — 3 consecutive full `pytest` runs (`MOCK_LLM=true`) & `.chroma` unchanged:**
  ```text
  === RUN 1 ===
  46 passed, 1 warning in 124.20s (0:02:04)
  === RUN 2 ===
  46 passed, 1 warning in 124.86s (0:02:04)
  === RUN 3 ===
  46 passed, 1 warning in 124.33s (0:02:04)
  chroma unchanged: True
  ```
- **Item 1 — Fast subset vs full suite (`MOCK_LLM=true`):**
  ```text
  === FAST SUBSET (-m 'not slow') ===
  43 passed, 3 deselected, 1 warning in 45.46s
  === FULL SUITE ===
  46 passed, 1 warning in 136.23s (0:02:16)
  ```
- **Item 2 — Extended doc-sync test (`tests/test_eval.py`):**
  ```text
  4 passed in 8.19s
  ```
- **Item 3 — Dependency freeze:** `requirements.lock.txt` contains `119` pinned packages from `.venv`.
- **Item 4 — Clean-clone commands and real output (`..\IntelliDocs_clean`, then deleted):**
  ```powershell
  git clone --branch Phase-10 D:\Project\IntelliDocs ..\IntelliDocs_clean
  Set-Location ..\IntelliDocs_clean
  py -3.10 -m venv .venv
  .\.venv\Scripts\python.exe -m pip install --upgrade pip
  .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  Copy-Item D:\Project\IntelliDocs\.env D:\Project\IntelliDocs_clean\.env
  # Start uvicorn: .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  curl.exe --noproxy "*" -sS "http://127.0.0.1:8000/health"
  curl.exe --noproxy "*" -sS -w "`nHTTP_STATUS:%{http_code}`n" -X POST "http://127.0.0.1:8000/extract" -F "file=@eval/dataset/pdfs/mixed_noisy_01.pdf"
  $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -m "not slow" -q
  ```
  Real outputs observed:
  ```text
  === GET /health ===
  {"status":"ok","llm_provider":"gemini","model":"gemini-2.5-flash","mock_llm":false,"kb_loaded":true,"kb_doc_types":["bill_of_exchange","grn","invoice","purchase_order"]}
  === POST /extract (mixed_noisy_01.pdf) ===
  {"request_id":"efb15b1cf8b4","filename":"mixed_noisy_01.pdf","num_pages":5,"processing_ms":546921,...}
  HTTP_STATUS:200
  === FAST TEST SUBSET (-m 'not slow') ===
  43 passed, 3 deselected, 1 warning in 116.83s (0:01:56)
  ```
  Clean clone deleted afterwards (`Test-Path ..\IntelliDocs_clean` -> `False`).
- **Item 5 — `scripts/smoke_real.py` & `.gitignore` check:**
  ```text
  Folder not found: eval\real (place real PDFs in eval\real and re-run).
  === inv_clean_01.pdf (1 page(s), 3806 ms) [p1:text(rot=0)] ===
    Doc #0: type=invoice (conf=0.89, pages=[1]) | needs_review=False
      Review flags -> missing_required=[], low_confidence=[], rejected=[]
      Schema fields (16/19 populated): ...
      Discovered fields (4): ...
      Line items: 4 row(s)
  .gitignore:21:eval/real/	eval/real/dummy.pdf
  ```

## 5. Decisions, trade-offs and deviations

- **Session-scoped `session_kb` over function-scoped `tmp_path` Chroma DBs:** Eliminated repeated MiniLM ONNX collection builds and mid-suite `SharedSystemClient.clear_system_cache()` calls; tests that intentionally mutate or corrupt Chroma (`test_reindex_is_idempotent`, `test_kb_recovers_from_empty_collection_and_hnsw_segment_error`) still receive their own isolated `tmp_path`.
- **Tagged only the 3 heavy OCR/real-PDF tests as `slow`:** Keeps all 43 logic, API, grounding, confidence, doc-sync, and KB-recovery tests in the fast `-m "not slow"` loop (~45s vs ~136s full).
- **Updated `README.md` during clean-clone verification:** Added `py -3.10 -m venv .venv`, `requirements.lock.txt`, and `pytest -m "not slow"` examples so Windows users with multiple Python versions or tight iteration loops have exact instructions.

## 6. Known limitations

- **Cold first-run latency in clean environments:** In `..\IntelliDocs_clean`, the first uncached `POST /extract` on 5-page `mixed_noisy_01.pdf` took `546.9s` (`467.5s` RapidOCR preprocessing + `78.3s` live Gemini calls), and the first `pytest` run took `116.8s` while downloading/warming Chroma's MiniLM ONNX model.
- **`eval/real/` is local-only:** Real documents placed in `eval/real/` are git-ignored for privacy and cannot be verified in CI.

## 7. Owner review checklist

1. Confirm all baselines and `*_results.json` files are untouched:
   ```powershell
   git diff eval/results/ docs/baseline_summary.md
   ```
   (Expected: empty output.)
2. Run the fast test subset and full offline suite:
   ```powershell
   $env:MOCK_LLM="true"
   .\.venv\Scripts\python.exe -m pytest -m "not slow" -v
   .\.venv\Scripts\python.exe -m pytest -v
   ```
   (Expected: `43 passed, 3 deselected` then `46 passed`.)
3. Optionally place private real PDFs in `eval/real/` and run:
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.smoke_real
   ```

## 8. Questions you should now be able to answer

1. **Why did ChromaDB intermittently fail in tests, and how does `SchemaKB` recover?**
   Creating/tearing down ~18 temporary Chroma stores per run with global `SharedSystemClient.clear_system_cache()` risked stale/missing HNSW segment readers (`InternalError`). `SchemaKB` now verifies non-empty collections before querying and catches HNSW segment errors to rebuild once from `schemas/*.json`, while tests share one session-scoped temporary KB.
2. **Why do we separate `pytest -m "not slow"` from the full `pytest` run?**
   Three OCR/real-PDF tests take ~87s of CPU time; marking them `slow` gives a ~45s fast feedback loop during edits while keeping full OCR coverage in the complete suite.
3. **What is the difference between `requirements.txt` and `requirements.lock.txt`?**
   `requirements.txt` lists direct top-level dependencies so `pip` can resolve compatible updates, whereas `requirements.lock.txt` (`pip freeze`) pins all 119 exact transitive versions for reproducible builds.
4. **Why is `eval/real/` listed in `.gitignore`?**
   So real business PDFs used for local smoke tests (`scripts/smoke_real.py`) are never accidentally committed to a public repository.

## 9. Glossary (new terms in this phase)

- **Session-scoped fixture:** A `pytest` setup object created once at the start of a test run and shared across all tests in that session.
- **Pytest marker (`@pytest.mark.slow`):** A tag attached to slow tests (registered in `pytest.ini`) so developers can filter them out with `-m "not slow"`.
- **Dependency lock file (`requirements.lock.txt`):** A frozen snapshot of every installed package and exact version from `pip freeze`.
- **Clean-clone verification:** Testing a fresh `git clone` in a brand-new folder and virtual environment using only the `README.md` steps.

## 10. Next phase preview

**Phase 11 — Final polish & viva notes:** Dead-code audit, complete the Section 15 acceptance checklist with concrete evidence, compile `docs/VIVA_NOTES.md` (60-second pitch, one-page architecture summary, glossary, and interview Q&A), and create final release tag `v1.0`.

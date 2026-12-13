# Phase 11 — Real-Doc Fixes, Latency Guards, Final Checklist & Viva Notes — Report

## 1. What was built

- **Part 1.1 — Table-column ordering restriction, prompt & row guardrails ([`app/ingest.py`](../../app/ingest.py), [`app/config.py`](../../app/config.py), [`app/prompts.py`](../../app/prompts.py), [`app/models.py`](../../app/models.py), [`app/guardrails.py`](../../app/guardrails.py), [`app/confidence.py`](../../app/confidence.py), [`eval/run_eval.py`](../../eval/run_eval.py), [`scripts/build_multiline.py`](../../scripts/build_multiline.py)):**
  - Restricted `_extract_column_ordered_text` strictly to header/party blocks (stopping column splitting at lines with `>= 3` table-header keywords, multi-column horizontal baseline rows, and numeric/currency columns) and added `COLUMN_ORDERING=true|false`.
  - Updated `EXTRACTION_SYSTEM_PROMPT` Rule 8 to extract multi-line rows verbatim as consecutive lines, map canonical `[line_item]` column names, and distinguish unit price vs line amount via `qty * unit_price = amount` without inventing values.
  - Added `ExtractedLineItem.checks`, `_is_evidence_contiguous`, `_locate_value_y_ranges`, and `_check_line_item_rows_alignment` (`row_cell_misaligned`, `line_item_row_inconsistent: N rows`, `-0.25` row confidence, `needs_review=True`).
  - Built 6-PDF synthetic suite [`eval/multiline/`](../../eval/multiline/) (`--seed 7000`, two-line items + right-aligned amounts, clean + noisy) and measured before/after (`eval/results/multiline_before.json` -> `eval/results/multiline_after.json`).
- **Part 1.2 — `duplicate_citation` false-alarm fix ([`app/confidence.py`](../../app/confidence.py), [`tests/test_confidence.py`](../../tests/test_confidence.py)):** Restricted `find_duplicate_evidence_or_bbox_pairs` to same-kind fields (party names or party addresses) so sharing one total-due span across `amount_due` and `currency` (or sharing a header date line) does not trigger spurious `duplicate_citation` flags.
- **Part 1.3 — Ambiguous currency deferral ([`app/utils.py`](../../app/utils.py), [`app/guardrails.py`](../../app/guardrails.py), [`tests/test_guardrails.py`](../../tests/test_guardrails.py)):** Added `normalize_currency_with_ambiguity` so bare `"$"`, `"kr"`, and `"¥"` keep their printed value, leave `normalized_value=None`, keep `format_valid=True`, and emit `"ambiguous_currency_symbol"` unless an explicit ISO code, country, or tax context resolves a unique currency.
- **Part 1.4 — `smoke_real.py --items N` ([`scripts/smoke_real.py`](../../scripts/smoke_real.py)):** Added `--items N` CLI flag to display the first `N` line items' cells and validation/arithmetic check results per document.
- **Part 2 — Latency investigation & guards ([`app/config.py`](../../app/config.py), [`app/utils.py`](../../app/utils.py), [`app/llm.py`](../../app/llm.py), [`app/ingest.py`](../../app/ingest.py), [`app/pipeline.py`](../../app/pipeline.py), [`app/main.py`](../../app/main.py), [`README.md`](../../README.md)):** Measured two consecutive uncached (`CACHE_ENABLED=false`) `POST /extract` runs on `mixed_noisy_01.pdf`; replaced silent retries with capped exponential backoff (`MAX_RETRY_BACKOFF_S=60`, INFO logs) and added `REQUEST_TIMEOUT_S=300` returning HTTP `504` with `request_id`; added `"Expected processing time"` with `--max-time` CLI example to `README.md`.
- **Part 3 — Section 15 final checklist audit ([`docs/FINAL_CHECKLIST.md`](../FINAL_CHECKLIST.md)):** Audited all 21 Section 15 requirements honestly with `done` / `partly` statuses and concrete file/command evidence.
- **Part 4 — Repo hygiene & doc updates:** Verified `0` private/generated files tracked (`eval/real/`, `.env`, `.cache/`, `.chroma/`, `debug_out/`, `extract_debug.json`), re-evaluated dev/hold-out/`eval/multiline2`, and updated [`README.md`](../../README.md), [`docs/EVALUATION_REPORT.md`](../EVALUATION_REPORT.md), [`docs/FINAL_CHECKLIST.md`](../FINAL_CHECKLIST.md), [`docs/VIVA_NOTES.md`](../VIVA_NOTES.md), and [`tests/test_eval.py`](../../tests/test_eval.py).
- **Part 5 — Interview notes ([`docs/VIVA_NOTES.md`](../VIVA_NOTES.md)):** Compiled 60-second pitch, 5-minute pipeline walkthrough, complete glossary, per-phase Q&A (`Phase 0`–`11`), metrics cheat sheet, design trade-offs, next steps, tricky interview Q&A, and honest real-document test reporting.
- **Changes A–E — Post-review hardening:**
  - **A (`scripts/build_multiline2.py`, `eval/multiline2/`, `tests/test_ingest.py`):** Built a 6-PDF faithful regression suite (`--seed 8000`) with numbered 2-line items, right-aligned `Amount [EUR]`, and cross-page split items that genuinely failed on pre-Phase-11 commit `d81c3c3` (`Line-Item F1 70.77%`, `Cell Acc 73.48%`).
  - **B (`app/prompts.py`, `app/extract.py`, `app/guardrails.py`):** Added a generic 2-line worked example in Rule 8, `_consolidate_fragmented_rows` (including cross-page continuation merging without merging distinct descriptions), and `line_items_fragmented: N rows` guardrail.
  - **C (Regression audit & recovery):** Audited and fixed the 6 mismatched `mixed_noisy_01.pdf` dev `invoice` cells (`天...` / `9->6`), `boe_noisy_01.pdf` `place_of_payment` (`LakeSteven`), and false `needs_review` triggers (restoring dev & hold-out to `>=` Phase 9 numbers).
  - **D (`app/guardrails.py`, `tests/test_guardrails.py`):** Added line-by-line + token-presence-share scoring for multi-line values (`_multiline_text_grounding_score`), fixing false `rejected_ungrounded` on wrapped/non-contiguous addresses while still rejecting tampered/fabricated text.
  - **E (`app/config.py`, `.env.example`, `app/preprocess.py`, `app/kb.py`, `app/main.py`, `tests/test_kb.py`):** Added `WARMUP_ON_STARTUP=true` lifespan preloading (`3,477 ms`), measured cold first request (`84,565.9 ms`, `0` retries), retained `REQUEST_TIMEOUT_S=300`, and reworded earlier clean-clone retry speculation as an unverified hypothesis.

## 2. Why it exists

Smoke testing three public digital invoices in `eval/real/` uncovered real-world regressions that synthetic single-line tables and explicit `Currency: USD` labels had masked: column-aware text ordering breaking two-line tables with right-aligned amounts, `duplicate_citation` false-flagging `amount_due`+`currency`, bare `"$"` over-normalizing to `USD`, and clean-clone uncached latency reaching ~9 minutes without bounded retry backoff or request timeout guards.

## 3. How it works

1. **Header-only column ordering (`app/ingest.py`):** `_extract_column_ordered_text` breaks out of vertical column grouping as soon as it encounters a line with `>= 3` table-header words (`_looks_like_table_header`) or a row spanning `>= 3` horizontally separated segments across the page (`_row_has_multi_col_baseline`), and refuses to treat numeric/currency-dominated vertical blocks (`>= 50%`) as independent text columns.
2. **Line-item row alignment (`app/guardrails.py`):** Checks contiguous page-text coverage (`_is_evidence_contiguous`, with whitespace-stripped alignment fallback on `image` pages) and verifies every non-description cell (`>= 2` chars, ignoring header matches strictly above the first row band) lies within the vertical y-band from its own row's description anchor to the next row's anchor.
3. **Latency guards (`app/llm.py`, `app/utils.py`, `app/pipeline.py`, `app/main.py`):** `GeminiClient._invoke_with_backoff` logs every retry sleep at `INFO` and stops if cumulative backoff reaches `MAX_RETRY_BACKOFF_S` (`60s`). `run_pipeline` and `ingest_pdf` check `check_deadline` against `REQUEST_TIMEOUT_S` (`300s`), returning HTTP `504` with `request_id`.

## 4. Evidence it works

- **Evaluation comparison across datasets (`MOCK_LLM=false`, warm cache on dev/hold-out/multiline2; frozen Phase 9 cold run on `eval/test_final/`):**
  - **Dev (`eval/results/results.json`):** Doc Type `100.00% (16/16)`, Split `100.00%`, Field Acc `99.24% (261/263)`, Field F1 `99.13%`, Abstention `100.00%` / Hallucination `0.00%`, Line-Item Row F1 `100.00% (76/76)`, Cell Acc `100.00% (477/477)`, Discovery F1 `100.00% (51/51)`, Page Cite `100.00% (227/227)`, `needs_review` P/R `100.00% / 100.00% (flagged=2, err=2)`, `0` buyer/supplier swaps, Mean `7.278s/doc`.
  - **Hold-out (`eval/results/holdout_phase11.json`):** Doc Type `100.00% (16/16)`, Split `100.00%`, Field Acc `98.10% (258/263)`, Field F1 `97.87%`, Abstention `100.00%` / Hallucination `0.00%`, Line-Item Row F1 `97.99% (73/76, fp=0)`, Cell Acc `100.00% (470/470)`, Discovery F1 `100.00% (51/51)`, Page Cite `100.00% (230/230)`, `needs_review` P/R `100.00% / 100.00% (flagged=5, err=5)`, `0` buyer/supplier swaps, Mean `8.429s/doc`.
  - **Faithful Multiline2 Before -> After (`eval/multiline2/`, `--seed 8000`):** Field Acc `95.61% -> 98.25%` (`F1 96.73% -> 97.44%`), Abstention `97.22% -> 100.00%` (`Halluc 2.78% -> 0.00%`), Line-Item Row F1 **`70.77% -> 100.00%`** (`46/56 -> 56/56`, `fp 28 -> 0`), Cell Acc **`73.48% -> 100.00%`** (`169/230 -> 280/280`), Rejected `3 -> 0`, `0` swaps.
  - **Final Unseen (`eval/results/test_final_results.json`, frozen Phase 9 run measured before Phase 11 fixes):** Doc Type `100.00%`, Field Acc `99.62% (262/263)`, F1 `99.57%`, Line-Item F1 `100.00%`, Cell Acc `99.16%`, `needs_review` P/R `50.00% / 40.00%`, Mean `55.854s/doc`.
  - **Final Unseen After Phase 11 ([`eval/results/test_final2_results.json`](../../eval/results/test_final2_results.json), `--seed 11000`, Layout C + 2-line `Amount [EUR]` + cross-page splits, evaluated ONCE on frozen code with cold cache):** Doc Type `100.00% (16/16)`, Page Class `100.00% (22/22)`, Split `100.00% / 100.00% (12/12; 2/2)`, Field Acc `97.72% (257/263)`, Field P/R/F1 `97.42% / 97.42% / 97.42%`, Abstention `100.00%` / Hallucination `0.00% (30/30)`, Line-Item Row F1 **`100.00%` (`85/85`)**, Cell Acc **`100.00%` (`537/537`)**, Discovery F1 `100.00% (45/45)`, Page Cite `100.00% (227/227)`, Wrong w/ `ok` `6/233`, `needs_review` P/R `75.00% / 75.00% (flagged=4, err=4)`, Mean `30.876s/doc`.
- **Uncached latency & startup warm-up on `eval/dataset/pdfs/mixed_noisy_01.pdf` (`CACHE_ENABLED=false`):**
  - Run 1: `processing_ms=97832` (`ingest=6`, `preprocess=58876`, `classify=8313`, `extract=30527`, `guardrails=106`), `4` Gemini calls (`200 OK`), `0` 503/429 retries, `0.0s` backoff.
  - Run 2: `processing_ms=86428` (`ingest=6`, `preprocess=40550`, `classify=9402`, `extract=36365`, `guardrails=103`), `4` Gemini calls (`200 OK`), `0` retries (`-11,404 ms` from warm in-memory RapidOCR/MiniLM models).
  - Step E Startup warm-up + cold first request (`WARMUP_ON_STARTUP=true`): `Startup warm-up` `3,477 ms` (`3,503.2 ms` lifespan), immediate cold `POST /extract` `84,565.9 ms` (`processing_ms=84406`, `preprocess=55929`, `classify=5974`, `extract=22265`, `guardrails=110`, `0` retries).
- **Real-doc verification (`scripts.smoke_real --items 3` on 3 public digital sample invoices):** Public sample invoice with two-line item rows consolidated `42 -> 21` contiguous/aligned rows (flagging row 2's arithmetic discrepancy via `row_qty_times_unit_price`); public sample invoice with a 28-line table spanning two pages extracted `28` rows passing all 3 arithmetic checks (with `amount_due` left empty even though a `'TOTAL DUE'` line was printed: a missed field, not a wrong value); public sample invoice with a watermark restored `vendor_address` (`0.58 rejected -> 0.88 ok`), cleared false `duplicate_citation`, deferred `"$"` (`ambiguous_currency_symbol`), `needs_review=False`.
- **Full pytest suite (`MOCK_LLM=true`):** Executed after final Step F doc updates (see final session verification output).

## 5. Decisions, trade-offs and deviations

- **Saved Phase 11 hold-out metrics to `eval/results/holdout_phase11.json`:** Kept `eval/results/holdout_results.json`, `baseline_results.json`, `holdout_baseline.json`, and `test_final_results.json` byte-untouched as historical snapshots, updating `test_docs_headline_numbers_match_results_json` to validate against `holdout_phase11.json` alongside `results.json` and `test_final_results.json`.
- **Did not tune on `eval/real/`:** The public sample invoice with two-line item rows now consolidates cleanly from `42` alternating split lines to `21` exact items via generic rule-based prompting and complementary-row merging verified on `eval/multiline2/`.

## 6. Known limitations

- No real-world scanned PDF has been tested (only 3 public digital sample invoices checked by eye).
- Classification ensemble scores `0.64–0.65` on the two clean multi-row real digital invoices (`0.65` on the two-line invoice, `0.64` on the 28-line two-page invoice; `0.89` on the watermarked invoice) lacking synthetic keywords/profiles, and `eval/test_final/` numbers predate Phase 11 fixes.
- On `ml2_inv_clean_01.pdf` in `eval/multiline2/`, wrapped long Faker address lines visually approached the 2-column midpoint and interleaved `'Kimberlyberg 86845'` into `buyer_address`, leaving `needs_review` P/R at `0.00% / 0.00%` on `eval/multiline2/`.

## 7. Owner review checklist

1. Verify historical snapshots are completely untouched:
   ```powershell
   git diff eval/results/baseline_results.json docs/baseline_summary.md eval/results/holdout_baseline.json eval/results/holdout_results.json eval/results/test_final_results.json
   ```
2. Read [`docs/VIVA_NOTES.md`](../VIVA_NOTES.md), [`docs/FINAL_CHECKLIST.md`](../FINAL_CHECKLIST.md), [`docs/EVALUATION_REPORT.md`](../EVALUATION_REPORT.md), and [`README.md`](../../README.md).
3. Run the offline test suite and smoke-test `eval/real/`:
   ```powershell
   $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
   $env:MOCK_LLM="false"; .\.venv\Scripts\python.exe -m scripts.smoke_real --items 3
   ```

## 8. Questions you should now be able to answer

1. **Why did column-aware text ordering break a real multi-line invoice table, and how did Phase 11 fix it?**
   Horizontal gap grouping treated right-aligned amount tokens inside a table as a standalone column; halting column grouping at table headers/multi-column baselines/numeric columns plus checking line-item evidence contiguity and row vertical bands fixed it cleanly.
2. **Why keep `"$"` unnormalized unless ISO/country/tax cues exist?**
   `"$"`, `"kr"`, and `"¥"` are shared across multiple countries (`USD`/`CAD`/`AUD`/`SGD`, `SEK`/`NOK`/`DKK`, `JPY`/`CNY`), so silently assuming `USD` mislabels non-US invoices (such as a watermarked public sample invoice carrying non-US location cues).

## 9. Glossary (new terms in this phase)

- **Evidence contiguity:** Verifying a line item's evidence quote lies inside one continuous region of page text rather than stitching pieces from distant columns/rows.
- **Row-band check:** Verifying every line-item cell's word bounding box sits vertically between its own description line and the next row's description line.
- **Total retry backoff cap (`MAX_RETRY_BACKOFF_S`):** Upper limit on cumulative exponential sleep across retries so transient API outages fail boundedly instead of hanging minutes.


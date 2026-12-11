# Phase 8 — Iterative Error Analysis & Targeted Improvements — Report

## 1. What was built

- **Step 0 — Unseen Holdout Dataset & Baseline (`3ece597`):** Extended [`scripts/generate_samples.py`](file:///d:/Project/IntelliDocs/scripts/generate_samples.py) and [`scripts/build_dataset.py`](file:///d:/Project/IntelliDocs/scripts/build_dataset.py) with `--seed` and `--out` plus a brand-new Layout `"C"` for all four document types (`invoice`, `purchase_order`, `grn`, `bill_of_exchange`) featuring different label wordings, reordered table columns, side-by-side buyer/seller blocks, and fresh noise profiles. Generated 12 unseen PDFs in [`eval/holdout/`](file:///d:/Project/IntelliDocs/eval/holdout) (`--seed 5000`) and saved the untouched holdout benchmark in [`eval/results/holdout_baseline.json`](file:///d:/Project/IntelliDocs/eval/results/holdout_baseline.json).
- **Step 1 — Column-Aware PDF Text Ordering (`89804e5`):** Added `_extract_column_ordered_text` in [`app/ingest.py`](file:///d:/Project/IntelliDocs/app/ingest.py) using PyMuPDF line bounding boxes (`page.get_text("dict")`) to read left-hand party blocks cleanly before right-hand party blocks (with unit test in [`tests/test_ingest.py`](file:///d:/Project/IntelliDocs/tests/test_ingest.py)).
- **Step 2 — Line-Item Prompt Strengthening & Empty-Cell Repair Retry (`fbb6efe`):** Strengthened Rule 8 in [`app/prompts.py`](file:///d:/Project/IntelliDocs/app/prompts.py) and added a single targeted repair retry in [`app/extract.py`](file:///d:/Project/IntelliDocs/app/extract.py) when any extracted row has empty `cells` (with unit test in [`tests/test_extract.py`](file:///d:/Project/IntelliDocs/tests/test_extract.py)).
- **Step 3 — General `needs_review` Triggers & Exact Numeric Bbox Matching (`84f277d`):** Added `find_duplicate_evidence_or_bbox_pairs` and general review triggers (`line_items_rows_without_cells`, missing-line-item `null` arithmetic checks, `ambiguous_date`, duplicate `evidence`/`bbox`) in [`app/confidence.py`](file:///d:/Project/IntelliDocs/app/confidence.py) and [`app/guardrails.py`](file:///d:/Project/IntelliDocs/app/guardrails.py), plus exact numeric-token bbox matching to stop 10% tax values (`162.75`) from matching subtotal boxes (`1,627.50`).
- **Step 4 — Upright `0°` OCR Orientation Fast-Path (`4950137`):** Updated `detect_orientation` in [`app/preprocess.py`](file:///d:/Project/IntelliDocs/app/preprocess.py) to test `0°` first and skip `90°/180°/270°` when `>= 8` lines are horizontal (`>= 80%`) with `mean_conf >= 0.88` (verified against rotated `90°`, `180°`, `270°` samples and unit-tested in [`tests/test_preprocess.py`](file:///d:/Project/IntelliDocs/tests/test_preprocess.py)).

## 2. Why it exists

In Phase 7 we established a frozen baseline across 12 development PDFs (`97.38%` field F1, `97.30%` line-item F1, `14.29%` `needs_review` recall). Fixing only those dev files without testing generalization risks **overfitting** (fixing bugs on templates you looked at while failing on fresh ones). Building an unseen **hold-out set** (`eval/holdout/`) first exposed **14** side-by-side party swaps (`91.49%` F1 vs `97.38%` dev) — proving the bug was general across Invoices and Purchase Orders — and let us validate every Phase 8 change strictly on **both** dev and hold-out before keeping it.

## 3. How it works

1. **Step 1 (`_extract_column_ordered_text`):** On digital pages (`PageMode.text`), visual spans are grouped into rows by normalized `y0`. Any contiguous multi-row block splitting cleanly across `x = 0.49` with `<= 2` spans per column emits the full left column vertically first, then the right column — preventing row-major interleaving like `"Buyer:\nSupplier / Vendor:\nName A\nName B"`.
2. **Step 2 (`_row_cell_counts` repair retry):** Extraction prompts forbid `cells: []` and restrict `evidence` to the printed row text. If `extract_documents` still receives empty-cell rows from the LLM, it appends a concise repair instruction and retries that chunk once, selecting whichever output yields more populated rows.
3. **Step 3 (`compute_needs_review`):** Flags a document whenever rows were dropped for empty cells, line-item arithmetic returned `null`, any date stayed unresolved (`ambiguous_date`), or two non-alias fields with distinct values share identical `evidence` or narrow `bbox` citations.
4. **Step 4 (`detect_orientation` fast-path):** Empirically across dev scans, `180°` upside-down pages scored `mean_conf <= 0.70` and `90°/270°` scored `horiz_share == 0.0`, while upright `0°` pages scored `horiz_share >= 0.97` and `mean_conf >= 0.96`. Requiring `len >= 8`, `horiz_share >= 0.80`, and `mean_conf >= 0.88` skips 3 extra OCR calls on upright pages with zero false early-exits.

## 4. Evidence it works — Step-by-Step Dev & Holdout Comparison

> **Baseline invariance check:** [`eval/results/baseline_results.json`](file:///d:/Project/IntelliDocs/eval/results/baseline_results.json) and [`docs/baseline_summary.md`](file:///d:/Project/IntelliDocs/docs/baseline_summary.md) were never modified; [`eval/results/holdout_baseline.json`](file:///d:/Project/IntelliDocs/eval/results/holdout_baseline.json) was saved before Step 1.

### A. Dev vs Holdout Before/After Table (`MOCK_LLM=false`)

| Stage | Dataset | Field Acc | Field F1 | Line-Item F1 (Rows) | Cell Acc | Disc F1 | Wrong w/ `ok` | `needs_review` P / R (Flagged) | Mean s/doc (Noisy OCR s/pg) |
|---|---|---|---|---|---|---|---|---|---|
| **Baseline (Step 0)** | **Dev** | 97.72% | 97.38% | 97.30% (`72/76`) | 95.13% | 100.00% | `5/228` | 100.0% / 14.3% (`1/16`, 6.3%) | 10.713s (8.025s ovr) |
| **Baseline (Step 0)** | **Holdout** | 92.40% | 91.49% | 88.24% (`60/76`) | 99.74% | 98.04% | `20/234` | 0.0% / 0.0% (`1/16`, 6.3%) | 46.858s (71.301s noisy) |
| **Step 1 (Col order)** | **Dev** | **99.24%** | **99.13%** | 97.30% (`72/76`) | 95.13% | 100.00% | `2/229` | N/A / 0.0% (`0/16`) | 21.356s |
| **Step 1 (Col order)** | **Holdout** | **97.72%** | **97.45%** | **97.99%** (`73/76`) | 99.15% | 98.04% | `6/235` | N/A / 0.0% (`0/16`) | 21.143s (15.590s ovr) |
| **Step 2 (Line items)** | **Dev** | 99.24% | 99.13% | **100.00%** (`76/76`) | **95.40%** | 100.00% | `2/229` | N/A / 0.0% (`0/16`) | 54.043s *(uncached LLM)* |
| **Step 2 (Line items)** | **Holdout** | **98.10%** | **97.87%** | 97.37% (`74/76`) | 98.96% | 98.04% | `5/235` | N/A / 0.0% (`0/16`) | 60.470s *(uncached LLM)* |
| **Step 3 (`needs_review`)** | **Dev** | 99.24% | 99.13% | 100.00% (`76/76`) | 95.40% | 100.00% | `2/229` | **100.0% / 50.0%** (`2/16`, 12.5%) | — |
| **Step 3 (`needs_review`)** | **Holdout** | 98.10% | 97.87% | 97.37% (`74/76`) | 98.96% | 98.04% | `5/235` | **100.0% / 100.0%** (`6/16`, 37.5%) | — |
| **Step 4 (Fast 0° OCR)** | **Dev** | **99.24%** | **99.13%** | **100.00%** (`76/76`) | **95.40%** | **100.00%** | **`2/229`** | **100.0% / 50.0%** (`2/16`, 12.5%) | **7.446s** (**11.406s** noisy) |
| **Step 4 (Fast 0° OCR)** | **Holdout** | **98.10%** | **97.87%** | **97.37%** (`74/76`) | **98.96%** | **98.04%** | **`5/235`** | **100.0% / 100.0%** (`6/16`, 37.5%) | **8.561s** (**13.404s** noisy) |

### B. Full Offline Test Suite (`MOCK_LLM=true`)

```text
$ $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
================== 44 passed, 1 warning in 115.28s (0:01:55) ==================
```

## 5. Decisions, trade-offs and deviations

- **Step 1 choice — Column-ordered PyMuPDF text over `USE_VISION_FOR_TEXT_PAGES=true`:** When benchmarking `USE_VISION_FOR_TEXT_PAGES=true`, live calls hit Google AI Studio `503 UNAVAILABLE` high-demand spikes and required rendering/uploading PNGs for clean digital pages. Column-aware ordering in PyMuPDF solved **all 4 dev swaps** and **all 14 holdout swaps** identically (`0` party swaps left on both sets) at **\$0 extra image token cost** and **`~1 ms`** CPU overhead, making it cleanly the simpler and faster choice.
- **Step 2 decision on the 23 omitted `tax_rate` cells (Dev Layout B):** Inspecting `eval/dataset/pdfs/inv_clean_02.pdf`, `inv_hybrid_multipage_01.pdf`, and `mixed_clean_01.pdf` proved `'10%'` is **never printed anywhere** on those PDFs (`Layout B` renders columns `Qty | Unit | Item Description | Unit Rate | Line Total` with no Tax column), while Holdout Layout C (which prints `Tax %`) extracted `tax_rate` cleanly (`98.96%` cell accuracy). Per anti-hallucination rules and the frozen-dev-dataset rule, we did **not** invent unprinted `tax_rate` values from `tax_total / subtotal`.
- **Step 3 tightening `_find_bbox_for_value` & `currency` OCR line-box exemption:** The initial Step 3 run flagged `subtotal` + `tax_total` on 3 invoices because `digits_stream("162.75") = "16275"` matched inside `"1,627.50"` (`162750`), and flagged `amount_figures` + `currency` on scanned BoE because RapidOCR boxes cover full lines. Requiring numeric token equality (`abs(a-b) <= 1e-4`) and exempting `currency` single-line box sharing brought `needs_review` precision to **100.00%** on **both** dev (`2/2`) and holdout (`6/6`).

## 6. Known limitations & Plain list of what is still broken

1. **23 unprinted `tax_rate` cells on Dev Layout B invoices (`95.40%` cell acc):** Because `scripts/generate_samples.py` Layout B omits the `Tax` column visually while storing `"tax_rate": "10%"` in JSON ground truth, a faithful non-hallucinating extractor returns `None`.
2. **2 ambiguous numeric dates on Dev (`grn_clean_01` `07/01/2026`, `inv_hybrid_multipage_01` `10/02/2026`) and 5 on Holdout:** Without `day > 12` or `INR`/`USD` cues, date normalization leaves them raw (`format_valid=True`) rather than guessing. Step 3 now flags all 7 for human review (`needs_review=True`, bringing Step 3 review recall to 100% on header errors).
3. **`needs_review` Dev recall is `50.00%` (`2/4`) vs `100%` on Holdout (`6/6`):** The 2 unflagged dev "errors" (`inv_clean_02`, `mixed_clean_01` Doc 0) have 100% correct headers and line-item amounts, failing only on those unprinted `tax_rate` cells where no visual cue exists to trigger review.
4. **2/9 missing line-item rows on Holdout `mixed_noisy_01` PO + 1 omitted Holdout discovered field (`98.04%` Disc F1):** Rotated noisy scans occasionally drop or alter 1–2 rows or extra key-value pairs under heavy JPEG + perspective degradation (`line_items_rows_without_cells: 1` flagged in Step 3).
5. **Narrow-column text ellipsis truncation (`"1 damaged..."` vs `"1 damaged seal"` on Holdout GRNs):** Caused by ReportLab drawing text wider than the narrow `Remarks` column in the generator rather than extractor failure.
6. **Live Google API `503 UNAVAILABLE` transient spikes:** Uncached multimodal requests during peak server demand can exhaust 5 retries if demand persists > 1 min.

## 7. Owner review checklist

1. Confirm dev baseline snapshots remain untouched:
   ```powershell
   git diff eval/results/baseline_results.json docs/baseline_summary.md
   ```
   (Expected: empty output.)
2. Re-run the full offline test suite (`MOCK_LLM=true` -> **44 passed**):
   ```powershell
   $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
   ```
3. Re-run both dev and unseen holdout evaluations (`MOCK_LLM=false`):
   ```powershell
   $env:MOCK_LLM="false"; .\.venv\Scripts\python.exe -m eval.run_eval
   .\.venv\Scripts\python.exe -m eval.run_eval --dataset eval/holdout --results-dir eval/results/holdout_tmp --report-path eval/results/holdout_tmp/report.md
   ```
   Confirm Dev `Field F1: 99.13%`, `Line-Item F1: 100.00%`, `needs_review P=100%/R=50%`, and Holdout `Field F1: 97.87%`, `Line-Item F1: 97.37%`, `needs_review P=100%/R=100%`.

## 8. Questions you should now be able to answer

1. **Why did we build `eval/holdout/` BEFORE making any Phase 8 code changes?**
   To prevent **overfitting**: measuring Step 1–4 improvements on unseen layouts and seeds proves the fixes generalize beyond the 12 PDFs inspected during development.
2. **Why did column-aware PyMuPDF ordering beat enabling vision for all digital text pages?**
   It eliminated 100% of side-by-side buyer/supplier swaps (`4/4` dev, `14/14` holdout) at \$0 extra image token cost and ~1 ms latency, without triggering Gemini Vision `503` spikes.
3. **Why wasn't `tax_rate` forced to `10%` on Layout B dev invoices?**
   Because `'10%'` is never printed on Layout B PDFs; computing unprinted numbers violates strict non-hallucination and evidence-grounding guarantees.
4. **How did upright `0°` short-circuiting speed up OCR without breaking `90°`/`180°`/`270°` scans?**
   Upside-down `180°` scans score much lower RapidOCR confidence (`~0.67–0.70`) and `90°/270°` scans produce vertical boxes (`horiz_share ~ 0`), so requiring `>= 8` lines, `horiz_share >= 0.80`, and `mean_conf >= 0.88` only skips extra rotations when `0°` is unmistakably upright.

## 9. Glossary (new terms in this phase)

- **Hold-out set:** A separate test dataset built with a different random seed and unseen templates never inspected during tuning, used to verify generalization.
- **Overfitting:** Making a change that scores well on development examples by exploiting their quirks while failing to improve (or hurting) unseen data.
- **Short-circuit (fast-path):** Exiting an expensive multi-step check early once the very first candidate passes strict safety thresholds.

## 10. Next phase preview

**Phase 9 — Demo UI & Showcase (`app/main.py`, `demo/`):** adds a sleek single-page review UI or interactive showcase served cleanly by FastAPI, runs demo outputs across sample PDFs (`demo/outputs/`), and documents reproduction steps in `demo/DEMO.md`.

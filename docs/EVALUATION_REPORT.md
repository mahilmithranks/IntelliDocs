# IntelliDocs Evaluation Report

<!-- GENERATED_EVAL_TABLES_START -->
### Headline Metrics

| Metric | Value | Detail |
|---|---|---|
| Document-type accuracy | 100.00% | 16/16 docs |
| Page classification accuracy | 100.00% | 20/20 pages |
| Document split accuracy (all / mixed) | 100.00% / 100.00% | 12/12 all; 2/2 mixed |
| Field accuracy (all slots incl. nulls) | 99.24% | 261/263 slots |
| Field Precision / Recall / F1 | 99.13% / 99.13% / 99.13% | TP=227, FP=2, FN=2 |
| Abstention accuracy (GT null) | 100.00% | 34/34 null fields |
| Hallucination rate (GT null) | 0.00% | 0/34 null fields |
| Line-item row P / R / F1 | 100.00% / 100.00% / 100.00% | 76/76 GT rows (pred 76) |
| Line-item cell accuracy | 100.00% | 477/477 cells in matched rows |
| Discovery Precision / Recall / F1 | 100.00% / 100.00% / 100.00% | TP=51/51 planted (pred 51) |
| Page-citation accuracy | 100.00% | 227/227 correct non-null fields |
| Guardrail rejections (true catches) | 0 (0 raw wrong) | False rejections=0 |
| Wrong values with `status=ok` | 2 | 0.87% of `ok` (2/229); 100.00% of wrong (2/2) |
| `needs_review` precision / recall | 100.00% / 100.00% | flagged=2, with_error=2 |

### Breakdown by Document Type

| Document Type | Slots | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| `bill_of_exchange` | 48/48 | 100.00% | 100.00% | 100.00% | 100.00% |
| `grn` | 32/33 | 96.97% | 96.55% | 96.55% | 96.55% |
| `invoice` | 113/114 | 99.12% | 98.94% | 98.94% | 98.94% |
| `purchase_order` | 68/68 | 100.00% | 100.00% | 100.00% | 100.00% |

### Breakdown by PDF Condition (Clean vs Noisy vs Hybrid)

| Condition | Slots | Accuracy | Precision | Recall | F1 | Mean s/doc | Mean s/page | OCR s/page | Classify s/page | Extract s/page |
|---|---|---|---|---|---|---|---|---|---|---|
| `clean` | 128/129 | 99.22% | 99.10% | 99.10% | 99.10% | 0.538 | 0.479 | 0.014 | 0.234 | 0.197 |
| `hybrid` | 18/19 | 94.74% | 92.86% | 92.86% | 92.86% | 7.016 | 3.508 | 3.018 | 0.345 | 0.127 |
| `noisy` | 115/115 | 100.00% | 100.00% | 100.00% | 100.00% | 15.380 | 11.963 | 11.394 | 0.359 | 0.188 |
| **overall** | 261/263 | 99.24% | 99.13% | 99.13% | 99.13% | 7.437 (med 3.851) | 5.949 (med 2.097) | 5.436 | 0.301 | 0.186 |

### Confidence Calibration Buckets

| Confidence Bucket | Count | Correct | Accuracy |
|---|---|---|---|
| `[0,0.5)` | 0 | 0 | N/A |
| `[0.5,0.8)` | 0 | 0 | N/A |
| `[0.8,1.0]` | 229 | 227 | 99.13% |

### Document-Type Confusion Matrix (Actual rows vs Predicted cols)

| Actual \\ Predicted | `bill_of_exchange` | `grn` | `invoice` | `purchase_order` |
|---|---|---|---|---|
| `bill_of_exchange` | 3 | 0 | 0 | 0 |
| `grn` | 0 | 3 | 0 | 0 |
| `invoice` | 0 | 0 | 6 | 0 |
| `purchase_order` | 0 | 0 | 0 | 4 |

### Per-Field Accuracy

| Field | Correct / Total | Accuracy | TP | FP | FN | F1 |
|---|---|---|---|---|---|---|
| `acceptance_status` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `acceptor_signature_present` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `amount_due` | 6/6 | 100.00% | 6 | 0 | 0 | 100.00% |
| `amount_figures` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `amount_words` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `approved_by` | 4/4 | 100.00% | 2 | 0 | 0 | 100.00% |
| `bank_details` | 6/6 | 100.00% | 3 | 0 | 0 | 100.00% |
| `bill_number` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `bill_to` | 4/4 | 100.00% | 4 | 0 | 0 | 100.00% |
| `buyer_address` | 10/10 | 100.00% | 10 | 0 | 0 | 100.00% |
| `buyer_name` | 10/10 | 100.00% | 10 | 0 | 0 | 100.00% |
| `buyer_tax_id` | 6/6 | 100.00% | 3 | 0 | 0 | 100.00% |
| `currency` | 13/13 | 100.00% | 13 | 0 | 0 | 100.00% |
| `delivery_date` | 4/4 | 100.00% | 4 | 0 | 0 | 100.00% |
| `delivery_note_number` | 3/3 | 100.00% | 2 | 0 | 0 | 100.00% |
| `discount_total` | 6/6 | 100.00% | 3 | 0 | 0 | 100.00% |
| `drawee` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `drawer` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `drawn_under_reference` | 3/3 | 100.00% | 2 | 0 | 0 | 100.00% |
| `due_date` | 6/6 | 100.00% | 1 | 0 | 0 | 100.00% |
| `endorsements` | 3/3 | 100.00% | 0 | 0 | 0 | N/A |
| `grn_date` | 2/3 | 66.67% | 2 | 1 | 1 | 66.67% |
| `grn_number` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `incoterms` | 4/4 | 100.00% | 2 | 0 | 0 | 100.00% |
| `inspection_status` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `invoice_date` | 5/6 | 83.33% | 5 | 1 | 1 | 83.33% |
| `invoice_number` | 6/6 | 100.00% | 6 | 0 | 0 | 100.00% |
| `issue_date` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `maturity_date` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `payee` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `payment_terms` | 10/10 | 100.00% | 10 | 0 | 0 | 100.00% |
| `place_of_issue` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `place_of_payment` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `po_date` | 4/4 | 100.00% | 4 | 0 | 0 | 100.00% |
| `po_number` | 4/4 | 100.00% | 4 | 0 | 0 | 100.00% |
| `po_reference` | 9/9 | 100.00% | 6 | 0 | 0 | 100.00% |
| `received_by` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `remarks` | 3/3 | 100.00% | 2 | 0 | 0 | 100.00% |
| `requisition_number` | 4/4 | 100.00% | 2 | 0 | 0 | 100.00% |
| `ship_to` | 4/4 | 100.00% | 4 | 0 | 0 | 100.00% |
| `shipping_charges` | 6/6 | 100.00% | 3 | 0 | 0 | 100.00% |
| `subtotal` | 10/10 | 100.00% | 10 | 0 | 0 | 100.00% |
| `supplier_address` | 4/4 | 100.00% | 4 | 0 | 0 | 100.00% |
| `supplier_invoice_number` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `supplier_name` | 7/7 | 100.00% | 7 | 0 | 0 | 100.00% |
| `tax_total` | 10/10 | 100.00% | 10 | 0 | 0 | 100.00% |
| `tenor` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |
| `total_amount` | 10/10 | 100.00% | 10 | 0 | 0 | 100.00% |
| `vehicle_number` | 3/3 | 100.00% | 1 | 0 | 0 | 100.00% |
| `vendor_address` | 6/6 | 100.00% | 6 | 0 | 0 | 100.00% |
| `vendor_name` | 6/6 | 100.00% | 6 | 0 | 0 | 100.00% |
| `vendor_tax_id` | 6/6 | 100.00% | 6 | 0 | 0 | 100.00% |
| `warehouse_location` | 3/3 | 100.00% | 3 | 0 | 0 | 100.00% |

### Per-File Summary & Warning Counts

| File | Condition | Pages | Docs (Pred/GT) | Split OK | Field Acc | F1 | Time (s) |
|---|---|---|---|---|---|---|---|
| `boe_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.686 |
| `boe_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 16.324 |
| `grn_clean_01.pdf` | clean | 1 | 1/1 | True | 90.91% | 90.00% | 0.534 |
| `grn_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 15.783 |
| `inv_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.502 |
| `inv_clean_02.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.488 |
| `inv_hybrid_multipage_01.pdf` | hybrid | 2 | 1/1 | True | 94.74% | 92.86% | 7.016 |
| `inv_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 9.343 |
| `mixed_clean_01.pdf` | clean | 4 | 3/3 | True | 100.00% | 100.00% | 1.603 |
| `mixed_noisy_01.pdf` | noisy | 5 | 3/3 | True | 100.00% | 100.00% | 56.501 |
| `po_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.494 |
| `po_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 9.712 |

**Total warnings emitted:** 18

| Warning Category | Count |
|---|---|
| `ambiguous_date` | 2 |
| `page_corrected` | 4 |
| `page_deskewed` | 8 |
| `page_rotated` | 4 |
<!-- GENERATED_EVAL_TABLES_END -->

## Cross-Dataset Summary (Dev vs Hold-out vs Final Unseen Set)

> **Development disclosure:** Both **dev** ([`eval/dataset/`](../eval/dataset)) and **hold-out** ([`eval/holdout/`](../eval/holdout)) were used during development (Phases 1–8 error analysis and generalization checks). The **final unseen set** ([`eval/test_final/`](../eval/test_final), `--seed 9000`) was generated once in Phase 9 and evaluated **a single time** with the frozen code ([`eval/results/test_final_results.json`](../eval/results/test_final_results.json)); no model, prompt, or threshold tuning was performed afterwards.

| Metric | Dev (`eval/results/results.json`) | Hold-out (`eval/results/holdout_results.json`) | Final Unseen Set (`eval/results/test_final_results.json`) |
|---|---|---|---|
| Dataset role | Development (Layouts A & B) | Phase 8 dev generalization (Layout C, seed 5000) | **Final unseen set** (Layout C, seed 9000, run once) |
| Document-type accuracy | 100.00% (16/16) | 100.00% (16/16) | 100.00% (16/16) |
| Page classification accuracy | 100.00% (20/20) | 100.00% (20/20) | 100.00% (20/20) |
| Split accuracy (all / mixed) | 100.00% / 100.00% | 100.00% / 100.00% | 100.00% / 100.00% |
| Field accuracy (all slots) | 99.24% (261/263) | 98.10% (258/263) | 99.62% (262/263) |
| Field Precision / Recall / F1 | 99.13% / 99.13% / 99.13% | 97.87% / 97.87% / 97.87% | 99.57% / 99.57% / 99.57% |
| Abstention / Hallucination | 100.00% / 0.00% (34/34) | 100.00% / 0.00% (28/28) | 100.00% / 0.00% (28/28) |
| Line-item row P / R / F1 | 100.00% (76/76) | 97.37% (74/76, pred 76) | 100.00% (72/72) |
| Line-item cell accuracy | 100.00% (477/477) | 99.59% (480/482) | 99.16% (472/476) |
| Discovery P / R / F1 | 100.00% / 100.00% / 100.00% | 98.04% / 98.04% / 98.04% | 100.00% / 100.00% / 100.00% |
| Page-citation accuracy | 100.00% (227/227) | 100.00% (230/230) | 100.00% (234/234) |
| Guardrail rejections (raw wrong) | 0 (0) | 0 (0) | 0 (0) |
| Wrong values with `status=ok` | 2 / 229 (0.87%) | 5 / 235 (2.13%) | 1 / 235 (0.43%) |
| `needs_review` P / R | 100.00% / 100.00% (2/2) | 100.00% / 100.00% (6/6) | 50.00% / 40.00% (flagged=4, err=5) |
| Mean latency (s/doc \| s/page) | 7.437s \| 5.949s *(warm cache)* | 8.641s \| 6.913s *(warm cache)* | 55.854s \| 44.683s *(cold uncached)* |

## Phase 8 Before vs After Comparison

Historical snapshots [`eval/results/baseline_results.json`](../eval/results/baseline_results.json) (Phase 7 dev baseline) and [`eval/results/holdout_baseline.json`](../eval/results/holdout_baseline.json) (Phase 8 Step 0 hold-out baseline) remain untouched.

| Dataset | Stage | Field Acc | Field F1 | Line-Item F1 | Cell Acc | Wrong w/ `ok` | `needs_review` P / R | Mean s/doc |
|---|---|---|---|---|---|---|---|---|
| **Dev** | **Phase 7 Baseline** | 97.72% | 97.38% | 97.30% (72/76) | 95.13% (449/472) | 5/228 | 100.00% / 14.29% | 10.713s |
| **Dev** | **After Phase 8 + GT fix** | **99.24%** | **99.13%** | **100.00%** (76/76) | **100.00%** (477/477) | **2/229** | **100.00% / 100.00%** | **7.437s** |
| **Hold-out** | **Phase 8 Step 0 Baseline** | 92.40% | 91.49% | 88.24% (60/76) | 99.74% (385/386) | 20/234 | 0.00% / 0.00% | 46.858s *(cold)* |
| **Hold-out** | **After Phase 8 + GT fix** | **98.10%** | **97.87%** | **97.37%** (74/76) | **99.59%** (480/482) | **5/235** | **100.00% / 100.00%** | **8.641s** |

## Ground-truth Corrections

Phase 8 exposed two generator ground-truth bugs where JSON ground truth recorded text that did not exist on the PDF:
1. **Unprinted `tax_rate` on Layout B invoices (`eval/dataset/`):** Layout B renders columns `Qty | Unit | Item Description | Unit Rate | Line Total` without a Tax column, yet ground truth stored `"tax_rate": "10%"` on **23** rows (`inv_clean_02.json`: 3, `inv_hybrid_multipage_01.json`: 10, `mixed_clean_01.json`: 10). Fixed `draw_invoice` in [`scripts/generate_samples.py`](../scripts/generate_samples.py) to record `"tax_rate": null` for Layout B.
2. **Ellipsis-truncated table text on Layout C GRNs (`eval/holdout/`):** ReportLab's `_draw_table` truncates cells exceeding `col_width - 8` (`"1 damaged seal"` -> `"1 damaged..."` in the 58-pt `Condition` column on `grn_clean_01`, `grn_noisy_01`, and `mixed_clean_01` Doc 2). Extracted `_truncate_table_text` so ground-truth `line_items` record the exact printed string.

Using `python -m scripts.build_dataset --gt-only`, **only** the ground-truth JSONs in `eval/dataset/ground_truth/` and `eval/holdout/ground_truth/` were regenerated. All **24 existing PDFs** (`eval/dataset/pdfs/` and `eval/holdout/pdfs/`) were verified **byte-identical** via SHA-256 hashes before and after, and all three historical baseline files (`eval/results/baseline_results.json`, `docs/baseline_summary.md`, `eval/results/holdout_baseline.json`) were left untouched.

| Dataset | Metric Affected | Old GT | New GT | Delta / Explanation |
|---|---|---|---|---|
| **Dev** | Line-item cell accuracy | 95.40% (477/500) | **100.00%** (477/477) | 23 unprinted Layout B `tax_rate` cells removed from GT |
| **Dev** | `needs_review` recall (`docs_with_errors`) | 50.00% (2/4) | **100.00%** (2/2) | `inv_clean_02` & `mixed_clean_01` Doc 0 no longer falsely marked as having cell errors |
| **Hold-out** | Line-item cell accuracy | 98.96% (477/482) | **99.59%** (480/482) | 3 Layout C GRN `remarks` cells updated from `"1 damaged seal"` to printed `"1 damaged..."` |

*(Note: `eval/test_final/` was generated and evaluated once before the generator fix, so its 4 unmatched cell slots out of 476 (`99.16%`) still reflect the raw pre-fix generator output.)*

## Failure Modes (from Real `errors.csv` Files)

After Phase 8 fixes (column-aware PDF text ordering, strengthened line-item extraction + repair retry, and general `needs_review` triggers), all **4** dev and **14** hold-out two-column party-swap errors and all **4** missed dev `inv_noisy_01.pdf` line-item rows were eliminated. Only **2** rows remain in [`eval/results/errors.csv`](../eval/results/errors.csv) (dev), **5** rows in [`eval/results/holdout_errors.csv`](../eval/results/holdout_errors.csv) (hold-out), and **1** row in [`eval/results/test_final_errors.csv`](../eval/results/test_final_errors.csv) (final unseen set):

| Category | Count & Scope | Real Example from `errors.csv` | Root Cause & Mitigation |
|---|---|---|---|
| **Ambiguous numeric dates kept raw** | **2** on dev (`errors.csv`), **5** on hold-out (`holdout_errors.csv`) | Dev `inv_hybrid_multipage_01.pdf` (`invoice_date`): predicted `'10/02/2026'` (`conf=0.92`, `ok`, `evidence='Issue Date: 10/02/2026'`) vs GT `'2026-10-02'`; Hold-out `grn_clean_01.pdf` (`grn_date`): predicted `'06/04/2026'` (`conf=0.92`, `ok`) vs GT `'2026-06-04'` | Both day and month are `<= 12` with no unambiguous calendar cues (`> 12`) or `INR`/`USD` locale hints. Guardrails refuse to guess `DD/MM` vs `MM/DD` (preventing silent month/day inversion) and flag `ambiguous_date` + `needs_review=True` (`100%` review recall on dev & hold-out). Mitigation: supply tenant locale hints or ISO dates. |
| **Trailing punctuation in noisy OCR text** | **1** on final unseen set (`test_final_errors.csv`) | `mixed_noisy_01.pdf` (`bill_of_exchange`, `tenor`): predicted `'120 days after sight.'` (`conf=0.98`, `ok`, `evidence='Usance:\n120 days after sight.'`) vs GT `'120 days after sight'` | RapidOCR or the vision model included a trailing period on a degraded scan, and `tenor` uses exact normalized string comparison rather than trailing-punctuation stripping. Mitigation: strip trailing sentence punctuation on non-sentence string fields or allow `rapidfuzz.ratio >= 95` on `tenor`. |
| **Heavy scan line-item row splits/drops & cell omissions** | **2** unmatched rows on hold-out (`74/76`, `480/482` cells); **4/476** cells on final unseen set | Hold-out `mixed_noisy_01.pdf` PO: `74/76` matched GT rows across set (`1` `line_items_rows_without_cells` warning) | Severe perspective + JPEG compression on rotated multi-page scans occasionally drops/alters a row cell or produces a partial row (`needs_review=True` catches this on hold-out). On `test_final`, 4 cell mismatches out of 476 (`99.16%`) include unprinted/truncated generator cells prior to the Part B fix. |

## Confidence Calibration & Guardrails

Across all three sets, abstention on absent fields is **100.00%** (`34/34` dev, `28/28` hold-out, `28/28` final unseen set; **0.00%** hallucination rate), and guardrail rejections (`rejected_ungrounded`) are `0` because `GeminiClient` stayed grounded on the visible text/images.

| Confidence Bucket | Dev (`results.json`) | Hold-out (`holdout_results.json`) | Final Unseen (`test_final_results.json`) |
|---|---|---|---|
| `[0,0.5)` | `0` (N/A) | `0` (N/A) | `0` (N/A) |
| `[0.5,0.8)` | `0` (N/A) | `0` (N/A) | `0` (N/A) |
| `[0.8,1.0]` | `227/229` (**99.13%**) | `230/235` (**97.87%**) | `234/235` (**99.57%**) |

## Latency Breakdown

With the warm `.cache/llm` disk cache, clean digital pages process in **~0.48s/page** while noisy scanned pages average **11.96s–14.08s/page** (over 95% spent in CPU RapidOCR orientation/recognition; `classify` and `extract` stay ~0.2s–0.38s/page cached). On the **cold uncached** final unseen set (`test_final`), live multimodal Gemini API calls averaged **4.717s/page** (`classify`) and **19.073s/page** (`extract`), bringing overall uncached latency to **55.854s/doc** (`44.683s/page`, median `47.879s/doc`).

## Manual Metric Recompute Walkthrough (`po_clean_01.pdf` Phase 7 Baseline)

Using the untouched Phase 7 baseline snapshot in [`eval/dataset/ground_truth/po_clean_01.json`](../eval/dataset/ground_truth/po_clean_01.json) and [`eval/results/baseline_results.json`](../eval/results/baseline_results.json):

1. **Ground-truth header slots:** `po_clean_01` has **17** schema fields (`16` non-null + `1` null field `incoterms`).
2. **Baseline outcome per slot:**
   - `incoterms`: `None == None` -> **1** correct null abstention (`slot_correct += 1`, not counted in `TP/FP/FN`).
   - `buyer_name` & `supplier_name`: swapped non-null values in Phase 7 baseline -> **2** wrong non-null predictions (`FP = 2`, `FN = 2`). (Phase 8 Step 1 fixed both so `po_clean_01.pdf` now scores `100.00%`.)
   - Remaining 14 non-null fields: all matched -> `TP = 14`, `slot_correct += 14`.
3. **By-hand baseline formulas (Section 11.3):**
   - `field_accuracy = (14 + 1) / 17 = 15 / 17 = 0.8824` (**88.24%**).
   - `precision = TP / (TP + FP) = 14 / (14 + 2) = 14 / 16 = 0.8750` (**87.50%**).
   - `recall = TP / (TP + FN) = 14 / (14 + 2) = 14 / 16 = 0.8750` (**87.50%**).
   - `F1 = 2 * 0.8750 * 0.8750 / (0.8750 + 0.8750) = 0.8750` (**87.50%**).
   These match `per_file` for `po_clean_01.pdf` in `baseline_results.json` to the fourth decimal place.

## Determinism Check & Limitations

- **Cached determinism:** Re-running `python -m eval.run_eval` twice back-to-back with `MOCK_LLM=false` and the warm `.cache/llm` disk cache produced byte-identical `eval/results/errors.csv` (`True`) and 100% identical accuracy, F1, abstention, line-item, discovery, page-citation, calibration, and warning counts across `results.json` and `per_file`. Live **uncached** API calls can still show slight nondeterminism across repeated calls even at `temperature=0.0`.
- **Synthetic dataset scope:** All three 12-PDF suites (`eval/dataset/`, `eval/holdout/`, `eval/test_final/`) were synthetically generated (`reportlab` + `faker` + seeded OpenCV image noise). Dev and hold-out layouts were inspected during development; real-world documents with handwriting, stamps overlapping text, or irregular merged tables will vary more.
- **Unsampled low-confidence buckets:** After Phase 8 eliminated two-column party swaps, `100%` of non-null predictions on dev (`229/229`), hold-out (`235/235`), and final unseen (`235/235`) scored in `[0.8, 1.0]`, leaving `[0, 0.5)` and `[0.5, 0.8)` unsampled in the real-model evaluation (though unit-tested in `tests/test_confidence.py` and `tests/test_eval.py`).

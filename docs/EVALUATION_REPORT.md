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
| `clean` | 128/129 | 99.22% | 99.10% | 99.10% | 99.10% | 0.531 | 0.472 | 0.015 | 0.218 | 0.195 |
| `hybrid` | 18/19 | 94.74% | 92.86% | 92.86% | 92.86% | 7.562 | 3.781 | 3.277 | 0.369 | 0.110 |
| `noisy` | 115/115 | 100.00% | 100.00% | 100.00% | 100.00% | 14.948 | 11.626 | 11.072 | 0.334 | 0.190 |
| **overall** | 261/263 | 99.24% | 99.13% | 99.13% | 99.13% | 7.278 (med 4.069) | 5.822 (med 2.178) | 5.317 | 0.285 | 0.184 |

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
| `boe_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.575 |
| `boe_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 15.995 |
| `grn_clean_01.pdf` | clean | 1 | 1/1 | True | 90.91% | 90.00% | 0.499 |
| `grn_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 15.599 |
| `inv_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.567 |
| `inv_clean_02.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.559 |
| `inv_hybrid_multipage_01.pdf` | hybrid | 2 | 1/1 | True | 94.74% | 92.86% | 7.562 |
| `inv_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 8.904 |
| `mixed_clean_01.pdf` | clean | 4 | 3/3 | True | 100.00% | 100.00% | 1.576 |
| `mixed_noisy_01.pdf` | noisy | 5 | 3/3 | True | 100.00% | 100.00% | 54.837 |
| `po_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.476 |
| `po_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 9.300 |

**Total warnings emitted:** 14

| Warning Category | Count |
|---|---|
| `ambiguous_date` | 2 |
| `page_deskewed` | 8 |
| `page_rotated` | 4 |
<!-- GENERATED_EVAL_TABLES_END -->

## Cross-Dataset Summary

> **Development disclosure:** **`dev` ([`eval/dataset/`](../eval/dataset)), `hold-out` ([`eval/holdout/`](../eval/holdout)), and `multiline2` ([`eval/multiline2/`](../eval/multiline2)) were all used during development**, so **only [`eval/test_final2/`](../eval/test_final2) (`--seed 11000`, saved once to [`eval/results/test_final2_results.json`](../eval/results/test_final2_results.json)) is a post-fix unseen number**. The older **final unseen set before Phase 11 fixes** ([`eval/test_final/`](../eval/test_final), `--seed 9000`) was evaluated **once** on frozen Phase 9 code ([`eval/results/test_final_results.json`](../eval/results/test_final_results.json)) and left untouched, and [`eval/results/holdout_results.json`](../eval/results/holdout_results.json) remains preserved as the pre-Phase-11 hold-out snapshot.

| Dataset & Role | Doc Type | Page Class | Split (all / mixed) | Field Acc | Field P / R / F1 | Abstain / Halluc | Line-Item F1 | Cell Acc | Discovery P / R / F1 | Page Cite | Wrong w/ `ok` | `needs_review` P / R | Mean s/doc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Dev** (`eval/results/results.json`, Phase 11 dev) | 100.00% (16/16) | 100.00% (20/20) | 100.00% / 100.00% (12/12; 2/2) | 99.24% (261/263) | 99.13% / 99.13% / 99.13% | 100.00% / 0.00% (34/34) | 100.00% (76/76) | 100.00% (477/477) | 100.00% / 100.00% / 100.00% | 100.00% (227/227) | `2/229` (0.87%) | 100.00% / 100.00% (`2/2`) | 7.278s *(warm)* |
| **Hold-out** (`eval/results/holdout_phase11.json`, Phase 8 dev Layout C) | 100.00% (16/16) | 100.00% (20/20) | 100.00% / 100.00% (12/12; 2/2) | 98.10% (258/263) | 97.87% / 97.87% / 97.87% | 100.00% / 0.00% (28/28) | 97.99% (73/76) | 100.00% (470/470) | 100.00% / 100.00% / 100.00% | 100.00% (230/230) | `5/235` (2.13%) | 100.00% / 100.00% (`5/5`) | 8.429s *(warm)* |
| **Final unseen set before Phase 11 fixes** (`test_final`, `--seed 9000`) | 100.00% (16/16) | 100.00% (20/20) | 100.00% / 100.00% (12/12; 2/2) | 99.62% (262/263) | 99.57% / 99.57% / 99.57% | 100.00% / 0.00% (28/28) | 100.00% (72/72) | 99.16% (472/476) | 100.00% / 100.00% / 100.00% | 100.00% (234/234) | `1/235` (0.43%) | 50.00% / 40.00% (`flagged=4, err=5`) | 55.854s *(cold)* |
| **Final unseen set after Phase 11** (`test_final2`, `--seed 11000`) | 100.00% (16/16) | 100.00% (22/22) | 100.00% / 100.00% (12/12; 2/2) | 97.72% (257/263) | 97.42% / 97.42% / 97.42% | 100.00% / 0.00% (30/30) | 100.00% (85/85) | 100.00% (537/537) | 100.00% / 100.00% / 100.00% | 100.00% (227/227) | `6/233` (2.58%) | 75.00% / 75.00% (`flagged=4, err=4`) | 30.876s *(cold)* |

*(Note: All `0` guardrail rejections across all 4 suites indicate `0` raw fabricated values escaped grounding check; `eval/test_final2/` combines Layout C across all 4 document types with clean and rotated noisy 2-line right-aligned `Amount [EUR]` cross-page split invoices.)*

### Multiline Table Regression Suites (`eval/multiline2/` Seed 8000 & `eval/multiline/` Seed 7000)

`eval/multiline2/` (6 synthetic PDFs, 10 pages, `--seed 8000`) faithfully reproduces the real two-line invoice failure: numbered items, line 1 (`no. + name + LINE TOTAL` at right edge), line 2 (`code + qty + unit + UNIT PRICE` at right edge), right-aligned `"Amount [EUR]"` column, and at least one item split across a page break:

| Suite & Stage | Field Acc | Field F1 | Abstain / Halluc | Line-Item Row F1 | Cell Acc | Rejected (Raw Right) | `needs_review` P / R |
|---|---|---|---|---|---|---|---|
| **`eval/multiline2/` Before Phase 11** (`d81c3c3`, `multiline2_before.json`) | 95.61% (109/114) | 96.73% | 97.22% / 2.78% (1/36) | **70.77%** (46/56; pred 74, fp 28, fn 10) | **73.48%** (169/230) | 3 (3) | 100.00% / 66.67% (`flagged=4`, `duplicate_citation=3`) |
| **`eval/multiline2/` After Phase 11 A–D** (`87999d4`, `multiline2_after.json`) | **98.25%** (112/114) | **97.44%** | **100.00% / 0.00%** (36/36) | **100.00%** (56/56; pred 56, fp 0, fn 0) | **100.00%** (280/280) | **0** (0) | 0.00% / 0.00% (`flagged=2`, `err=1`) |
| **`eval/multiline/` Before Part 1–2** (`multiline_before.json`) | 98.18% (108/110) | 98.72% | 96.88% / 3.12% (1/32) | 100.00% (29/29) | 100.00% (174/174) | 0 (0) | 25.00% / 100.00% (`flagged=4`, `duplicate_citation=3`) |
| **`eval/multiline/` After Phase 11** (`multiline_after.json`) | **99.09%** (109/110) | **98.72%** | **100.00% / 0.00%** (32/32) | **100.00%** (29/29) | **100.00%** (174/174) | **0** (0) | N/A / 0.00% (`flagged=0`, `duplicate_citation=0`) |

### Phase 11 Regression Audit (Changes Step C)

Compared against Phase 9 (`dev`: `100.00%` cell acc, `100.00%` `needs_review` P/R; `hold-out`: `98.10%` Field Acc, `100.00%` `needs_review` P/R), the initial Phase 11 Part 1 commit (`4a3cd24`) introduced temporary regressions traced directly via cache/commit analysis:

1. **Exact 6 mismatched dev cells (`mixed_noisy_01.pdf` Doc 0 `invoice`, `477/477` -> `471/477` = `98.74%`):** Row 1 `unit_price` (exp `'890.00'`, pred `'天890.00'`), Row 2 `unit_price` (`'5600.00'` vs `'天5,600.00'`), Row 3 `quantity` (`'9'` vs `'6'`), Row 3 `unit_price` (`'9400.00'` vs `'天9,400.00'`), Row 5 `unit_price` (`'4250.00'` vs `'天4,250.00'`), and Row 8 `unit_price` (`'480.00'` vs `'天480.00'`). Editing `EXTRACTION_SYSTEM_PROMPT` Rule 8 invalidated `.cache/llm` and told Gemini `"verbatim ... from the page text"`, causing fresh responses on scanned pages to copy RapidOCR `'天'` garbles instead of reading the attached PNG image.
2. **Exact hold-out field error (`boe_noisy_01.pdf` `place_of_payment`, `98.10%` -> `97.72%`):** Expected `'Lake Steven'`, predicted `'LakeSteven'` for the exact same reason (copying RapidOCR's merged token from OCR text instead of reading the PNG).
3. **False `needs_review` drops (`dev`: `100.00% -> 66.67%`; `hold-out`: `100.00% -> 85.71%`):** On dev, `mixed_noisy_01.pdf` Doc 0 had corrupted `天...` unit prices without flagging (`nr=False`), while Doc 2 (`purchase_order`, `54/54` cells) was falsely flagged by `line_item_row_inconsistent` because whitespace stripping joined adjacent money tokens (`'1,850.0016,650.00'`) without a digits-stream check. On hold-out, `boe_noisy_01` was unflagged (`'LakeSteven'`) while `po_noisy_01` (`24/24` cells) tripped `line_item_row_inconsistent` because `-0.015` vertical top padding on `first_row_top_by_page` reached upward into the `'Unit Price'` header.

**Fix & Verified Recovery (`f32f8a9`):** Rule 8 in `app/prompts.py` now instructs Gemini to use the attached page image on scanned pages whenever OCR text garbles characters or drops spaces, `_is_evidence_contiguous` adds a digits-stream window match, and `_check_line_item_rows_alignment` narrows header-margin slack to `-0.004` (`tests/eval` verified dev restored to **`100.00%` cell acc (`477/477`) & `100.00%/100.00%` `needs_review`**, and hold-out restored to **`98.10%` Field Acc (`258/263`), `97.99%` LI F1, `100.00%` Cell Acc (`470/470`), and `100.00%/100.00%` `needs_review`**).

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

After Phase 8 and Phase 11 fixes (header-only column-aware PDF text ordering, worked two-line item prompt example + consolidated fragment merging + row alignment guardrails, same-kind `duplicate_citation` restriction, ambiguous currency deferral, and multi-line value grounding), all **4** dev and **14** hold-out two-column party-swap errors and all **4** missed dev `inv_noisy_01.pdf` line-item rows remain eliminated (`0` buyer/supplier swaps across dev, hold-out, `test_final`, `multiline2`, and `test_final2`). Remaining mismatches across [`eval/results/errors.csv`](../eval/results/errors.csv) (dev: `2`), Phase 11 hold-out (`5`), [`eval/results/test_final_errors.csv`](../eval/results/test_final_errors.csv) (pre-Phase 11: `1`), `eval/multiline2/` (`2`), and [`eval/results/test_final2_errors.csv`](../eval/results/test_final2_errors.csv) (`test_final2`: `6` — all `6` out of `233` `status=ok`):

| Category | Count & Scope | Real Example from `errors.csv` | Root Cause & Mitigation |
|---|---|---|---|
| **Ambiguous numeric dates kept raw** | **2** on dev, **5** on hold-out, **4** on `test_final2` (`boe_noisy_01`, `grn_clean_01`, `mixed_clean_01`) | Dev `inv_hybrid_multipage_01.pdf` (`invoice_date`): `'10/02/2026'` (`0.92`, `ok`) vs `'2026-10-02'`; `test_final2` `boe_noisy_01.pdf` (`issue_date` `'05/03/2026'`, `maturity_date` `'08/01/2026'`, `grn_clean_01` `'08/10/2026'`, `mixed_clean_01` `'03/12/2026'`) | Both day and month are `<= 12` without unambiguous calendar or `INR`/`USD` locale cues. Guardrails keep raw text, emit `ambiguous_date`, and set `needs_review=True` (`3/3` ambiguous-date docs flagged on `test_final2`). |
| **Long header address wrapping across 2-col gap** | **2** on `eval/multiline2/` (`ml2_inv_clean_01.pdf`), **2** on `eval/test_final2/` (`inv_clean_02.pdf`) | `test_final2` `inv_clean_02.pdf`: `vendor_address` `'59661 Brown Parkways Apt. 811, East Villabury 35090 Joelchester 78965'` vs `'59661 Brown Parkways Apt. 811, East Joelchester 78965'`; `buyer_address` `'598 Jennifer Canyon Apt. 424,'` (`ok`, not flagged) vs `'598 Jennifer Canyon Apt. 424, Villabury 35090'` | Wrapped long address lines visually approached the 2-column midpoint in digital 2-line invoices, interleaving one city/ZIP token into the neighbor column (`status=ok` because tokens existed on the page). Mitigation: tighter x-band ownership or visual header fallback. |
| **Trailing period & pre-fix missed rows on hold-out / `test_final`** | **3** unmatched rows on hold-out PO (`73/76`, `100%` of extracted `470/470` cells correct); **1** on `test_final_errors.csv` (`mixed_noisy_01.pdf` `tenor`) | Final unseen `mixed_noisy_01.pdf` (`tenor`): `'120 days after sight.'` vs `'120 days after sight'` | OCR trailing punctuation on rotated scans or conservative PO row omissions. Note `test_final2` achieved **100.00%** line-item Row F1 (`85/85`) and Cell Accuracy (`537/537`), with `1` false `line_item_row_inconsistent` warning on `inv_noisy_01.pdf` making `needs_review` `75.00% / 75.00%` (`flagged=4`, `true_errors=3`, `docs_with_errors=4`). |

## Confidence Calibration & Guardrails

Across dev, hold-out, `test_final`, `multiline`, post-fix `multiline2`, and unseen `test_final2`, abstention on absent fields is **100.00%** (`34/34` dev, `28/28` hold-out, `28/28` `test_final`, `32/32` `multiline`, `36/36` `multiline2`, `30/30` `test_final2`; **0.00%** hallucination rate), and guardrail rejections (`rejected_ungrounded`) are `0`.

| Confidence Bucket | Dev (`results.json`, Phase 11) | Hold-out (`holdout_phase11.json`, Phase 11) | Final Unseen (`test_final_results.json`, **pre-Phase 11**) | Final Unseen (`test_final2_results.json`, **after Phase 11**) |
|---|---|---|---|---|
| `[0,0.5)` | `0` (N/A) | `0` (N/A) | `0` (N/A) | `0` (N/A) |
| `[0.5,0.8)` | `0` (N/A) | `0` (N/A) | `0` (N/A) | `0` (N/A) |
| `[0.8,1.0]` | `227/229` (**99.13%**) | `230/235` (**97.87%**) | `234/235` (**99.57%**) | `227/233` (**97.42%**) |

## Latency Breakdown

With the warm `.cache/llm` disk cache, clean digital pages process in **~0.49s–0.63s/page** while noisy scanned pages average **~11.8s–12.5s/page**. Cold uncached runs take **only seconds** on digital pages (`~5.7s/page` overall on `test_final2` clean digital docs, `ocr_ingest_preprocess=0.025s/page`), while scanned pages take roughly **10 to 17 seconds per page** on CPU for standard scans (and up to `~31.5s/page` RapidOCR + `~9.9s/page` live Gemini latency on heavily rotated/split scans in `test_final2`, averaging `30.876s/doc` / `22.455s/page` overall vs `55.854s/doc` on `test_final`). Because `REQUEST_TIMEOUT_S=300` seconds, **scanned PDFs longer than about 15 pages may hit the `300s` limit and return HTTP `504`**.

To diagnose uncached latency vs the Phase 10 clean-clone outlier (`546,921 ms` — where earlier suggestions that silent retry waits caused that 9-minute run were an **unverified hypothesis** rather than a finding, as Phase 10 clean-clone logs actually reported `467.5 s` in RapidOCR preprocessing), we ran uncached `POST /extract` diagnostics (`CACHE_ENABLED=false`, `LOG_LEVEL=INFO`) plus a fresh-process startup warm-up measurement in Step E:
- **Uncached Run 1 (`97,832 ms`):** `preprocess=58,876 ms`, `classify=8,313 ms` (1 Gemini call), `extract=30,527 ms` (3 Gemini calls), `guardrails=106 ms`, `ingest=6 ms` (`0` 503/429 retries, `0.0s` backoff).
- **Uncached Run 2 (`86,428 ms`, `-11,404 ms`):** `preprocess=40,550 ms` (`-31%` with warm RapidOCR/MiniLM models), `classify=9,402 ms`, `extract=36,365 ms`, `guardrails=103 ms` (`0` retries).
- **Fresh-process startup warm-up + cold first request (`WARMUP_ON_STARTUP=true`):** FastAPI `lifespan` loaded Chroma MiniLM + RapidOCR ONNX models in **`3,477 ms`** (`3,503.2 ms` total lifespan), and the immediate cold first `POST /extract` on `mixed_noisy_01.pdf` (`CACHE_ENABLED=false`) finished in **`84,565.9 ms` (`84,406 ms` pipeline: `ingest=5 ms`, `preprocess=55,929 ms`, `classify=5,974 ms`, `extract=22,265 ms`, `guardrails=110 ms`, `0` retries)**.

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
- **Synthetic dataset scope:** The six synthetic suites (`eval/dataset/`, `eval/holdout/`, `eval/multiline/`, `eval/multiline2/`, `eval/test_final/`, `eval/test_final2/`) were generated with `reportlab` + `faker` + seeded OpenCV image noise. Dev, hold-out, `multiline`, and `multiline2` were used during development; `eval/test_final` was run **once** on frozen Phase 9 code **before the Phase 11 fixes**, so **only `eval/test_final2` (`--seed 11000`) is a post-fix unseen number**.
- **Unsampled low-confidence buckets & weak meaning of raw confidence:** Confidence scores are model-reported and mostly high, so they are weak evidence of correctness; what protects the user is grounding, validation checks, and the `needs_review` flag, which still misses silent value errors. After Phase 8 eliminated two-column party swaps, `100%` of non-null predictions on dev (`229/229`), hold-out (`235/235`), `test_final` (`235/235`), and `test_final2` (`233/233`) scored in `[0.8, 1.0]`, leaving `[0, 0.5)` and `[0.5, 0.8)` unsampled in the real-model evaluation (though unit-tested in `tests/test_confidence.py` and `tests/test_eval.py`).
- **Weak spots surfaced on `eval/test_final2/`:**
  - **Silent wrapped two-column address interleaving (`inv_clean_02.pdf`):** Two wrapped two-column addresses on `inv_clean_02.pdf` interleaved and were not flagged (`needs_review=False`)—the same failure class as the earlier buyer/supplier swap, where every fragment exists on the page so grounding cannot catch it (`vendor_address` was assembled from fragments of two adjacent lines at `confidence=0.96`, `status=ok`, and `buyer_address` was truncated after `"Apt. 424,"` at `confidence=1.0`, `status=ok`). Wrapped addresses remain an open weak spot.
  - **False table warning (`inv_noisy_01.pdf`):** `1` false `line_item_row_inconsistent` warning fired on scanned `inv_noisy_01.pdf` even though `100%` of its rows, cells, and header fields were right.
  - **Small-sample `needs_review` (`75.00% / 75.00%` on 4 docs) & ambiguous dates (`4`):** `needs_review` precision and recall of `75%` and `75%` were measured over only `4` documents (`flagged=4`, `with_error=4`), while `4` ambiguous numeric dates (`boe_noisy_01.pdf`, `grn_clean_01.pdf`, `mixed_clean_01.pdf`) were kept as printed and flagged (`ambiguous_date`), not guessed.
- **Latency (`test_final2`):** Cold uncached `test_final2` averaged `22.455 s/page` (~`22.5 s/page`, median `15.987 s/doc` / ~`16 s/doc`), meaning scanned pages take roughly **10 to 25 seconds per scanned page** and scans longer than about **12 pages** may hit HTTP `504` under `REQUEST_TIMEOUT_S=300` (raise `REQUEST_TIMEOUT_S` for long scans).
- **Real-document smoke test findings (honest assessment):** In Phase 11, three public digital sample invoices placed locally in git-ignored `eval/real/` (**all digital PDFs; checked by eye without formal ground truth; no real scanned PDF has been tested yet**) surfaced real-world issues verified across Changes A–D (`scripts.smoke_real --items 3`):
  1. **A public sample invoice with two-line item rows:** **Before** Phase 11, column ordering split the right-aligned amount column away from the 21 two-line items (shifting amounts across rows `2–4`, leaving `unit_price` blank, producing non-contiguous composite evidence, `0` warnings, and then splitting into `42` alternating half-empty rows for `21` items once column ordering was fixed). **After** Phase 11 Changes A–D, extraction returned the exact **`21` consolidated rows** (`type=invoice` at `conf=0.65`, `9/19` schema fields, all `21` rows contiguous and vertically aligned; `row_qty_times_unit_price=False` accurately flagged row 2's arithmetic discrepancy, and `needs_review=True` fired due to missing `total_amount` + the arithmetic check).
  2. **A public sample invoice with a 28-line table spanning two pages:** Extracted `12/19` schema fields (`1` discovered field, `28` rows passing all `3` arithmetic checks, `needs_review=False`, `warnings=[]`); `amount_due` was left empty on one real invoice even though a `'TOTAL DUE'` line was printed: a missed field, not a wrong value.
  3. **A public sample invoice with a watermark:** **Before** Phase 11, `duplicate_citation` falsely flagged `'amount_due'` + `'currency'` sharing one total-due text span, bare `"$"` was silently normalized despite non-US cues, and `vendor_address` dropped from `ok (0.96)` pre-Phase-11 to `rejected_ungrounded` (`value_score=0.58`) when non-contiguous address lines met strict sequence alignment. **After** Changes B–D, **`vendor_address` grounded at `conf=0.88` (`ok`, `0` rejected)**, `'currency'` kept its printed symbol with `normalized_value=None` + `ambiguous_currency_symbol`, `duplicate_citation` cleared, and `1` line item passed all `4` checks with `needs_review=False`.
  4. **Low classification confidence on obvious digital invoices & `test_final` caveat:** Classification confidence remained only `0.64–0.65` on the two clean multi-row real invoices (`0.65` on the two-line invoice, `0.64` on the 28-line two-page invoice; `0.89` on the watermarked invoice) due to missing exact synthetic keywords/profiles, and all `eval/test_final/` numbers above were **measured before the Phase 11 fixes**.

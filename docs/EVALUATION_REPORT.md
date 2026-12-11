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
| Line-item cell accuracy | 95.40% | 477/500 cells in matched rows |
| Discovery Precision / Recall / F1 | 100.00% / 100.00% / 100.00% | TP=51/51 planted (pred 51) |
| Page-citation accuracy | 100.00% | 227/227 correct non-null fields |
| Guardrail rejections (true catches) | 0 (0 raw wrong) | False rejections=0 |
| Wrong values with `status=ok` | 2 | 0.87% of `ok` (2/229); 100.00% of wrong (2/2) |
| `needs_review` precision / recall | 100.00% / 50.00% | flagged=2, with_error=4 |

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
| `clean` | 128/129 | 99.22% | 99.10% | 99.10% | 99.10% | 0.539 | 0.479 | 0.014 | 0.238 | 0.192 |
| `hybrid` | 18/19 | 94.74% | 92.86% | 92.86% | 92.86% | 7.031 | 3.515 | 3.042 | 0.341 | 0.117 |
| `noisy` | 115/115 | 100.00% | 100.00% | 100.00% | 100.00% | 15.399 | 11.977 | 11.406 | 0.356 | 0.193 |
| **overall** | 261/263 | 99.24% | 99.13% | 99.13% | 99.13% | 7.446 (med 3.805) | 5.957 (med 2.036) | 5.443 | 0.302 | 0.185 |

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
| `boe_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.547 |
| `boe_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 16.028 |
| `grn_clean_01.pdf` | clean | 1 | 1/1 | True | 90.91% | 90.00% | 0.443 |
| `grn_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 16.019 |
| `inv_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.520 |
| `inv_clean_02.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.503 |
| `inv_hybrid_multipage_01.pdf` | hybrid | 2 | 1/1 | True | 94.74% | 92.86% | 7.031 |
| `inv_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 8.751 |
| `mixed_clean_01.pdf` | clean | 4 | 3/3 | True | 100.00% | 100.00% | 1.740 |
| `mixed_noisy_01.pdf` | noisy | 5 | 3/3 | True | 100.00% | 100.00% | 57.141 |
| `po_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.557 |
| `po_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 9.856 |

**Total warnings emitted:** 18

| Warning Category | Count |
|---|---|
| `ambiguous_date` | 2 |
| `page_corrected` | 4 |
| `page_deskewed` | 8 |
| `page_rotated` | 4 |
<!-- GENERATED_EVAL_TABLES_END -->

## Failure Modes (from `eval/results/errors.csv`)

After Phase 8 improvements (column-aware PDF text ordering, strengthened line-item extraction + repair retry, and `needs_review` triggers), all **4** baseline two-column party-swap errors (`po_clean_01.pdf` and `mixed_clean_01.pdf`) and all **4** missed `inv_noisy_01.pdf` line-item rows were eliminated (`Line-Item F1 = 100.00%`, `76/76` rows). Only **2** rows remain in [`eval/results/errors.csv`](file:///d:/Project/IntelliDocs/eval/results/errors.csv):

| Category | Count in `errors.csv` | Real Example (`errors.csv`) | Root Cause & Current Handling |
|---|---|---|---|
| **Ambiguous numeric dates kept raw** | **2** (`grn_clean_01.pdf` `grn_date`, `inv_hybrid_multipage_01.pdf` `invoice_date`) | `inv_hybrid_multipage_01.pdf`: predicted `'10/02/2026'` (`conf=0.92`, `ok`, warning `ambiguous_date`, `needs_review=True`) vs GT `'2026-10-02'` | Both day and month are `<= 12` with no unambiguous dates (`> 12`) or `INR`/`USD` cues (`grn_clean_01` has no currency; `inv_hybrid_multipage_01` uses `EUR` with `MM/DD` ordering). Guardrails intentionally refused to guess `DD/MM` (which would invert `10/02/2026` to Feb 10) and Phase 8 Step 3 now flags both documents for human review (`needs_review=True`). |

*Secondary line-item observation (outside header `errors.csv`):* All **23** missing cells across matched rows (`477/500 = 95.40%` cell accuracy) are omitted `tax_rate` values (`None` vs `'10%'`) on Layout B invoices (`inv_clean_02.pdf`, `inv_hybrid_multipage_01.pdf`, `mixed_clean_01.pdf`), whose PDF tables omit the `Tax` column entirely (so `'10%'` is never printed on the page).

## Manual Metric Recompute Walkthrough (`po_clean_01.pdf` Phase 7 Baseline)

Using the untouched Phase 7 baseline snapshot in [`eval/dataset/ground_truth/po_clean_01.json`](file:///d:/Project/IntelliDocs/eval/dataset/ground_truth/po_clean_01.json) and [`eval/results/baseline_results.json`](file:///d:/Project/IntelliDocs/eval/results/baseline_results.json):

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

## Determinism Check (Run 1 vs Run 2)

Re-running `python -m eval.run_eval` twice back-to-back in Phase 7 with `MOCK_LLM=false` and the warm `.cache/llm` cache produced:
- `eval/results/errors.csv`: **byte-identical (`True`)**.
- All deterministic accuracy, F1, abstention, line-item, discovery, page-citation, calibration, and warning counts in `results.json` + `per_file`: **100% identical (`True`)**.
- Wall-clock OCR timing varied slightly across runs as expected (`10.713s` vs `10.509s` mean per document).

## Limitations

- **Synthetic dataset (dev + holdout):** All 12 dev PDFs (`eval/dataset/`) and 12 holdout PDFs (`eval/holdout/`) were synthetically generated (`reportlab` + `faker` + seeded OpenCV image noise); dev layouts were also inspected during Phases 1–6 development, so accuracy on arbitrary real-world scanned invoices may be lower. Real unseen PDFs can be evaluated anytime via `python -m eval.run_eval --dataset <dir>`.
- **Determinism was measured with cached model responses:** The determinism check (comparing Run 1 and Run 2) used the warm local `.cache/llm` cache; live uncached LLM calls can still vary slightly across repeated API invocations even at temperature `0.0`.
- **Small low-confidence calibration sample:** Most predictions score in `[0.8, 1.0]` (`229/229` on current dev run), leaving the `[0, 0.5)` and `[0.5, 0.8)` buckets unsampled on dev after the 2-column swap was eliminated.

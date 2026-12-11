# IntelliDocs Evaluation Report

<!-- GENERATED_EVAL_TABLES_START -->
### Headline Metrics

| Metric | Value | Detail |
|---|---|---|
| Document-type accuracy | 100.00% | 16/16 docs |
| Page classification accuracy | 100.00% | 20/20 pages |
| Document split accuracy (all / mixed) | 100.00% / 100.00% | 12/12 all; 2/2 mixed |
| Field accuracy (all slots incl. nulls) | 97.72% | 257/263 slots |
| Field Precision / Recall / F1 | 97.38% / 97.38% / 97.38% | TP=223, FP=6, FN=6 |
| Abstention accuracy (GT null) | 100.00% | 34/34 null fields |
| Hallucination rate (GT null) | 0.00% | 0/34 null fields |
| Line-item row P / R / F1 | 100.00% / 94.74% / 97.30% | 72/76 GT rows (pred 72) |
| Line-item cell accuracy | 95.13% | 449/472 cells in matched rows |
| Discovery Precision / Recall / F1 | 100.00% / 100.00% / 100.00% | TP=51/51 planted (pred 51) |
| Page-citation accuracy | 100.00% | 223/223 correct non-null fields |
| Guardrail rejections (true catches) | 0 (0 raw wrong) | False rejections=0 |
| Wrong values with `status=ok` | 5 | 2.19% of `ok` (5/228); 83.33% of wrong (5/6) |
| `needs_review` precision / recall | 100.00% / 14.29% | flagged=1, with_error=7 |

### Breakdown by Document Type

| Document Type | Slots | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| `bill_of_exchange` | 48/48 | 100.00% | 100.00% | 100.00% | 100.00% |
| `grn` | 32/33 | 96.97% | 96.55% | 96.55% | 96.55% |
| `invoice` | 113/114 | 99.12% | 98.94% | 98.94% | 98.94% |
| `purchase_order` | 64/68 | 94.12% | 93.55% | 93.55% | 93.55% |

### Breakdown by PDF Condition (Clean vs Noisy vs Hybrid)

| Condition | Slots | Accuracy | Precision | Recall | F1 | Mean s/doc | Mean s/page | OCR s/page | Classify s/page | Extract s/page |
|---|---|---|---|---|---|---|---|---|---|---|
| `clean` | 124/129 | 96.12% | 95.50% | 95.50% | 95.50% | 0.570 | 0.506 | 0.005 | 0.239 | 0.231 |
| `hybrid` | 18/19 | 94.74% | 92.86% | 92.86% | 92.86% | 13.142 | 6.571 | 5.980 | 0.456 | 0.120 |
| `noisy` | 115/115 | 100.00% | 100.00% | 100.00% | 100.00% | 21.492 | 16.716 | 16.138 | 0.373 | 0.186 |
| **overall** | 257/263 | 97.72% | 97.38% | 97.38% | 97.38% | 10.509 (med 6.888) | 8.407 (med 3.602) | 7.862 | 0.321 | 0.200 |

### Confidence Calibration Buckets

| Confidence Bucket | Count | Correct | Accuracy |
|---|---|---|---|
| `[0,0.5)` | 0 | 0 | N/A |
| `[0.5,0.8)` | 1 | 0 | 0.00% |
| `[0.8,1.0]` | 228 | 223 | 97.81% |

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
| `buyer_name` | 8/10 | 80.00% | 8 | 2 | 2 | 80.00% |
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
| `supplier_name` | 5/7 | 71.43% | 5 | 2 | 2 | 71.43% |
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
| `boe_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.633 |
| `boe_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 16.738 |
| `grn_clean_01.pdf` | clean | 1 | 1/1 | True | 90.91% | 90.00% | 0.558 |
| `grn_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 16.681 |
| `inv_clean_01.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.501 |
| `inv_clean_02.pdf` | clean | 1 | 1/1 | True | 100.00% | 100.00% | 0.552 |
| `inv_hybrid_multipage_01.pdf` | hybrid | 2 | 1/1 | True | 94.74% | 92.86% | 13.142 |
| `inv_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 16.040 |
| `mixed_clean_01.pdf` | clean | 4 | 3/3 | True | 95.74% | 94.74% | 1.730 |
| `mixed_noisy_01.pdf` | noisy | 5 | 3/3 | True | 100.00% | 100.00% | 83.428 |
| `po_clean_01.pdf` | clean | 1 | 1/1 | True | 88.24% | 87.50% | 0.583 |
| `po_noisy_01.pdf` | noisy | 1 | 1/1 | True | 100.00% | 100.00% | 17.558 |

**Total warnings emitted:** 22

| Warning Category | Count |
|---|---|
| `ambiguous_date` | 2 |
| `label_inconsistent` | 1 |
| `line_items_rows_without_cells` | 7 |
| `page_deskewed` | 8 |
| `page_rotated` | 4 |
<!-- GENERATED_EVAL_TABLES_END -->

## Failure Modes (from `eval/results/errors.csv`)

All **6** rows in [`eval/results/errors.csv`](file:///d:/Project/IntelliDocs/eval/results/errors.csv) fall into two distinct, non-fabricated categories (zero `missing`, zero `rejected_ungrounded`, and zero `hallucination` errors across all 34 GT `null` fields):

| Category | Count in `errors.csv` | Real Example (`errors.csv`) | Root Cause & Mitigation (Phase 8) |
|---|---|---|---|
| **Two-column stacked party headers** | **4** (`buyer_name`, `supplier_name` on `po_clean_01.pdf` and `mixed_clean_01.pdf`) | `po_clean_01.pdf`: `buyer_name` predicted `'Williams Inc'` vs `'Bryant, Higgins and Navarro'` (`conf=0.92`, `ok`); `mixed_clean_01.pdf`: `buyer_name` caught as `low_confidence` (`0.5764`) by `label_consistent=False`, while `supplier_name` stayed `ok` (`1.00`) | PyMuPDF row-major reading order flattens two side-by-side columns (`Buyer:` left, `Supplier / Vendor:` right) into `Buyer:\nSupplier / Vendor:\nName A\nName B` in text-only mode. **Mitigation:** group/order `WordBox` text by horizontal x-columns or pass rendered images when multi-column headers are detected. |
| **Ambiguous numeric dates kept raw** | **2** (`grn_clean_01.pdf` `grn_date`, `inv_hybrid_multipage_01.pdf` `invoice_date`) | `inv_hybrid_multipage_01.pdf`: predicted `'10/02/2026'` (`conf=0.92`, `ok`, warning `ambiguous_date`) vs GT `'2026-10-02'` | Both day and month are `<= 12` with no unambiguous dates (`> 12`) or `INR`/`USD` cues (`grn_clean_01` has no currency; `inv_hybrid_multipage_01` uses `EUR` with `MM/DD` ordering). Guardrails intentionally refused to guess `DD/MM` (which would invert `10/02/2026` to Feb 10). **Mitigation:** treat unresolved `ambiguous_date` on required date fields as a review trigger in Phase 8. |

*Secondary line-item observations (outside header `errors.csv`):* All **4** missed line-item rows (`72/76`) came from `inv_noisy_01.pdf` (`line_items_rows_without_cells: 4` on rotated/noisy table OCR), and all **23** missing cells in matched rows (`449/472`) were omitted `tax_rate` values (`None` vs `'10%'`) across the three international EUR invoices (`inv_clean_02.pdf`, `inv_hybrid_multipage_01.pdf`, `mixed_clean_01.pdf`).

## Manual Metric Recompute Walkthrough (`po_clean_01.pdf`)

Checking [`eval/dataset/ground_truth/po_clean_01.json`](file:///d:/Project/IntelliDocs/eval/dataset/ground_truth/po_clean_01.json) and `errors.csv` by hand:

1. **Ground-truth header slots:** `po_clean_01` has **17** schema fields (`16` non-null + `1` null field `incoterms`).
2. **Outcome per slot:**
   - `incoterms`: `None == None` -> **1** correct null abstention (`slot_correct += 1`, not counted in `TP/FP/FN`).
   - `buyer_name` & `supplier_name`: swapped non-null values -> **2** wrong non-null predictions (`FP = 2`, `FN = 2`).
   - Remaining 14 non-null fields (`po_number`, `po_date`, `buyer_address`, `supplier_address`, `bill_to`, `ship_to`, `delivery_date`, `payment_terms`, `currency`, `requisition_number`, `subtotal`, `tax_total`, `total_amount`, `approved_by`): all matched -> `TP = 14`, `slot_correct += 14`.
3. **By-hand formulas (Section 11.3):**
   - `field_accuracy = (14 + 1) / 17 = 15 / 17 = 0.8824` (**88.24%**).
   - `precision = TP / (TP + FP) = 14 / (14 + 2) = 14 / 16 = 0.8750` (**87.50%**).
   - `recall = TP / (TP + FN) = 14 / (14 + 2) = 14 / 16 = 0.8750` (**87.50%**).
   - `F1 = 2 * 0.8750 * 0.8750 / (0.8750 + 0.8750) = 0.8750` (**87.50%**).
   These match `per_file` for `po_clean_01.pdf` in `results.json` to the fourth decimal place.

## Determinism Check (Run 1 vs Run 2)

Re-running `python -m eval.run_eval` twice back-to-back with `MOCK_LLM=false` and the warm `.cache/llm` cache produced:
- `eval/results/errors.csv`: **byte-identical (`True`)**.
- All deterministic accuracy, F1, abstention, line-item, discovery, page-citation, calibration, and warning counts in `results.json` + `per_file`: **100% identical (`True`)**.
- Wall-clock OCR timing varied slightly across runs as expected (`10.713s` vs `10.509s` mean per document).

## Limitations

- **Synthetic development dataset (no held-out split):** All 12 PDFs were synthetically generated (`reportlab` + `faker` + seeded OpenCV image noise) and used iteratively during Phases 1–6 development. Consequently, these headline scores (`97.72%` slot accuracy, `97.38%` F1, `100.00%` doc/page/split accuracy) are **optimistic** and should not be interpreted as generalized performance on unseen real-world enterprise templates.
- **Tiny calibration sample outside `[0.8, 1.0]`:** Because only 1 prediction landed in `[0.5, 0.8)` (`0/1` — the `buyer_name` swap caught by `label_consistent=False`) and `0` in `[0, 0.5)`, calibration reliability in low-confidence buckets is undersampled here; meanwhile `5/6` errors fell in `[0.8, 1.0]`, giving `needs_review` `100.00%` precision (`1/1`) but `14.29%` recall (`1/7` documents with field or line-item errors).
- **Zero held-out evaluation can be remedied anytime** by passing an unseen folder with `python -m eval.run_eval --dataset <dir>`.

# Phase 7 — Evaluation & Error Analysis — Report

## 1. What was built

- Implemented [`eval/run_eval.py`](file:///d:/Project/IntelliDocs/eval/run_eval.py) (`python -m eval.run_eval`) supporting `--dataset <dir>` (default [`eval/dataset`](file:///d:/Project/IntelliDocs/eval/dataset)), running the real pipeline (`MOCK_LLM=false`), matching predicted documents to ground truth by page-set **Jaccard similarity**, comparing normalized field/line-item/discovered values per Section 11.2, and computing every Section 11.3 metric.
- Generated full baseline artifacts in [`eval/results/results.json`](file:///d:/Project/IntelliDocs/eval/results/results.json), [`eval/results/baseline_results.json`](file:///d:/Project/IntelliDocs/eval/results/baseline_results.json), [`eval/results/errors.csv`](file:///d:/Project/IntelliDocs/eval/results/errors.csv), [`docs/EVALUATION_REPORT.md`](file:///d:/Project/IntelliDocs/docs/EVALUATION_REPORT.md), and [`docs/baseline_summary.md`](file:///d:/Project/IntelliDocs/docs/baseline_summary.md).
- Added offline metric & matching unit tests in [`tests/test_eval.py`](file:///d:/Project/IntelliDocs/tests/test_eval.py) verifying hand-computed formulas on synthetic 2-file fixtures, `--dataset` extensibility, and report prose preservation.

## 2. Why it exists

Without a repeatable scorecard, it is impossible to tell whether changing a prompt, threshold, or OCR step actually improves accuracy or quietly breaks something else (**regression**). Phase 7 turns our 12 ground-truth JSONs into an automated scoreboard (**baseline**) before Phase 8 makes any optimization or accuracy improvements. It measures not just accuracy, but **precision/recall/F1**, **hallucination rate** (how often `null` fields get guessed), **confidence calibration** (whether high confidence means high accuracy), **`needs_review` precision**, and per-stage **latency**.

## 3. How it works

1. **Document matching (`match_documents_by_jaccard`):** Pairs predicted documents to ground-truth documents 1-to-1 using page-set overlap (`|pred ∩ gt| / |pred ∪ gt| >= 0.5`).
2. **Normalized comparison (`compare_field_values`):**
   - **Amounts / decimals / percent:** parsed with `parse_amount`, passing if `|pred - gt| <= 0.01` using exact `Decimal` arithmetic.
   - **Dates:** parsed into ISO `YYYY-MM-DD`; intentionally un-disambiguated raw dates (`07/01/2026`, `10/02/2026`) do not match `'2026-01-07'` / `'2026-10-02'`.
   - **IDs:** reduced to casefolded alphanumerics with OCR look-alike mapping (`O/0`, `I/l/1`, `S/5`, `B/8`).
   - **Names, addresses & descriptions:** compared using `rapidfuzz.fuzz.ratio >= 90` after whitespace normalization.
3. **Line items & discovery (`match_line_items`, `match_discovered_fields`):**
   - Matches line items greedily by fuzzy `description` (`>= 75`) plus exact `amount` (`<= 0.01`) or GRN `received_quantity`, then checks every GT cell inside matched rows.
   - Compares `discovered_fields` against planted GT extras with snake/camel-agnostic normalized keys (`e_way_bill_no` / `eway_bill_number`).
4. **Outputs & report preservation:** Writes `results.json` (plus `baseline_results.json` with `--save-baseline`), writes `errors.csv` (`file, doc_type, field, expected, predicted, confidence, status, evidence`), and updates only the `<!-- GENERATED_EVAL_TABLES_START/END -->` block in `docs/EVALUATION_REPORT.md` so hand-written Failure Modes, Limitations, and Walkthrough sections remain intact across reruns.

**Real example from `po_clean_01.pdf` (`purchase_order`):** out of `17` GT header slots (`16` non-null + `1` null `incoterms`), `14` non-null matched (`TP=14`), `1` null abstained cleanly (`15/17 = 88.24%` accuracy), and the swapped `buyer_name`/`supplier_name` pairs produced `FP=2, FN=2` (`Precision = Recall = F1 = 14/16 = 87.50%`), logged verbatim in `errors.csv`.

## 4. Evidence it works

### A. Real-model Baseline & Determinism Check (`MOCK_LLM=false`, warm cache)

```text
Run 1: $env:MOCK_LLM="false"; .\.venv\Scripts\python.exe -m eval.run_eval --save-baseline
=== IntelliDocs Evaluation Complete ===
Dataset: eval\dataset (12 PDFs, 16 GT docs)
Doc Type Acc:    100.00% (16/16)
Page Class Acc:  100.00% (20/20)
Split Acc:       100.00% (mixed: 100.00%)
Field Acc / F1:  97.72% / 97.38% (P=97.38%, R=97.38%)
Abstain / Halluc:100.00% / 0.00%
Line-Item F1:    97.30% | Cell Acc: 95.13%
Discovery P/R/F1:100.00% / 100.00% / 100.00%
Page Cite Acc:   100.00%
Wrong w/ ok:     5/228 ok | needs_review P=100.00%
Errors written:  6 rows -> eval\results\errors.csv
Results written: eval\results\results.json
Report updated:  docs\EVALUATION_REPORT.md

Run 2 determinism verification against Run 1:
errors.csv byte-identical: True
  section classification_and_splitting: identical=True
  section fields: identical=True
  section line_items: identical=True
  section discovery: identical=True
  section page_citation: identical=True
  section guardrails_and_calibration: identical=True
  section warnings: identical=True
  per_file (excluding wall-clock processing_s): identical=True
  run1 total mean_s_per_doc=10.7127s vs run2=10.509s
```

### B. Full Offline Test Suite (`MOCK_LLM=true`)

Run after all Phase 7 edits (`pytest -v`): **41 passed** (38 existing tests + 3 new tests in `tests/test_eval.py`). *(See Owner Review Checklist to re-run.)*

## 5. Decisions, trade-offs and deviations

- **Strict ambiguity grading for unresolved dates:** Keeping `'07/01/2026'` and `'10/02/2026'` marked wrong against ISO GT in `eval/run_eval.py` (instead of coercing `DD/MM`) gives an honest measure of ambiguity impact (`97.72%` vs optimistic `98.48%`).
- **`Decimal` arithmetic inside `compare_field_values`:** Binary `float` subtraction failed `123323.41 - 123323.40 <= 0.01` due to `0.010000000009313226` rounding noise; `Decimal` comparison keeps `<= 0.01` exact (caught immediately by `tests/test_eval.py`).
- **Marker-bounded table injection in `EVALUATION_REPORT.md`:** Preserves manual failure-mode analysis across re-runs of `eval/run_eval.py`.

## 6. Known limitations

- Evaluation uses the 12 synthetic PDFs from development (no held-out split); see the `Limitations` section of [`docs/EVALUATION_REPORT.md`](file:///d:/Project/IntelliDocs/docs/EVALUATION_REPORT.md).
- Confidence buckets below `0.8` only contain 1 sample (`[0.5, 0.8): 0/1`, `[0, 0.5): 0`), limiting calibration signal on low-confidence regimes.
- Zero prompts, weights, or thresholds were tuned in Phase 7 so [`eval/results/baseline_results.json`](file:///d:/Project/IntelliDocs/eval/results/baseline_results.json) stays an untouched baseline for Phase 8.

## 7. Owner review checklist

1. Re-run the offline unit tests (`MOCK_LLM=true`, should show **41 passed**):
   ```powershell
   $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
   ```
2. Run the evaluation harness on the default 12-PDF dataset with `MOCK_LLM=false`:
   ```powershell
   $env:MOCK_LLM="false"; .\.venv\Scripts\python.exe -m eval.run_eval
   ```
   Confirm `Field Acc / F1: 97.72% / 97.38%`, `Abstain / Halluc: 100.00% / 0.00%`, `Line-Item F1: 97.30%`, `Discovery: 100.00%`, and `6` rows in `eval/results/errors.csv`.
3. Open [`eval/results/errors.csv`](file:///d:/Project/IntelliDocs/eval/results/errors.csv), [`docs/EVALUATION_REPORT.md`](file:///d:/Project/IntelliDocs/docs/EVALUATION_REPORT.md), and [`docs/baseline_summary.md`](file:///d:/Project/IntelliDocs/docs/baseline_summary.md), and trace the manual `po_clean_01.pdf` F1 recompute (`14/16 = 87.50%`).

## 8. Questions you should now be able to answer

1. **Why can a wrong non-null prediction lower BOTH Precision AND Recall under Section 11.3?**
   When ground truth says `buyer_name = "Bryant, Higgins and Navarro"` and the model predicts `"Williams Inc"`, that prediction is counted as a False Positive (spurious wrong answer) AND as a False Negative (failed to extract the true value).
2. **What is the difference between Abstention Accuracy and F1?**
   `F1` evaluates non-null extractable values, whereas Abstention Accuracy specifically tests how often the system correctly outputs `null` on fields whose ground truth is `null` (`34/34 = 100%`, meaning `0%` hallucination).
3. **Why is our baseline `needs_review` precision `100%` while recall is only `14.29%`?**
   Only `1` document (`mixed_clean_01.pdf` Doc 1) was flagged `needs_review=True` (via `label_consistent=False`) and it truly contained an error (`1/1 = 100%`), whereas the other `6` document instances with date ambiguities, stacked-header swaps, or missing line items stayed `status=ok` / `needs_review=False` (`1/7 = 14.29%`).

## 9. Glossary (new terms in this phase)

- **Baseline:** A saved, untouched benchmark snapshot recorded before making improvements so later tuning changes can be measured objectively against it.
- **Jaccard similarity:** Set overlap ratio `|A ∩ B| / |A ∪ B|`, used here to pair predicted page groups with ground-truth documents (`>= 0.5`).
- **Confidence calibration:** How well predicted confidence scores align with actual accuracy (well-calibrated systems are much more accurate in `[0.8, 1.0]` than in `[0.5, 0.8)`).
- **Determinism:** Running the exact same code and inputs multiple times produces identical predictions, error rows, and metric counts.

## 10. Next phase preview

**Phase 8 — Targeted Error Analysis, Improvements & Second Pass:** analyzes the baseline failure modes in [`docs/baseline_summary.md`](file:///d:/Project/IntelliDocs/docs/baseline_summary.md) and [`eval/results/errors.csv`](file:///d:/Project/IntelliDocs/eval/results/errors.csv) (2-column stacked party headers, `inv_noisy_01` table extraction, EUR `tax_rate` cell misses, OCR latency, and `needs_review` recall), applies targeted general engineering improvements, re-runs `eval.run_eval`, and compares before/after deltas against `baseline_results.json`.

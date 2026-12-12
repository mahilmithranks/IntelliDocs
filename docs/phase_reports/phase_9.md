# Phase 9 — Final Unseen Test Set, Documentation & Demo — Report

## 1. What was built

- **Final unseen test set (`eval/test_final/`, `eval/results/test_final_results.json`):** Generated 12 brand-new PDFs with `--seed 9000` (Layout `"C"` variants and fresh noise) and evaluated them **once** with the frozen Phase 8 pipeline (`99.62%` field accuracy, `99.57%` F1, `100.00%` line-item row F1, `0.00%` hallucination rate). No code or prompts were tuned afterwards.
- **Ground-truth generator corrections (`scripts/generate_samples.py`, `scripts/build_dataset.py`):** Fixed ground truth to record only what is actually printed (`tax_rate: null` when Layout B omits the Tax column, and `_truncate_table_text` matching ReportLab's `"1 damaged..."` cell ellipsis on Layout C GRNs). Regenerated **only** the dev and hold-out ground-truth JSONs (`--gt-only`), verifying all 24 existing PDFs remained **byte-identical** and historical baseline files stayed untouched.
- **12-PDF demo script & outputs (`scripts/run_demo.py`, `demo/outputs/*.json`, `demo/DEMO.md`):** Built `run_demo.py` to process all 12 development PDFs, save clean JSON responses to `demo/outputs/`, and summarize file types, counts, `needs_review` flags, and timings in `demo/DEMO.md`.
- **Project & architecture documentation (`README.md`, `docs/ARCHITECTURE.md`, `docs/EVALUATION_REPORT.md`):** Wrote a complete Windows + Python 3.10 setup/quickstart `README.md` with `curl.exe --noproxy "*"` examples, a `<= 2`-page architecture note (`52` lines, `1,066` words) explaining design trade-offs and deviations, and the finalized evaluation report covering dev, hold-out, and final unseen results plus real `errors.csv` failure modes.
- **Automated doc-sync test (`tests/test_eval.py`):** Added `test_docs_headline_numbers_match_results_json` to assert that headline metrics in `README.md` and `docs/EVALUATION_REPORT.md` match `eval/results/results.json` verbatim.

## 2. Why it exists

- **Unbiased final measurement (Requirement 4b):** Because both **dev** (`eval/dataset/`) and **hold-out** (`eval/holdout/`) were inspected during Phase 8 engineering, evaluating a third **final unseen set** (`eval/test_final/`, `--seed 9000`) exactly once proves the system generalizes without hidden overfitting.
- **Honest ground truth:** Penalizing a non-hallucinating model for not predicting `tax_rate: 10%` on PDFs that never print a Tax column (`Layout B`) or `"seal"` when ReportLab physically clipped it to `"1 damaged..."` distorts cell-accuracy and `needs_review` metrics.
- **Deliverables D3, D4, D5 & quickstart (Section 12):** A stranger opening the repo needs a runnable setup guide (`README.md`), a concise architecture overview (`docs/ARCHITECTURE.md`), honest evaluation findings (`docs/EVALUATION_REPORT.md`), and reproducible sample outputs (`demo/`).

## 3. How it works

1. **Final unseen test run:** `python -m scripts.build_dataset --seed 9000 --out eval/test_final` generates 12 unseen PDFs and ground-truth JSONs, then `python -m eval.run_eval --dataset eval/test_final ...` runs the frozen pipeline once and saves `eval/results/test_final_results.json`.
2. **Ground-truth-only regeneration (`--gt-only`):** `scripts/build_dataset.py` writes temporary PDFs into `tempfile.TemporaryDirectory()` so `generate_samples.py` computes exact cell widths (`_truncate_table_text`) and omits unprinted Layout B `tax_rate` values while writing **only** `ground_truth/*.json`. A SHA-256 hash check before and after confirms `24/24` existing PDFs did not change by a single byte.
   - *Tiny example:* In `eval/dataset/ground_truth/inv_clean_02.json`, Layout B's 3 line items changed from `"tax_rate": "10%"` to `"tax_rate": null`; in `eval/holdout/ground_truth/grn_clean_01.json`, row 0 `"remarks"` changed from `"1 damaged seal"` to `"1 damaged..."`.
3. **Demo & documentation sync:** `python -m scripts.run_demo` saves 12 `ExtractionResponse` JSONs into `demo/outputs/` and writes `demo/DEMO.md`. Every metric in `README.md` and `docs/EVALUATION_REPORT.md` is verified programmatically against `eval/results/results.json` by `pytest`.

## 4. Evidence it works

- **PDF byte-identity & ground-truth regeneration:**
  ```text
  All 24 existing PDFs byte-identical: True
  Verified generated PDF text & pixels match existing PDFs 100%.
  ```
- **Final unseen set (`eval/test_final/`, evaluated once):**
  ```text
  === IntelliDocs Evaluation Complete ===
  Dataset: eval\test_final (12 PDFs, 16 GT docs)
  Doc Type Acc:    100.00% (16/16)
  Page Class Acc:  100.00% (20/20)
  Split Acc:       100.00% (mixed: 100.00%)
  Field Acc / F1:  99.62% / 99.57% (P=99.57%, R=99.57%)
  Abstain / Halluc:100.00% / 0.00%
  Line-Item F1:    100.00% | Cell Acc: 99.16%
  Discovery P/R/F1:100.00% / 100.00% / 100.00%
  Page Cite Acc:   100.00%
  Wrong w/ ok:     1/235 ok | needs_review P=50.00%
  ```
- **Updated Dev (`eval/dataset/`) & Hold-out (`eval/holdout/`) after ground-truth corrections:**
  - Dev: Field Acc `99.24%` (`99.13%` F1), Line-Item F1 `100.00%` (`76/76`), Cell Acc `95.40% -> 100.00%` (`477/477`), `needs_review` P/R `100.00% / 100.00%` (`2/2`).
  - Hold-out: Field Acc `98.10%` (`97.87%` F1), Line-Item F1 `97.37%` (`74/76`), Cell Acc `98.96% -> 99.59%` (`480/482`), `needs_review` P/R `100.00% / 100.00%` (`6/6`).
- **Demo run (`scripts.run_demo`):** Wrote `12` JSON files in `demo/outputs/` and `demo/DEMO.md`.
- **Full offline test suite (`MOCK_LLM=true`):**
  ```text
  $ $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
  ================== 45 passed, 1 warning in 117.52s (0:01:57) ==================
  ```

## 5. Decisions, trade-offs and deviations

- **Evaluated `eval/test_final/` before applying Part B ground-truth fixes:** Running `--seed 9000` first against the untouched existing generator and frozen code preserved strict single-shot final evaluation (`99.16%` cell accuracy reflects 4 raw pre-fix cell slots), while Part B updated only dev and hold-out ground-truth JSONs without modifying any existing PDF or historical baseline.
- **Included `curl.exe --noproxy "*"` in `README.md`:** Windows environments with corporate/local proxy env vars or PowerShell's `curl` alias fail with `Invoke-WebRequest` syntax errors; using `curl.exe --noproxy "*"` guarantees localhost API examples work reliably on Windows.

## 6. Known limitations

- **Synthetic test sets:** Dev, hold-out, and final unseen PDFs all come from the seeded ReportLab/OpenCV generator rather than real-world scans; real documents with handwriting, merged cells, or heavy stamps remain untested.
- **Trailing punctuation on noisy OCR strings (`eval/test_final/`):** The single header error on the final unseen set (`mixed_noisy_01.pdf`, `tenor`: `'120 days after sight.'` vs `'120 days after sight'`) stems from a trailing period on an OCR scan.
- **Cold vs warm latency:** Warm-cache evaluation averages `7.437s/doc` (dev) and `8.641s/doc` (hold-out), whereas cold uncached Gemini calls on `eval/test_final/` averaged `55.854s/doc`.

## 7. Owner review checklist

1. Confirm historical baselines are untouched:
   ```powershell
   git diff eval/results/baseline_results.json docs/baseline_summary.md eval/results/holdout_baseline.json
   ```
   (Expected: empty output.)
2. Read [`README.md`](../../README.md), [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md) (`<= 2` pages), [`docs/EVALUATION_REPORT.md`](../EVALUATION_REPORT.md), and [`demo/DEMO.md`](../../demo/DEMO.md), and verify `demo/outputs/` contains 12 `.json` files.
3. Run the offline test suite (including the doc-sync assertion):
   ```powershell
   $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
   ```
   (Expected: `45 passed`.)

## 8. Questions you should now be able to answer

1. **Why do we evaluate a third `eval/test_final/` dataset (`--seed 9000`) only once after Phase 8?**
   Because dev and hold-out were inspected while tuning Phase 8; a single untouched final test set measures true unseen generalization without post-hoc selection bias.
2. **Why did we keep `eval/results/baseline_results.json` and `eval/results/holdout_baseline.json` untouched when fixing ground-truth bugs?**
   Historical snapshots preserve the exact before/after record for Phase 8; modifying them would rewrite history instead of cleanly documenting ground-truth corrections separately.
3. **Why did IntelliDocs call `google-genai` and `chromadb` directly instead of wrapping them in LangChain?**
   Direct calls give exact control over Gemini's native `response_schema`, multimodal image byte hashing for disk caching, JSON/empty-cell repair retries, and `debug=true` prompt inspection.
4. **Why does `README.md` use `curl.exe --noproxy "*"` instead of `curl`?**
   In Windows PowerShell, `curl` is an alias for `Invoke-WebRequest` (which breaks `-F` multipart flags), and `--noproxy "*"` prevents proxy variables from intercepting `localhost`.

## 9. Glossary (new terms in this phase)

- **Final unseen set (test set):** A dataset generated and evaluated exactly once after all development and tuning stop, giving an unbiased estimate of real-world generalization.
- **Ground-truth correction:** Fixing bugs in the benchmark labels themselves (such as unprinted columns or clipped text) while verifying the input PDFs do not change.
- **Doc-sync test:** An automated `pytest` check that reads numbers from a canonical JSON output (`eval/results/results.json`) and verifies markdown reports (`README.md`, `docs/EVALUATION_REPORT.md`) match it.

## 10. Next phase preview

**Phase 10 — Tests & clean-clone verification:** Audit test coverage across every module, freeze exact dependency versions into `requirements.lock.txt`, and verify from a brand-new clone and virtual environment on Windows/Python 3.10 that the README quickstart runs end-to-end with zero undocumented steps.

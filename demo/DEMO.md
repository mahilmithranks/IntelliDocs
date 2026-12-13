# IntelliDocs Demo Outputs

Generated across all 12 development PDFs (`eval/dataset/pdfs/`) using `gemini/gemini-2.5-flash` from `Phase-11` commit `d68b7ef` (with all Phase 10/11 code, prompt, and guardrail updates).

## How to Reproduce

From the repository root on Windows (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
python -m scripts.run_demo
```

To exercise the demo completely offline without a Gemini API key (regex-based deterministic stub):

```powershell
$env:MOCK_LLM="true"
python -m scripts.run_demo
```

Each PDF's full structured response is saved to `demo/outputs/<stem>.json`.

## Sample Run Summary

| File | Expected Types | Detected Types | Fields Extracted | `needs_review` | Seconds |
|---|---|---|---|---|---|
| [`boe_clean_01.pdf`](../eval/dataset/pdfs/boe_clean_01.pdf) | bill_of_exchange | bill_of_exchange | 15/16 (+3 disc, 0 rows) | `False` | 0.671 |
| [`boe_noisy_01.pdf`](../eval/dataset/pdfs/boe_noisy_01.pdf) | bill_of_exchange | bill_of_exchange | 14/16 (+3 disc, 0 rows) | `False` | 15.798 |
| [`grn_clean_01.pdf`](../eval/dataset/pdfs/grn_clean_01.pdf) | grn | grn | 10/11 (+3 disc, 4 rows) | `True` | 0.424 |
| [`grn_noisy_01.pdf`](../eval/dataset/pdfs/grn_noisy_01.pdf) | grn | grn | 10/11 (+3 disc, 4 rows) | `False` | 15.477 |
| [`inv_clean_01.pdf`](../eval/dataset/pdfs/inv_clean_01.pdf) | invoice | invoice | 18/19 (+4 disc, 4 rows) | `False` | 0.473 |
| [`inv_clean_02.pdf`](../eval/dataset/pdfs/inv_clean_02.pdf) | invoice | invoice | 14/19 (+3 disc, 3 rows) | `False` | 0.421 |
| [`inv_hybrid_multipage_01.pdf`](../eval/dataset/pdfs/inv_hybrid_multipage_01.pdf) | invoice | invoice | 14/19 (+3 disc, 10 rows) | `True` | 6.974 |
| [`inv_noisy_01.pdf`](../eval/dataset/pdfs/inv_noisy_01.pdf) | invoice | invoice | 17/19 (+4 disc, 4 rows) | `False` | 8.886 |
| [`mixed_clean_01.pdf`](../eval/dataset/pdfs/mixed_clean_01.pdf) | invoice, purchase_order, grn | invoice, purchase_order, grn | 38/47 (+9 disc, 19 rows) | `False` | 1.732 |
| [`mixed_noisy_01.pdf`](../eval/dataset/pdfs/mixed_noisy_01.pdf) | invoice, bill_of_exchange, purchase_order | invoice, bill_of_exchange, purchase_order | 48/52 (+10 disc, 19 rows) | `False` | 55.064 |
| [`po_clean_01.pdf`](../eval/dataset/pdfs/po_clean_01.pdf) | purchase_order | purchase_order | 16/17 (+3 disc, 4 rows) | `False` | 0.440 |
| [`po_noisy_01.pdf`](../eval/dataset/pdfs/po_noisy_01.pdf) | purchase_order | purchase_order | 15/17 (+3 disc, 5 rows) | `False` | 9.098 |

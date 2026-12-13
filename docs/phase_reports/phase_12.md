# Phase 12 — Optional React UI — Report

## 1. What was built

- Created a clean, single-page **React + Vite** extraction inspector in [`frontend/`](../../frontend) using only `react` and `react-dom` (plus Vite tooling) and committed [`frontend/package-lock.json`](../../frontend/package-lock.json):
  - [`frontend/vite.config.js`](../../frontend/vite.config.js): Proxies `/extract` (`360,000 ms` / 6-minute socket and proxy timeouts) and `/health` to `http://127.0.0.1:8000`, avoiding CORS issues and keeping [`app/main.py`](../../app/main.py) completely untouched.
  - [`frontend/src/utils/extractApi.js`](../../frontend/src/utils/extractApi.js): Handles `fetchHealth`, `extractPdf` with a `6`-minute `AbortController` timeout, HTTP `400`/`413`/`429`/`502`/`504` error formatting surfacing `request_id`, colour-coded confidence classification (`green >= 0.80`, `amber 0.50–0.79`, `red < 0.50` or `missing`), and line-item `checks` warning translation.
  - [`frontend/src/components/DropZone.jsx`](../../frontend/src/components/DropZone.jsx) & [`frontend/src/App.jsx`](../../frontend/src/App.jsx): Drag-and-drop + PDF file picker, live API `/health` badge, busy state with live elapsed seconds + `Cancel` button, run summary bar (`request_id`, pages, documents, total seconds, stage timings), **Download JSON** button, and collapsible **Raw JSON Response** panel.
  - [`frontend/src/components/DocumentCard.jsx`](../../frontend/src/components/DocumentCard.jsx), [`FieldsTable.jsx`](../../frontend/src/components/FieldsTable.jsx), [`LineItemsTable.jsx`](../../frontend/src/components/LineItemsTable.jsx), & [`ValidationPanel.jsx`](../../frontend/src/components/ValidationPanel.jsx): Displays `document_type`, `type_confidence`, page list with mode (`text`/`image`), `needs_review` badge, alerts (`warnings`, `missing_required_fields`, `low_confidence_fields`, `rejected_fields`), separate Schema Fields and Discovered Fields tables with evidence text (no image overlay/bbox drawing), Line Items table with per-row confidence and row warnings, and grouped Validation Checks (`Passed`, `Failed`, `Not checked`).
- Updated [`.gitignore`](../../.gitignore) (`node_modules/`, `dist/`), [`README.md`](../../README.md) (`## Web UI`), and [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md).

## 2. Why it exists

While reviewers can call `POST /extract` from PowerShell or Swagger UI, visually inspecting multi-document results (`needs_review` badges, missing/rejected fields, confidence color coding, row-level warnings, validation arithmetic, and evidence snippets) is much faster in a dedicated browser workbench—satisfying Section 17 without modifying any backend extraction, guardrail, or evaluation logic.

## 3. How it works

1. User starts Uvicorn (`http://127.0.0.1:8000`) and Vite (`http://localhost:5173`).
2. On mount, `App` calls `GET /health` via the Vite proxy and displays `API Online · gemini-2.5-flash` (or `API Offline`).
3. Dropping or choosing a `.pdf` sends `POST /extract` (`multipart/form-data`) via Vite's same-origin proxy with a 6-minute client and proxy timeout while counting elapsed seconds (`...s elapsed`).
4. On HTTP `200`, `App` renders the top run summary bar, document cards (`DocumentCard`), colour-coded field/discovered/line-item tables with quoted `evidence` strings, validation check badges, JSON download (`<stem>_extracted.json`), and collapsible raw JSON. On HTTP `400`/`413`/`429`/`502`/`504`, `formatApiError` displays the status code, message, and server `request_id`.

## 4. Evidence it works

- **Toolchain & production build:**
  - `node -v` -> `v22.22.2`; `npm -v` -> `11.3.0`.
  - `npm run build` in `frontend/` -> `vite v6.4.6 building for production... 35 modules transformed -> dist/assets/index-*.js` (`0` errors).
- **Live end-to-end Chrome browser run (`http://localhost:5173/` against live `uvicorn` on `127.0.0.1:8000`):**
  - Health badge showed `API Online · gemini-2.5-flash` (`GET /health -> 200 OK`).
  - **Clean digital PDF ([`inv_clean_01.pdf`](../../eval/dataset/pdfs/inv_clean_01.pdf)):** `request_id=3df64ae7e2fe`, `Total time: 2.91s`, `document_type=invoice` (`Type conf: 0.93`, green), `Pages: p.1 (text)`, review badge **`Review OK`**, `invoice_number='INV/26-4754'` (`conf 1.00` green, evidence `Tax Invoice #: INV/26-4754`), `total_amount='₹1,23,323.40'` (`conf 1.00`, evidence `Total Amount: ₹1,23,323.40`), `4` discovered fields, `4` line items, `4 passed · 0 failed · 0 not checked`, `Download JSON` and collapsible `Raw JSON Response` (`18,525` chars) verified; zero console/CORS errors.
  - **Scanned noisy PDF ([`inv_noisy_01.pdf`](../../eval/dataset/pdfs/inv_noisy_01.pdf)):** Observed busy indicator (`Extracting inv_noisy_01.pdf… 35s elapsed`), `request_id=cd359f288676`, `Total time: 39.70s` (`preprocess=36091ms, classify=2072ms, extract=1350ms, guardrails=151ms`), `document_type=invoice` (`Type conf: 0.92`, green), `Pages: p.1 (image)`, review badge **`Review OK`**, `1` warning (`Page 1 was deskewed by -7.00 degrees`), `invoice_number='INV/26-1949'` (`conf 1.00`, evidence `Tax Invoice #: INV/26-1949`), `total_amount='89,339.40'` (`conf 0.99`, evidence `Total Amount: ₹89,339.40`), `2` missing fields (`due_date`, `discount_total` at `0.00` red), `4` discovered fields, `4` line items (`0.99`, `None` row warnings), `3 passed · 0 failed · 0 not checked`; zero console/CORS errors.
- **Full backend test suite (`MOCK_LLM=true`):** `$env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v` -> **`57 passed, 1 warning in 427.80s (0:07:07)`**.

## 5. Decisions, trade-offs and deviations

- **Vite dev proxy instead of FastAPI CORS middleware:** Proxying `/extract` (`360s` timeout) and `/health` from port `5173` to `127.0.0.1:8000` gave same-origin requests with zero console/CORS errors and kept `app/` completely untouched as requested. Trade-off: serving `frontend/dist` standalone from another origin in production would require reverse-proxy routing or explicit CORS origins.
- **Evidence text instead of `bbox` page overlay (planned Phase 12 deviation from Section 17):** Rendering `bbox` coordinates onto client-side previews of rotated/deskewed/cropped input PDFs produces misaligned highlights unless the server also returns corrected page PNGs; showing the verbatim `evidence` quote keeps verification accurate without storing or streaming page images.

## 6. Known limitations

- No automated frontend unit/browser test suite (`Vitest`/`Playwright`) was added; UI behavior was verified via production `npm run build` and live Chrome end-to-end uploads.
- `vite preview` does not proxy API routes automatically like `vite dev` without custom server proxy wiring or reverse-proxy config.

## 7. Owner review checklist

1. Start API + UI from two PowerShell terminals:
   ```powershell
   # Terminal 1
   .\.venv\Scripts\Activate.ps1; python -m uvicorn app.main:app --reload
   # Terminal 2
   cd frontend; npm run dev
   ```
2. Open `http://localhost:5173/`, upload [`eval/dataset/pdfs/inv_clean_01.pdf`](../../eval/dataset/pdfs/inv_clean_01.pdf) or [`eval/dataset/pdfs/inv_noisy_01.pdf`](../../eval/dataset/pdfs/inv_noisy_01.pdf), inspect colour-coded confidences, evidence snippets, validation checks, and click **Download JSON**.
3. Run offline backend tests & production UI build:
   ```powershell
   $env:MOCK_LLM="true"; .\.venv\Scripts\python.exe -m pytest -v
   cd frontend; npm run build
   ```

## 8. Questions you should now be able to answer

1. **Why does the UI use a Vite dev proxy instead of direct cross-origin requests to port `8000`?**
   Same-origin `/health` and `/extract` proxying eliminates browser preflight/CORS complexity in development and keeps backend FastAPI configuration unchanged, while explicit `360s` proxy timeouts protect slow scanned PDF uploads.
2. **Why display `evidence` text instead of drawing `bbox` overlays on the uploaded PDF?**
   For rotated, cropped, and deskewed scans, `bbox` coordinates lie on the preprocessed image rather than the raw PDF page, so verbatim evidence strings remain directly comparable by eye.

## 9. Glossary (new terms in this phase)

- **Vite dev proxy:** Development HTTP forwarding rule in `vite.config.js` that routes same-origin browser calls (`/extract`, `/health`) directly to FastAPI (`127.0.0.1:8000`).
- **`AbortController`:** Browser Web API object paired with a `360,000 ms` timer to cancel in-flight `fetch` uploads cleanly on user Cancel or 6-minute timeout.


# Phase 1 — Sample data and ground truth — Report

## 1. What was built
- Added Phase 1 Python packages (`reportlab`, `faker`, `pymupdf`, `opencv-python-headless`, `numpy`, `pillow`) to `requirements.txt` and installed them into `.venv`.
- Created `scripts/generate_samples.py` to draw clean business PDFs (**Invoices**, **Purchase Orders**, **GRNs**, and **Bills of Exchange**) in two distinct layouts (`A` Indian/GST and `B` International/USD/EUR) while simultaneously emitting exact **ground-truth** JSON.
- Created `scripts/make_noisy.py` to turn clean PDFs into **image-only PDFs** with realistic scan degradations (90°/180° rotation, small skew tilt, perspective warp, scanner borders, blur, speckle/Gaussian noise, contrast loss, and JPEG artifacts).
- Created `scripts/build_dataset.py` to generate the exact 12 PDFs in `eval/dataset/pdfs/` and 12 ground-truth JSONs in `eval/dataset/ground_truth/`.
- Added `tests/test_dataset.py` to verify file presence, JSON schema, intentional `null` fields, arithmetic consistency, and clean vs. image-only text layers.

## 2. Why it exists
You cannot measure extraction accuracy without knowing the exact right answer for every document—this known answer key is called **ground truth**. Collecting and hand-labelling dozens of real invoices and bills of exchange takes hours and introduces human typos. Generating synthetic documents with a fixed **seed** (a starting number that makes random generators produce the exact same names, numbers, and noise every time you re-run) gives us 100% accurate ground truth automatically, and intentionally leaving a few optional fields blank (`null`) lets us test whether our AI later resists guessing missing data. Degrading half the dataset into image-only scans lets us prove the system handles noisy real-world inputs, not just pristine digital PDFs.

*(Satisfies Requirements **1a**, **4b**, and deliverable **D3**.)*

## 3. How it works
1. **Clean generation (`scripts/generate_samples.py`):**
   - Uses `Faker` + Python's `random.Random(seed)` to generate realistic company names, addresses, tax IDs (15-character Indian **GSTIN** or VAT/EIN), dates, and item rows with exact arithmetic (`quantity * unit_price == amount`, `subtotal + tax_total - discount_total + shipping_charges == total_amount`, and GRN `accepted + rejected == received`).
   - Uses `reportlab` (with Windows `SegoeUI` TTF font so the Rupee symbol `₹` renders cleanly) to draw two distinct layouts (`A` and `B`) with different label wordings (e.g., `"Tax Invoice #"` vs `"Inv No.:"`), different table column orders, Indian lakh-comma vs. international formatting, and 1-page or 2-page continuation layouts.
   - Emits normalized **ISO dates** (`YYYY-MM-DD`), plain decimal strings (e.g., `"123323.40"`), currency codes, `null` for omitted fields, plus `field_pages` and `line_item_pages`.
2. **Noise simulation (`scripts/make_noisy.py`):**
   - Renders each clean PDF page to pixels at 200 **DPI** (dots per inch — image resolution) using `pymupdf`.
   - Applies OpenCV/NumPy degradations per page (`PageNoiseProfile`): slight perspective warp, 3.5°–7° **skew** (tilt), dark scanner border + edge shadow, **Gaussian blur** (soft focus), **salt-and-pepper noise** (random black/white dots), contrast/brightness drop, JPEG compression artifacts, and 90°/180° orientation rotation.
   - Embeds the degraded JPEG image into a brand-new PDF with **no text layer** (`page.get_text()` returns `""`), forcing later phases to use OCR and vision.
   - Copies the clean ground truth unchanged (updating `"file"` and `"condition": "noisy"`).
3. **Dataset assembly (`scripts/build_dataset.py`):**
   - Produces the 12 specified files: 6 clean (including 4-page `mixed_clean_01.pdf`) and 6 noisy (including 2-page `inv_noisy_multipage_01.pdf` and 5-page `mixed_noisy_01.pdf`).

**Tiny real example (`eval/dataset/ground_truth/inv_clean_01.json`):**
- **Input:** Seed `101`, Invoice Layout `A` (Indian, GST).
- **Output excerpt (printed on PDF as `INV/26-4754`, `07/10/2026`, `₹1,23,323.40`, no discount line):**
  ```json
  {
    "document_type": "invoice",
    "pages": [1],
    "fields": {
      "invoice_number": "INV/26-4754",
      "invoice_date": "2026-10-07",
      "discount_total": null,
      "total_amount": "123323.40"
    }
  }
  ```

## 4. Evidence it works
All commands below were run directly in `D:\Project\IntelliDocs`:

1. **Generate the 12-file dataset:**
   ```text
   .\.venv\Scripts\python.exe -m scripts.build_dataset
   Generated 12 PDFs in eval\dataset\pdfs and 12 ground-truth files in eval\dataset\ground_truth:
     - inv_clean_01.pdf
     - inv_clean_02.pdf
     - po_clean_01.pdf
     - grn_clean_01.pdf
     - boe_clean_01.pdf
     - mixed_clean_01.pdf
     - inv_noisy_01.pdf
     - po_noisy_01.pdf
     - grn_noisy_01.pdf
     - boe_noisy_01.pdf
     - inv_noisy_multipage_01.pdf
     - mixed_noisy_01.pdf
   ```

2. **Run Phase 1 tests (`pytest`):**
   ```text
   .\.venv\Scripts\python.exe -m pytest -v
   ============================= test session starts =============================
   platform win32 -- Python 3.10.11, pytest-9.2.0, pluggy-1.7.0 -- D:\Project\IntelliDocs\.venv\Scripts\python.exe
   cachedir: .pytest_cache
   rootdir: D:\Project\IntelliDocs
   configfile: pytest.ini
   testpaths: tests
   plugins: anyio-4.16.0, Faker-40.69.0
   collecting ... collected 3 items

   tests/test_dataset.py::test_all_12_pdfs_and_ground_truth_exist PASSED    [ 33%]
   tests/test_dataset.py::test_ground_truth_schema_and_null_fields PASSED   [ 66%]
   tests/test_dataset.py::test_clean_has_text_and_noisy_is_image_only PASSED [100%]

   ============================== 3 passed in 0.31s ==============================
   ```

3. **PyMuPDF page-count and text-layer verification across all 12 PDFs:**
   ```text
   boe_clean_01.pdf             pages=1 chars=  653 size_kb=  41
   boe_noisy_01.pdf             pages=1 chars=    0 size_kb= 184
   grn_clean_01.pdf             pages=1 chars=  580 size_kb=  41
   grn_noisy_01.pdf             pages=1 chars=    0 size_kb= 143
   inv_clean_01.pdf             pages=1 chars=  902 size_kb=  42
   inv_clean_02.pdf             pages=1 chars=  552 size_kb=  41
   inv_noisy_01.pdf             pages=1 chars=    0 size_kb= 163
   inv_noisy_multipage_01.pdf   pages=2 chars=    0 size_kb= 333
   mixed_clean_01.pdf           pages=4 chars= 2544 size_kb=  45
   mixed_noisy_01.pdf           pages=5 chars=    0 size_kb= 818
   po_clean_01.pdf              pages=1 chars=  833 size_kb=  41
   po_noisy_01.pdf              pages=1 chars=    0 size_kb= 306
   ```

4. **Ground-truth document split check:**
   ```text
   mixed_clean_01.json [('invoice', [1, 2]), ('purchase_order', [3]), ('grn', [4])]
   mixed_noisy_01.json [('invoice', [1, 2]), ('bill_of_exchange', [3]), ('purchase_order', [4, 5])]
   ```

## 5. Decisions, trade-offs and deviations
- **Added `field_pages` and `line_item_pages` alongside Section 11.1 keys:** Kept `fields` and `line_items` in the exact Section 11.1 structure while recording exact 1-based page numbers in `field_pages` / `line_item_pages` so Phase 7 can compute page-citation accuracy cleanly on multi-page documents.
- **Registered Windows `SegoeUI` font with Helvetica fallback:** ReportLab's built-in `Helvetica` renders `₹` as a missing-glyph box; registering `C:\Windows\Fonts\segoeui.ttf` renders `₹` properly on Windows while falling back to `Rs. ` if run elsewhere.
- **Represented all 4 doc types in both Layout A and B:** Inside `mixed_clean_01.pdf`, PO and GRN use Layout B, while `po_clean_01.pdf` and `grn_clean_01.pdf` use Layout A—ensuring every document type has both layout variants in the 12-file set.

## 6. Known limitations
- Synthetic layouts are cleaner and more structured than real-world handwritten or heavily crumpled scans (for example, there are no coffee stains, overlapping rubber stamps, or folded creases).
- `Faker` company names and addresses are US-formatted even on Indian GST layouts, though GSTINs, Indian comma grouping, and `DD/MM/YYYY` dates follow Indian conventions.

## 7. Owner review checklist
1. Open one clean PDF ([`eval/dataset/pdfs/inv_clean_01.pdf`](../../eval/dataset/pdfs/inv_clean_01.pdf)) and its ground truth ([`eval/dataset/ground_truth/inv_clean_01.json`](../../eval/dataset/ground_truth/inv_clean_01.json)) side by side:
   - Confirm `invoice_number`, `invoice_date` (printed `07/10/2026` → GT `"2026-10-07"`), `total_amount` (printed `₹1,23,323.40` → GT `"123323.40"`), and line items match what you see on the page.
   - Confirm `"discount_total": null` is genuinely absent from the PDF.
2. Open one noisy rotated PDF ([`eval/dataset/pdfs/grn_noisy_01.pdf`](../../eval/dataset/pdfs/grn_noisy_01.pdf) or `boe_noisy_01.pdf`) and confirm it is rotated (90° / 180°) and looks like a real scan where you cannot select text with your mouse.
3. Open a mixed PDF ([`eval/dataset/pdfs/mixed_noisy_01.pdf`](../../eval/dataset/pdfs/mixed_noisy_01.pdf)) and confirm it has 5 pages containing an Invoice (pages 1–2), a Bill of Exchange (page 3), and a Purchase Order (pages 4–5).
4. Run the verification test yourself in PowerShell:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```

## 8. Questions you should now be able to answer
1. **What is ground truth?**
   The verified, known-correct answer key for each test document (expected document types, page boundaries, field values, and `null`s), used to score how accurate our extraction system is.
2. **Why is synthetic data acceptable here, and what are its limits?**
   It lets us produce exact, typo-free ground truth for many layouts and noise conditions in seconds instead of manually labelling real files. Its limit is that real-world scans can have messy edge cases (handwriting, stamps, irregular tables) that synthetic templates do not cover.
3. **What is the difference between a text-layer PDF and a scanned (image-only) PDF?**
   A text-layer (digital) PDF stores actual characters and coordinates that PyMuPDF can read directly (`get_text()` returns text), whereas a scanned PDF stores only a picture (pixels) of the page (`get_text()` returns empty text `""`), requiring OCR or a vision model to read.
4. **Which noise types were simulated in `make_noisy.py`?**
   90° and 180° orientation rotations, small angular skew (3.5°–7°), slight perspective warp, dark scanner borders and edge shadows, Gaussian blur, salt-and-pepper speckle + Gaussian sensor noise, contrast/brightness drop, and JPEG compression artifacts.

## 9. Glossary (new terms in this phase)
- **Ground truth:** The verified "answer key" JSON describing the exact fields and line items on a document.
- **Seed:** A fixed starting number passed to a random generator so it produces the exact same data and noise every time it runs.
- **Text layer:** Embedded machine-readable text inside a digital PDF (selectable with a mouse).
- **Image-only PDF:** A PDF whose pages contain only raster images (pixels) and zero text layer.
- **DPI (Dots Per Inch):** Image resolution when converting a PDF page into pixels (e.g., 200 DPI).
- **Skew:** A slight accidental tilt of a scanned page (e.g., 5°–7°).
- **Gaussian blur:** A smooth softening filter that mimics slightly out-of-focus camera/scanner optics.
- **Salt-and-pepper noise:** Random isolated black and white speckles caused by dust or dirty scanner glass.
- **Perspective warp:** Slight trapezoidal distortion when a page does not lie completely flat on a scanner.
- **GSTIN:** India's 15-character Goods and Services Tax Identification Number.
- **ISO date:** Standardized date format `YYYY-MM-DD` (unambiguous across US and Indian conventions).

## 10. Next phase preview
- **Phase 2 — PDF ingest and image preprocessing:** We will build `app/ingest.py` and `app/preprocess.py` so the system can validate uploaded PDFs, automatically detect `text` vs `image` pages, straighten rotated (90°/180°) and skewed scans with OpenCV, crop dark scanner borders, and run **RapidOCR** to recover text and word bounding boxes from noisy pages.
- **Needed from you:** Your explicit approval (`APPROVED: proceed to Phase 2`) after reviewing Phase 1. No API key is needed yet for Phase 2.

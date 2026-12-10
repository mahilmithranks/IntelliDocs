# Phase 2 — PDF ingest and image preprocessing — Report

## 1. What was built
- Added `rapidocr-onnxruntime` to `requirements.txt` and installed it into `.venv` (pip-only **OCR** engine, no system installs needed).
- Defined page-level **Pydantic** models (`PageMode`, `WordBox`, `PreprocessingInfo`, `PageData`) in `app/models.py` and shared `Timer`, `sha256_bytes`, and `cleanup_old_debug_dirs` utilities in `app/utils.py`.
- Implemented `app/preprocess.py` with OpenCV image cleaning (0/90/180/270° orientation fix, dark scanner border removal, small-angle **deskew**, light denoising + **CLAHE** contrast enhancement, 2000 px max-side resize) and **RapidOCR** text + **bounding box** extraction.
- Implemented `app/ingest.py` to validate uploaded PDFs (`%PDF` header, size limit, page-count limit) and automatically **triage** each page into `text` mode (digital text layer) or `image` mode (rendered + preprocessed + OCR).
- Created `scripts/inspect_pages.py` and unit/integration tests in `tests/test_ingest.py` and `tests/test_preprocess.py`.

## 2. Why it exists
An AI extractor can only work with clean, readable inputs. Digital PDFs already hold exact selectable text, while scanned PDFs are raw pixel pictures that may arrive sideways (90°), upside down (180°), slightly tilted, blurred, or framed by black scanner margins. Automatically distinguishing digital vs. scanned pages saves time and preserves exact text on clean pages, while cleaning noisy scans and running OCR gives us:
1. Upright, readable page images for the vision model later.
2. Extracted OCR text and coordinates so Phase 6 **guardrails** can verify whether the AI's extracted values actually exist on the page.

*(Satisfies Requirements **1a** and **2d**.)*

## 3. How it works
1. **Validation (`app/ingest.py` — `ingest_pdf`):** Rejects files exceeding `MAX_UPLOAD_MB` (HTTP `413`), non-`%PDF` or corrupt files (HTTP `400`), and PDFs with `0` or `> MAX_PAGES` pages (HTTP `400`).
2. **Page triage (`is_text_page`):** Extracts native PDF text with `pymupdf`. A page uses `text` mode only if it has at least `MIN_TEXT_CHARS` (`50`) characters **and** at least 50% of its non-space characters are letters/digits (preventing garbled symbol text layers from fooling the system). Otherwise it uses `image` mode.
3. **Preprocessing (`app/preprocess.py` — `preprocess_page`, each step `try/except`-wrapped):**
   - **Orientation (`detect_orientation`):** Downscales the page to ≤1000 px and runs `RapidOCR(use_cls=False)` at 0°, 90°, 180°, and 270°. Sums confidence over horizontal text boxes (`width >= height`) so upright text cleanly beats sideways or upside-down text, then rotates the full-resolution image.
   - **Border removal (`remove_scanner_border`):** Detects dark outer margins, applies median blur + **Otsu thresholding** + morphological open/close to find the bright paper interior, and crops inside the dark scanner frame—skipping if the crop would remove `> 25%` of the page area.
   - **Deskew (`deskew_image`):** Ignores outer 6% margins, connects letters into horizontal line blobs using **morphological dilation**, fits `cv2.minAreaRect` to find the weighted median tilt angle within ±15°, and straightens the page when `|angle| >= 0.3°`.
   - **Enhance & cap (`enhance_contrast_and_denoise`, `cap_longest_side`):** Applies light color denoising + **CLAHE** (local contrast enhancement) on the brightness channel and caps the longest side at 2000 px.
   - **OCR (`run_ocr`):** Runs `RapidOCR(use_cls=True)`, groups boxes into top-to-bottom / left-to-right reading lines, and outputs text plus normalized `[0, 1]` `WordBox` coordinates.

**Tiny real example (`eval/dataset/pdfs/boe_noisy_01.pdf`):**
- **Input:** 1-page scanned Bill of Exchange rotated 180° and skewed `+5.5°` (0 native text characters).
- **Output:** `mode="image"`, `rotation_applied=180`, `deskew_angle=-5.44`, `border_cropped=False`, `438` OCR characters starting with:
  `"COMMERCIAL DRAFT / BILL OF EXCHANGE Draft Ref #: BOE-2026-272 Issue Date: 01/22/2026 ..."`

## 4. Evidence it works
All commands below were run directly in `D:\Project\IntelliDocs` on the `Phase-2` branch:

1. **Full pytest run (14 tests across dataset, ingest, and preprocess):**
   ```text
   .\.venv\Scripts\python.exe -m pytest -v
   ============================= test session starts =============================
   platform win32 -- Python 3.10.11, pytest-9.2.0, pluggy-1.7.0 -- D:\Project\IntelliDocs\.venv\Scripts\python.exe
   cachedir: .pytest_cache
   rootdir: D:\Project\IntelliDocs
   configfile: pytest.ini
   testpaths: tests
   plugins: anyio-4.16.0, Faker-40.69.0
   collecting ... collected 14 items
   ...
   ======================== 14 passed in 68.27s (0:01:08) ========================
   ```

2. **Inspector on `grn_noisy_01.pdf` (90° CW scan -> corrected by 270° CW):**
   ```text
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/grn_noisy_01.pdf
   File: eval\dataset\pdfs\grn_noisy_01.pdf (1 pages, 18167 ms)
   Debug images (for image-mode pages): debug_out/inspect_grn_noisy_01/
   Page | Mode  | RotCW |  Deskew | Border | Chars | First 200 chars
      1 | image |   270 |   +0.00 | False  |   575 | GOODS RECEIVED NOTE (GRN) GRN No.: GRN-2026-273 Received By: Michael Miller GRN Date: 22/09/2026 Warehouse: WH-CentralDock2 Against PO: PO-2026-5685 Inspection: Passed Supplier: Sandoval,Jackson and J
   ```

3. **Inspector on `boe_noisy_01.pdf` (180° + 5.5° skew -> corrected by 180° and -5.44°):**
   ```text
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/boe_noisy_01.pdf
   File: eval\dataset\pdfs\boe_noisy_01.pdf (1 pages, 15067 ms)
   Debug images (for image-mode pages): debug_out/inspect_boe_noisy_01/
   Page | Mode  | RotCW |  Deskew | Border | Chars | First 200 chars
      1 | image |   180 |   -5.44 | False  |   438 | COMMERCIAL DRAFT / BILL OF EXCHANGE Draft Ref #: BOE-2026-272 Issue Date: 01/22/2026 Place of Issue: Smithfurt: Currency: EUR Amount(Figures): EUR14,500.00 Amount(Words): FourteenThousandFive'Hundred
   ```

4. **Inspector on `po_noisy_01.pdf` (black border + -3.5° skew -> border cropped + +3.41° deskew):**
   ```text
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/po_noisy_01.pdf
   File: eval\dataset\pdfs\po_noisy_01.pdf (1 pages, 19287 ms)
   Debug images (for image-mode pages): debug_out/inspect_po_noisy_01/
   Page | Mode  | RotCW |  Deskew | Border | Chars | First 200 chars
      1 | image |     0 |   +3.41 | True   |   768 | P.O.DOCUMENT P.O.#:PO-2026-1915 P.O.Date: 05/17/2026 ExpectedDelivery: 06/05/2026 Currency: USD Terms: 50%Advance,50%.onDelivery Incoterms: DDP Buyer: Supplier/Vendor: Fox-Gonzalez Harris,Mendezand Th
   ```

5. **Inspector on `inv_clean_01.pdf` (digital page stays in fast `text` mode):**
   ```text
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/inv_clean_01.pdf
   File: eval\dataset\pdfs\inv_clean_01.pdf (1 pages, 9 ms)
   Page | Mode  | RotCW |  Deskew | Border | Chars | First 200 chars
      1 | text  |     0 |   +0.00 | False  |   902 | TAX INVOICE Original for Recipient Supplier: Boone, Kerr and Ryan ...
   ```

6. **Inspector on `inv_noisy_01.pdf` (+7.0° skew corrected by -7.00°):**
   ```text
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/inv_noisy_01.pdf
   File: eval\dataset\pdfs\inv_noisy_01.pdf (1 pages, 18690 ms)
   Debug images (for image-mode pages): debug_out/inspect_inv_noisy_01/
   ----------------------------------------------------------------------------------------------------
   Page | Mode  | RotCW |  Deskew | Border | Chars | First 200 chars
   ----------------------------------------------------------------------------------------------------
      1 | image |     0 |   -7.00 | False  |   879 | TAXINVOICE Original for Recipient Supplier: Tax Invoice#: INV/26-1949 Hopkins,Lawson and Harding Invoice Date: 22/09/2026 52710RichardsonFalls,WestAshleymouth26997 Currency: INR GSTIN:19ERJSW0313O4ZY
   ```

7. **Inspector on `mixed_noisy_01.pdf` (5 scanned pages across Invoice, BoE, and PO with mixed rotations):**
   ```text
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/mixed_noisy_01.pdf
   File: eval\dataset\pdfs\mixed_noisy_01.pdf (5 pages, 76564 ms)
   Debug images (for image-mode pages): debug_out/inspect_mixed_noisy_01/
   ----------------------------------------------------------------------------------------------------
   Page | Mode  | RotCW |  Deskew | Border | Chars | First 200 chars
   ----------------------------------------------------------------------------------------------------
      1 | image |     0 |   -3.99 | True   |   811 | TAX INVOICE Original for Recipient Supplier: TaxInvoice #: INV/26-6467 Howard,AllenandEdwards Invoice Date: 12/10/2026 926CarlsonViaductApt.528,PortJennifer71223 Currency: INR GSTIN:27IYOXQ5564N3ZX Pa
      2 | image |     0 |   +4.64 | False  |   556 | Invoice Line Items (Continued) Page2of 2 Description HSN/SAC Qty Unit UnitPrice Tax Amount IndustrialServoMotor2kW 8501 11 PCS 天4,250.00 18% 46,750.00 HeavyDutyPalletWrappingFilm 3920 3 ROLL 640.00 18
      3 | image |   270 |   +0.00 | False  |   695 | BILLOFEXCHANGE BillNo:B0E-2026-608 For43,500.00（INR) Place of Issue:West Mary DateofIssue:22/07/2026 At120 days after sight of thisSoleBill of Exchange pay.toMorgan-Wright Bankororder thesum ofForty T
      4 | image |   180 |   -3.50 | False  |   831 | PURCHASE ORDER PO Number: PO-2026-6723 Order Date: 11/01/2026 DeliveryDate: 30/01/2026 Currency: INR Payment Terms: Net30Days Requisition No: REQ-681 Department Code: DEPT-ENG Project Code: PRJ-749 Bu
      5 | image |     0 |   -5.96 | True   |   408 | OrderLineItems(Continued) Page2of 2 Code Description Qty UOM Unit Price Amount ITM-101 IndustrialServoMotor2kW 6 PCS 4,250.00 天25,500.00 ITM-104 HydraulicControlValveHV-40 7 PCS 2,750.00 19,250.00 ITM
   ```

8. **Inspector on `inv_hybrid_multipage_01.pdf` (Page 1 clean digital `text` mode, Page 2 scanned `image` mode):**
   ```text
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/inv_hybrid_multipage_01.pdf
   File: eval\dataset\pdfs\inv_hybrid_multipage_01.pdf (2 pages, 15322 ms)
   Debug images (for image-mode pages): debug_out/inspect_inv_hybrid_multipage_01/
   ----------------------------------------------------------------------------------------------------
   Page | Mode  | RotCW |  Deskew | Border | Chars | First 200 chars
   ----------------------------------------------------------------------------------------------------
      1 | text  |     0 |   +0.00 | False  |   661 | INVOICE Inv No.: INV-27769 From: Bill To: Lynch-Williams Roberts-Jones 8220 Summers Trace, Danielleberg 12327 Tax ID: DE705108956 07404 Mark Ports, Phillipsside 69235 Issue Date: 10/02/2026 Currency:
      2 | image |     0 |   +5.48 | True   |   463 | Invoice Line Items (Continued) Page2of2 Qty Unit Item Description Unit Rate Line Total 18 PCS IndustrialServoMotor2kW EUR.53.13 EUR956.34 16 SET CNC Precision Spindle Bearing EUR23.13 EUR370.08 11 SET
   ```

9. **Fair OCR / Ingest ground-truth header coverage (`python -m scripts.ocr_check`):**
   Checks every non-null ground-truth header value against its cited page text after removing whitespace, case, and punctuation, while fairly matching equivalent printed date formats (`DD/MM/YYYY`, `MM/DD/YYYY`, `YYYY-MM-DD`, `DD-MMM-YYYY`) and boolean signature labels (`Yes`/`Signed` vs `true`, `No`/`Unsigned` vs `false`).

   | File | Condition | Found | Total | Match % |
   |---|---|---:|---:|---:|
   | `boe_clean_01.pdf` | clean | 15 | 15 | 100.0% |
   | `boe_noisy_01.pdf` | noisy | 14 | 14 | 100.0% |
   | `grn_clean_01.pdf` | clean | 10 | 10 | 100.0% |
   | `grn_noisy_01.pdf` | noisy | 10 | 10 | 100.0% |
   | `inv_clean_01.pdf` | clean | 18 | 18 | 100.0% |
   | `inv_clean_02.pdf` | clean | 14 | 14 | 100.0% |
   | `inv_hybrid_multipage_01.pdf` | hybrid | 14 | 14 | 100.0% |
   | `inv_noisy_01.pdf` | noisy | 17 | 17 | 100.0% |
   | `mixed_clean_01.pdf` | clean | 38 | 38 | 100.0% |
   | `mixed_noisy_01.pdf` | noisy | 47 | 48 | 97.9% |
   | `po_clean_01.pdf` | clean | 16 | 16 | 100.0% |
   | `po_noisy_01.pdf` | noisy | 15 | 15 | 100.0% |

   - **Overall Clean (6 files):** `111 / 111` (`100.0%`)
   - **Overall Noisy (5 files):** `103 / 104` (`99.0%`)
   - **Overall Hybrid (1 file):** `14 / 14` (`100.0%`)
   - **Noisy + Hybrid (6 files):** `117 / 118` (`99.2%`)
   - **Only missed field:** `mixed_noisy_01.pdf: bill_of_exchange.bill_number=BOE-2026-608` (OCR read `O` as `0`: `B0E-2026-608`)
   - **Elapsed:** `142.3s`

## 5. Decisions, trade-offs and deviations
- **Disabling `use_cls` during orientation voting (deviation/refinement):** RapidOCR's default `use_cls=True` automatically flips upside-down text lines internally and detects vertical boxes, which caused `0°` and `180°` (and `90°`/`270°`) to have nearly identical raw confidence sums! Using `RapidOCR(use_cls=False)` and summing confidence over **horizontal boxes** (`width >= height`) reliably separates all four orientations.
- **Border removal before deskew (minor pipeline order adjustment):** Running `remove_scanner_border` right after `detect_orientation` (before `deskew_image`) ensures the scanner's outer dark frame is still axis-aligned when cropped, and prevents `deskew_image` from replicating dark border wedges along the edges.
- **Morphological text-line dilation before `minAreaRect`:** Fitting `minAreaRect` directly on all thresholded pixels failed when speckle noise touched the margins; median-blurring and dilating horizontally into text-line blobs gives accurate tilt angles (`-5.44°` on `+5.5°` skew, `+3.41°` on `-3.5°` skew) even with heavy speckle noise.

## 6. Known limitations
- CPU preprocessing + 5 RapidOCR passes (4 orientation checks + 1 full OCR) takes ~15–19 seconds per scanned page on CPU.
- Very small OCR typos still occur on noisy scans (e.g., `₹` occasionally read as `天` or missing spaces between merged words in `Howard,AllenandEdwards`), which is expected — in Phase 5 the vision LLM sees the cleaned image directly while OCR text serves as a grounding aid.

## 7. Owner review checklist
1. Open the saved debug images created by `inspect_pages`:
   - `debug_out/inspect_grn_noisy_01/page_1_before.png` vs `page_1_after.png` (confirm 90° rotated scan became upright).
   - `debug_out/inspect_boe_noisy_01/page_1_before.png` vs `page_1_after.png` (confirm upside-down + skewed scan became upright and straight).
   - `debug_out/inspect_po_noisy_01/page_1_before.png` vs `page_1_after.png` (confirm dark scanner border was cropped and tilt straightened).
2. Run the inspector yourself on a clean PDF and a noisy PDF:
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/inv_clean_01.pdf
   .\.venv\Scripts\python.exe -m scripts.inspect_pages eval/dataset/pdfs/grn_noisy_01.pdf
   ```
3. Run the Phase 2 tests and the OCR ground-truth coverage check:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_ingest.py tests/test_preprocess.py -v
   .\.venv\Scripts\python.exe -m scripts.ocr_check
   ```

## 8. Questions you should now be able to answer
1. **What is OCR?**
   Optical Character Recognition — software that looks at pixels in an image and detects where text regions are and which characters they spell out.
2. **How do you decide whether a PDF page is scanned vs. digital?**
   We inspect PyMuPDF's native text layer: if it has at least `MIN_TEXT_CHARS` (`50`) characters and at least 50% of non-whitespace characters are alphanumeric, we treat it as a digital `text` page; otherwise we triage it as an `image` page.
3. **How do orientation detection and deskew work?**
   Orientation detection rotates a downscaled copy by 0°, 90°, 180°, and 270°, runs RapidOCR (`use_cls=False`), and picks the angle with the highest horizontal-box confidence. Deskew groups text into horizontal blobs, fits minimum-area rotated rectangles (`cv2.minAreaRect`) to measure small tilt (±15°), and rotates the page back level.
4. **Why do we still run OCR even though the Gemini vision model can see the image?**
   OCR text lets us compute fast local classification signals (keywords/embeddings) without extra vision calls, gives us normalized word bounding boxes (`bbox`) for UI/citation highlighting, and provides independent text evidence for Phase 6 anti-hallucination guardrails.

## 9. Glossary (new terms in this phase)
- **OCR (Optical Character Recognition):** Converting images of printed text into machine-readable strings and box coordinates.
- **RapidOCR:** A lightweight, `pip`-installable OCR engine powered by ONNX Runtime (needs no Tesseract installation).
- **Page triage:** Classifying each PDF page at ingest time as either digital `text` or scanned `image`.
- **Bounding box (`bbox`):** Four normalized coordinates `[x0, y0, x1, y1]` (between `0` and `1`) marking where a word or line sits on a page.
- **Otsu thresholding:** An algorithm that automatically picks the gray level separating dark ink from bright paper.
- **Morphological dilation / open / close:** Pixel-neighborhood operations used to erase isolated dust speckles (`open`) or merge nearby letters into solid line blobs (`dilate`/`close`).
- **CLAHE:** Contrast Limited Adaptive Histogram Equalization — boosts local contrast on faded scans without blowing out bright backgrounds.

## 10. Next phase preview
- **Phase 3 — Schema knowledge base (RAG):** We will define the four business document schemas (`invoice.json`, `purchase_order.json`, `grn.json`, `bill_of_exchange.json`) in `schemas/`, index their field definitions and synonyms into **ChromaDB** (`app/kb.py`), and expose `GET /schemas`, `GET /schemas/{doc_type}`, and `POST /kb/reindex`.
- **Needed from you:** Review Phase 2, merge the `Phase-2` PR into `main` once satisfied, and reply `APPROVED: proceed to Phase 3`. (No API key needed for Phase 3 either!)

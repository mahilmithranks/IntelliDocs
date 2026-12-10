# Phase 3 — Schema knowledge base (RAG) — Report

## 1. What was built
- Added `chromadb` (`1.5.9`) to `requirements.txt` and installed it into `.venv`.
- Created the four schema JSON files in `schemas/` (`invoice.json`, `purchase_order.json`, `grn.json`, `bill_of_exchange.json`) covering **84 total fields** with descriptions, synonyms, `value_type`, `format_hint`, `validation_regex`, `required` flags, document `profile`s, and `classification_keywords`.
- Added schema **Pydantic** models (`FieldSection`, `ValueType`, `SchemaField`, `DocumentSchema`, `SchemaSummary`, `RetrievedFieldHit`) in `app/models.py`.
- Implemented `SchemaKB` and `get_kb()` in `app/kb.py` using **ChromaDB** `PersistentClient` (with two collections: `field_definitions` and `doc_type_profiles`).
- Updated `app/main.py` with startup KB loading (`lifespan`), dynamic `/health`, `GET /schemas`, `GET /schemas/{doc_type}`, and `POST /kb/reindex`.
- Created `scripts/kb_demo.py` and `tests/test_kb.py`.

## 2. Why it exists
Different business documents label the same concept differently (e.g., `"Inv No."`, `"Tax Invoice #"`, `"Bill No"`, vs. `"Draft Ref #"`). Instead of hardcoding prompt rules or expecting the LLM to guess canonical field names, we store every document schema in a local **knowledge base** (**KB**) and retrieve relevant definitions at runtime (**RAG** — Retrieval-Augmented Generation). This keeps extracted JSON consistent, lets us add new document types simply by dropping in a new JSON file, and guarantees every required field is always included.

*(Satisfies Requirements **3a** and **2a**.)*

## 3. How it works
1. **Schema storage (`schemas/*.json`):** Each JSON file defines one document type (`invoice`, `purchase_order`, `grn`, `bill_of_exchange`), a natural-language `profile`, `classification_keywords`, and all `header` and `line_item` fields.
2. **Indexing (`app/kb.py` — `SchemaKB.reindex`):**
   - Each field is formatted as `"{doc_type} | {name} | {description} | synonyms: {a, b, c}"` and embedded locally into numbers (**embeddings**) using Chroma's built-in MiniLM ONNX model (runs locally at zero API cost).
   - Stored in `field_definitions` with stable IDs (`"{doc_type}:{section}:{name}"`) via **`upsert`** (insert or update in place), making reindexing **idempotent** (safe to run repeatedly without creating duplicates).
   - Each document `profile` is stored in `doc_type_profiles` with ID `"{doc_type}"`.
3. **Startup & lazy reuse (`ensure_loaded`):** On server startup (`lifespan` in `app/main.py`), Chroma checks `.chroma/`. If the persisted counts (`84` fields, `4` profiles) already match `schemas/*.json`, it reuses them immediately instead of re-embedding.
4. **Retrieval (`retrieve_fields` and `search_fields`):**
   - `retrieve_fields(doc_type, query_texts)` filters `field_definitions` by `doc_type`, ranks fields by **cosine similarity** to the document text chunks, unions the hits, and **always adds all `required` fields** so mandatory fields are never dropped.
   - `search_fields(query)` searches across all document types for interactive inspection in `scripts/kb_demo.py`.

**Tiny real example (`scripts/kb_demo.py`):**
- **Input:** `python -m scripts.kb_demo "Received By"`
- **Output:** Top hit is `grn | received_by | header | required=yes | similarity=0.488 | synonyms: Received By, Receiver Name, Checked By, Storekeeper`.

## 4. Evidence it works
All commands below were run directly in `D:\Project\IntelliDocs` on the `Phase-3` branch:

1. **Phase 3 unit & API tests (`tests/test_kb.py`):**
   ```text
   .\.venv\Scripts\python.exe -m pytest tests/test_kb.py -v
   tests/test_kb.py::test_reindex_is_idempotent PASSED                      [ 25%]
   tests/test_kb.py::test_retrieve_returns_all_required_fields_for_all_doc_types PASSED [ 50%]
   tests/test_kb.py::test_semantic_search_finds_expected_fields_and_doc_types PASSED [ 75%]
   tests/test_kb.py::test_schema_api_endpoints PASSED                       [100%]
   ================== 4 passed, 1 warning in 156.59s (0:02:36) ===================
   ```

2. **CLI query demos (`scripts/kb_demo.py`):**
   ```text
   .\.venv\Scripts\python.exe -m scripts.kb_demo "Inv No. 4521"
   KB query: 'Inv No. 4521'
    # | Doc Type          | Field Name                 | Section   | Req |   Sim | Synonyms
    1 | grn               | supplier_invoice_number    | header    | no  | 0.327 | Supplier Inv #, Vendor Inv No, Supplier Invoice No, Challan No
    2 | invoice           | invoice_number             | header    | yes | 0.297 | Invoice No, Inv No., Tax Invoice #, Invoice #
    3 | invoice           | vendor_tax_id              | header    | no  | 0.281 | GSTIN, Tax ID, VAT No, Vendor GSTIN
    4 | invoice           | buyer_tax_id               | header    | no  | 0.256 | Buyer GSTIN, Customer Tax ID, Buyer VAT No, Bill To GSTIN
    5 | purchase_order    | requisition_number         | header    | no  | 0.245 | Requisition No, PR Number, Req No, Requisition #

   .\.venv\Scripts\python.exe -m scripts.kb_demo "Received By"
    # | Doc Type          | Field Name                 | Section   | Req |   Sim | Synonyms
    1 | grn               | received_by                | header    | yes | 0.488 | Received By, Receiver Name, Checked By, Storekeeper
    2 | purchase_order    | approved_by                | header    | no  | 0.407 | Approved By, Authorized By, Approver, Signed By

   .\.venv\Scripts\python.exe -m scripts.kb_demo "Drawee"
    # | Doc Type          | Field Name                 | Section   | Req |   Sim | Synonyms
    1 | bill_of_exchange  | drawee                     | header    | yes | 0.373 | Drawee, Drawee (Payer), Payer, To (Drawee)
    2 | bill_of_exchange  | drawer                     | header    | yes | 0.300 | Drawer, Drawer (Maker), Maker, Drawn By
   ```

3. **Live FastAPI endpoints (`uvicorn app.main:app`):**
   ```text
   === GET /health ===
   {"status":"ok","llm_provider":"gemini","model":"gemini-2.5-flash","mock_llm":false,"kb_loaded":true,"kb_doc_types":["bill_of_exchange","grn","invoice","purchase_order"]}

   === GET /schemas ===
   [{"doc_type":"bill_of_exchange","display_name":"Bill of Exchange","total_fields":16,"header_fields":16,"line_item_fields":0,"required_fields":6},{"doc_type":"grn","display_name":"Goods Received Note","total_fields":19,"header_fields":11,"line_item_fields":8,"required_fields":7},{"doc_type":"invoice","display_name":"Invoice","total_fields":26,"header_fields":19,"line_item_fields":7,"required_fields":9},{"doc_type":"purchase_order","display_name":"Purchase Order","total_fields":23,"header_fields":17,"line_item_fields":6,"required_fields":9}]

   === POST /kb/reindex #1 ===
   {"status":"reindexed","doc_types":4,"field_definitions":84,"doc_type_profiles":4}
   === POST /kb/reindex #2 ===
   {"status":"reindexed","doc_types":4,"field_definitions":84,"doc_type_profiles":4}
   ```

## 5. Decisions, trade-offs and deviations
- **Stable ID format `{doc_type}:{section}:{field_name}` (minor refinement over `{doc_type}:{field_name}`):** `grn.json` has `remarks` in both `header` and `line_item` sections; including `{section}` prevents an ID collision in ChromaDB while remaining deterministic and idempotent.
- **Cosine distance metric (`hnsw:space: cosine`):** Configured both Chroma collections to use cosine space so similarity scores sit cleanly in `[0, 1]` (`1 - distance`), making Phase 4 profile votes and `kb_demo.py` easier to read.
- **FastAPI `lifespan` handler:** Replaced deprecated `@app.on_event("startup")` with FastAPI's modern `lifespan` context manager.

## 6. Known limitations
- First-time cold creation of a fresh Chroma database (as in isolated `tmp_path` unit tests) embeds 84 fields on CPU and takes ~35–40 seconds per fresh DB, whereas reusing an existing `.chroma/` folder takes milliseconds.
- Query `"Inv No. 4521"` matches both `grn.supplier_invoice_number` and `invoice.invoice_number` closely because `"Inv"` appears in both synonyms; in actual extraction (`retrieve_fields`), Phase 4 classifies the document type first and filters Chroma by `where={"doc_type": doc_type}`.

## 7. Owner review checklist
1. Open [`schemas/invoice.json`](../../schemas/invoice.json) and inspect the field definitions and synonyms (you can add any extra real-world invoice label synonyms you know).
2. Start the server and inspect the interactive endpoints at `http://localhost:8000/docs`:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
   ```
   Call `GET /schemas`, `GET /schemas/grn`, and `POST /kb/reindex` (or use `curl.exe --noproxy "*" http://localhost:8000/schemas/grn`).
3. Run the CLI query tool with different terms:
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.kb_demo "Received By"
   .\.venv\Scripts\python.exe -m scripts.kb_demo "Drawee"
   .\.venv\Scripts\python.exe -m scripts.kb_demo "Inv No. 4521"
   ```
4. Run the Phase 3 tests:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_kb.py -v
   ```

## 8. Questions you should now be able to answer
1. **What is RAG, and how is it used here?**
   Retrieval-Augmented Generation means fetching relevant reference facts from an external store right before prompting an LLM. Here, we retrieve the matching document type's field definitions and synonyms from ChromaDB so the LLM knows exact canonical field names and formatting rules.
2. **What are an embedding and a vector database?**
   An **embedding** is a list of numbers representing the meaning of a text snippet so similar meanings sit close together geometrically. A **vector database** (like ChromaDB) stores those embeddings and finds the closest matches to a query fast.
3. **Why do we retrieve definitions instead of pasting all 84 fields of every document type into every prompt?**
   Pasting every schema wastes prompt tokens, distracts the model with irrelevant fields (e.g., GRN vehicle numbers on an Invoice), and doesn't scale if you later support 30 document types with 500+ fields.
4. **How would you add a new document type (e.g., Packing List) to this system?**
   Just create a new `schemas/packing_list.json` file following the schema format and call `POST /kb/reindex` — no code changes needed in `app/kb.py`.

## 9. Glossary (new terms in this phase)
- **RAG (Retrieval-Augmented Generation):** Looking up relevant context from a database at runtime to guide an LLM's output.
- **Embedding:** A numerical vector capturing the semantic meaning of text.
- **Vector database (ChromaDB):** A database optimized for storing embeddings and searching by semantic similarity.
- **Cosine similarity:** A similarity score (up to `1.0`) measuring how closely two embedding vectors point in the same direction.
- **Upsert:** "Update or Insert" — creates a record if its ID is new, or overwrites it in place if the ID already exists.
- **Idempotent:** An operation you can run multiple times and get the exact same final state (no duplicate records).
- **Lifespan (FastAPI):** Hook that runs initialization code once when the API server starts up.

## 10. Next phase preview
- **Phase 4 — LLM client and document classification:** We will build `app/llm.py` (`GeminiClient` + deterministic `MockClient` for offline testing + `tenacity` retries + `diskcache` caching), `app/prompts.py` (classification prompt), and `app/classify.py` (3-signal ensemble: LLM + keywords + Chroma embedding profile + multi-document page grouping), plus `scripts/classify_demo.py`.
- **Needed from you:** Review Phase 3, push/merge your `Phase-3` PR into `main`, verify your `GEMINI_API_KEY` is in `.env` (optional — offline `MOCK_LLM=true` works without it too!), and reply `APPROVED: proceed to Phase 4`.

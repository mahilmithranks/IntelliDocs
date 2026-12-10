# Phase 0 — Project scaffold — Report

## 1. What was built
- Created a Python **3.10.11** **virtual environment** (`.venv`) inside the workspace root (`D:\Project\IntelliDocs`) and installed the core web/configuration/test packages (`fastapi`, `uvicorn[standard]`, `pydantic>=2`, `pydantic-settings`, `python-dotenv`, `pytest`, `httpx`).
- Set up the agreed folder layout (`app/`, `schemas/`, `scripts/`, `eval/`, `demo/`, `docs/phase_reports/`, `tests/`) with empty module placeholders in `app/` for Phases 1–6.
- Implemented typed application settings and logging in `app/config.py` backed by `.env.example`.
- Built the initial FastAPI web server in `app/main.py` with a working `GET /health` endpoint and interactive API docs at `/docs`.
- Configured `.gitignore` (to protect `.env`, `.venv/`, caches, and debug folders) and `pytest.ini`.

## 2. Why it exists
Before adding AI models, PDF readers, or databases, every software project needs a clean, consistent skeleton:
- **One shared structure:** Every future module (`ingest.py`, `classify.py`, `guardrails.py`, etc.) already has its home so imports and tests stay organized.
- **Safe secret management:** API keys (like `GEMINI_API_KEY`) must never be written directly in Python files or saved in Git history. Keeping them in an ignored `.env` file while committing a blank `.env.example` template prevents accidental leaks.
- **Working server proof:** Having `/health` respond right away proves that Python 3.10.11, the virtual environment, FastAPI, and Uvicorn all work together on this Windows machine before any complex logic is added.

*(Satisfies Requirement **4a** — FastAPI service foundation.)*

## 3. How it works
1. **Virtual environment (`.venv`):** Isolates this project's Python packages from other Python installations on your computer so versions never clash.
2. **Configuration (`app/config.py`):** Defines a `Settings` class using `pydantic-settings`. When the app starts, `get_settings()` automatically reads values from a local `.env` file (if present) or environment variables, validates their types (e.g., turning `"20"` into integer `20` and `"false"` into boolean `False`), and converts directory strings like `.cache/llm` into Windows-safe `pathlib.Path` objects.
3. **Logging (`setup_logging`):** Configures standard Python logging at the configured `LOG_LEVEL` (default `INFO`) without ever printing secret keys.
4. **Web API (`app/main.py`):** Creates the `FastAPI` instance (`app`) and exposes `GET /health`. When called, it reads `get_settings()` and returns JSON with `status`, `llm_provider`, `model`, `mock_llm`, `kb_loaded`, and `kb_doc_types`.

**Tiny real example:**
- **Input:** `GET http://localhost:8000/health`
- **Output:**
  ```json
  {"status":"ok","llm_provider":"gemini","model":"gemini-2.5-flash","mock_llm":false,"kb_loaded":false,"kb_doc_types":[]}
  ```

## 4. Evidence it works
All commands below were run directly in `D:\Project\IntelliDocs`:

1. **Python version inside `.venv`:**
   ```text
   .\.venv\Scripts\python.exe --version
   Python 3.10.11
   ```

2. **Uvicorn server startup, `/health`, and `/docs`:**
   *(Note: In this environment, an outbound HTTP proxy intercepts `localhost:8000` unless `--noproxy "*"` is passed to `curl.exe`; with `--noproxy "*"` it hits the local Uvicorn server directly.)*
   ```text
   INFO:     Started server process [31788]
   INFO:     Waiting for application startup.
   INFO:     Application startup complete.
   INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
   INFO:     127.0.0.1:55218 - "GET /health HTTP/1.1" 200 OK
   === curl.exe http://localhost:8000/health (with --noproxy *) ===
   {"status":"ok","llm_provider":"gemini","model":"gemini-2.5-flash","mock_llm":false,"kb_loaded":false,"kb_doc_types":[]}
   === /docs status ===
   INFO:     127.0.0.1:55221 - "GET /docs HTTP/1.1" 200 OK
   200
   ```

3. **Pytest test runner:**
   ```text
   .\.venv\Scripts\python.exe -m pytest
   ============================= test session starts =============================
   platform win32 -- Python 3.10.11, pytest-9.2.0, pluggy-1.7.0
   rootdir: D:\Project\IntelliDocs
   configfile: pytest.ini
   testpaths: tests
   plugins: anyio-4.16.0
   collected 0 items

   ============================ no tests ran in 0.02s ============================
   ```

4. **Git status check (no `.env` or `.venv` tracked):**
   ```text
   git status -s
   ?? .env.example
   ?? .gitignore
   ?? ANTIGRAVITY_BUILD_PLAN.md
   ?? app/
   ?? demo/
   ?? docs/
   ?? eval/
   ?? pytest.ini
   ?? requirements.txt
   ?? schemas/
   ?? scripts/
   ?? tests/
   ```

## 5. Decisions, trade-offs and deviations
- **`requirements.txt` scoped to Phase 0:** Only the Phase 0 core packages (`fastapi`, `uvicorn[standard]`, `pydantic>=2`, `pydantic-settings`, `python-dotenv`, `pytest`, `httpx`) were placed in `requirements.txt` and installed so far, honoring the build rule not to install later-phase packages early. Later phases will append their required libraries (`pymupdf`, `opencv-python-headless`, `chromadb`, `google-genai`, etc.).
- **No `.env` created automatically:** Only `.env.example` was committed; `app/config.py` defaults work even before `.env` exists. You will copy `.env.example` to `.env` when ready to add your `GEMINI_API_KEY`.
- **Empty `.gitkeep` markers:** Placed `.gitkeep` files inside empty data/output directories (`schemas/`, `eval/dataset/pdfs/`, `eval/dataset/ground_truth/`, `eval/results/`, `demo/outputs/`) so Git tracks the exact folder structure from Section 5.
- **Explicit Python 3.10 invocation:** Both Python 3.14 (`py` default) and Python 3.10.11 (`python`) exist on this machine; `.venv` was created specifically with `python` (`3.10.11`).

## 6. Known limitations
- All extraction, OCR, RAG, and guardrail modules in `app/` are empty placeholders at this stage; `POST /extract` does not exist yet.
- `kb_loaded` is hardcoded to `false` and `kb_doc_types` to `[]` in `/health` until Phase 3 implements the schema knowledge base.
- No unit tests exist yet (`pytest` collects 0 items, which exits with code 5 in pytest until the first test is added in Phase 1/2).

## 7. Owner review checklist
Run these checks in PowerShell from `D:\Project\IntelliDocs`:
1. Activate the virtual environment and start the server:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   python -m uvicorn app.main:app --reload
   ```
2. Open [http://localhost:8000/docs](http://localhost:8000/docs) in your browser, expand **`GET /health`**, click **Try it out → Execute**, and confirm you get HTTP `200` with `"status": "ok"` and **no API keys** in the JSON.
3. In a second terminal, test with `curl.exe`:
   ```powershell
   curl.exe http://localhost:8000/health
   ```
   *(If a local proxy interferes, run `curl.exe --noproxy "*" http://localhost:8000/health`.)*
4. Open [`.gitignore`](../../.gitignore) and confirm `.env` and `.venv/` are listed.
5. Open [`.env.example`](../../.env.example) and [`app/config.py`](../../app/config.py) to see how settings map from text config to Python types.
6. Run `git status` and confirm `.env` and `.venv` are **not** listed.

## 8. Questions you should now be able to answer
1. **What is FastAPI?**
   A modern Python web framework for building HTTP APIs that automatically validates request/response data and generates interactive documentation at `/docs`.
2. **What is a virtual environment (`.venv`)?**
   An isolated folder containing its own copy of Python and `pip`-installed libraries for this project alone, preventing version conflicts with other projects on your computer.
3. **Why do secrets go in `.env` instead of Python code?**
   Code gets committed to Git and shared; putting secrets in a git-ignored `.env` file keeps private API keys out of version history while `.env.example` documents which keys are needed.
4. **What does Pydantic do?**
   It enforces data shapes and types at runtime (for example, turning environment strings into integers/booleans in `Settings`, and later guaranteeing our API JSON responses match a strict contract).

## 9. Glossary (new terms in this phase)
- **Virtual environment (`.venv`):** A self-contained Python installation for a single project.
- **FastAPI:** A Python framework for building fast, typed web APIs with automatic OpenAPI (`/docs`) pages.
- **Uvicorn:** An ASGI web server that actually runs the FastAPI application and listens for HTTP requests on a port (like `8000`).
- **Endpoint:** A specific URL path and HTTP method on an API (e.g., `GET /health`).
- **Pydantic / `pydantic-settings`:** Libraries that validate data structures and load typed configuration from `.env` files.
- **`.env` vs `.env.example`:** `.env` holds your private local settings/keys (never committed to Git); `.env.example` is the safe, empty template committed to Git.
- **`.gitignore`:** A list of file and folder patterns that Git must ignore so secrets, caches, and `.venv/` are never committed.

## 10. Next phase preview
- **Phase 1 — Sample data and ground truth:** We will write Python scripts (`reportlab` + `faker` + OpenCV) to generate 12 realistic business PDFs (clean, noisy/scanned, rotated, and mixed multi-document files) along with exact **ground-truth** JSON files so we can objectively measure accuracy later.
- **Needed from you:** Only your explicit approval (`APPROVED: proceed to Phase 1`) after reviewing Phase 0. No API key is needed yet for Phase 1.


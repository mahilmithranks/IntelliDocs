# Deploying IntelliDocs

IntelliDocs packages the FastAPI backend and the built React + Vite UI (`frontend/dist/`) into one container (`Dockerfile`). Serving both from a single origin avoids CORS configuration and supports long scan extraction requests (`REQUEST_TIMEOUT_S=300`).

> **Platform sizing note:** RapidOCR ONNX, ChromaDB MiniLM, OpenCV, and PyMuPDF require **at least 2 GB RAM** and up to **300s request timeout** for multi-page scanned PDFs (`10–25 s` per scanned page). Avoid 512 MB free tiers or 30–60s serverless timeouts (e.g., Render Free or Vercel Python lambdas) for scanned PDFs.

---

## Option 1 (Recommended): Google Cloud Run (`Dockerfile`)

Cloud Run supports **2 GiB+ RAM**, **300s HTTP timeouts**, scale-to-zero billing, and direct source deployment from `Dockerfile`.

### Prerequisites
- Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) and authenticate:
  ```powershell
  gcloud auth login
  gcloud config set project YOUR_PROJECT_ID
  ```
- Enable Cloud Run and Cloud Build APIs (first time only):
  ```powershell
  gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
  ```

### Deploy in one command
Run from the repository root (`D:\Project\IntelliDocs`):

```powershell
gcloud run deploy intellidocs `
  --source . `
  --region us-central1 `
  --allow-unauthenticated `
  --memory 2Gi `
  --cpu 2 `
  --timeout 300 `
  --set-env-vars "LLM_PROVIDER=gemini,GEMINI_MODEL=gemini-2.5-flash,WARMUP_ON_STARTUP=true,REQUEST_TIMEOUT_S=300,GEMINI_API_KEY=YOUR_GEMINI_API_KEY"
```

*(Optional: also add `,GROQ_API_KEY=YOUR_GROQ_KEY,GROQ_MODEL=qwen/qwen3.8-27b` or switch `LLM_PROVIDER=groq`. For production secrets, prefer Secret Manager `--set-secrets="GEMINI_API_KEY=gemini-key:latest"` instead of `--set-env-vars`.)*

When deployment finishes, Cloud Run prints a service URL (`https://intellidocs-xxxx.a.run.app`):
- Open `https://intellidocs-xxxx.a.run.app/` for the React UI.
- Open `https://intellidocs-xxxx.a.run.app/docs` for Swagger UI or `/health` for status.

---

## Option 2: Railway (Docker + GitHub)

1. Push your branch/repo to GitHub (`never commit .env`).
2. Create a new project in [Railway](https://railway.app/) -> **Deploy from GitHub repo** (Railway automatically detects `Dockerfile`).
3. Set **Variables** in Railway (`GEMINI_API_KEY`, optional `GROQ_API_KEY`, `LLM_PROVIDER=gemini`).
4. Ensure plan memory is **>= 2 GB** and expose the generated public domain; Railway injects `$PORT` automatically.

---

## Option 3: Local Docker Container (or VPS / EC2 / Azure VM)

Build and run locally or on any Linux VM with Docker installed:

```powershell
docker build -t intellidocs:latest .
docker run -d --name intellidocs -p 8000:8000 --env-file .env intellidocs:latest
```

Then open:
- Web UI: `http://localhost:8000/`
- API Docs: `http://localhost:8000/docs`
- Health: `curl.exe --noproxy "*" "http://localhost:8000/health"`

---

## Option 4: Local Windows Production Server (Without Docker)

```powershell
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --timeout-keep-alive 310
```

Because `frontend/dist/` now exists, FastAPI serves both the React UI (`http://localhost:8000/`) and the API (`/extract`, `/health`, `/docs`) on port `8000`.

---

## Option 5: Split Hosting (Vercel Frontend + Cloud Run / Railway Backend)

If hosting `frontend/` separately on Vercel or Netlify:
1. On the backend, set `CORS_ORIGINS=https://your-frontend.vercel.app`.
2. In the Vercel project (root directory `frontend`), set build command `npm run build`, output directory `dist`, and environment variable `VITE_API_BASE_URL=https://your-backend-url`.


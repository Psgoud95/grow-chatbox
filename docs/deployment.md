# Deployment guide

The app ships as **two Vercel projects that share one repository**:

| Piece | URL | Vercel project | Build |
|---|---|---|---|
| React UI | <https://grow-chatbox.vercel.app> | `grow-chatbox` | Vite static build from `web/` |
| FastAPI + Chroma | <https://grow-chatbox-api.vercel.app> | `grow-chatbox-api` | Python 3.12 function, FastAPI preset |

The UI calls the API directly over HTTPS, so the API's `CORS_ORIGINS` must contain the UI
origin. Both projects deploy from the repository root; nothing is built on your machine.

Why two projects instead of one: the UI build installs `web/node_modules`, and a Python
function bundle that also contains the frontend build is roughly twice the size budget.
Keeping the API project free of Node output keeps the function at **~400 MB** (the Python
limit is 500 MB).

---

## 1. Before you deploy

```powershell
# .env is already copied from .env.example; paste your key
notepad .env

# rebuild the index if the corpus changed
python -m app.ingest.loader --offline
python -m app.ingest.chunker
python -m app.ingest.chunk_qa
python -m app.ingest.indexer

# build the UI
cd web; npm install; npm run build; cd ..

# serve both from one process
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. `.env` is git-ignored; only `.env.example` belongs in Git.
Rotate any key that has appeared in a chat, log or screenshot.

---

## 2. API — Vercel Python function

Project settings (dashboard → `grow-chatbox-api` → Settings):

| Setting | Value |
|---|---|
| Framework Preset | **FastAPI** |
| Root Directory | repository root |
| Build Command | *(default)* |
| Output Directory | *(default)* |
| Install Command | *(default; Vercel runs `uv` on `requirements.txt`)* |
| Python version | pinned by [`.python-version`](../.python-version) → `3.12` |

Vercel finds the entrypoint itself: `app/main.py` defines `app`, which the docs list as a
supported entrypoint location. There is no `vercel.json` and no `api/` directory on purpose:

* the FastAPI preset routes **every** request to the ASGI app on the standard Python path;
* file-based functions in `api/` are capped at 250 MB by the legacy sandbox and Vercel
  duplicates their packages into `_vendor/` and `.vercel_python_packages/` (~2× the size).

### Environment variables

| Key | Value | Why |
|---|---|---|
| `CHROMA_DIR` | `/tmp/chroma` | Chroma needs a writable directory; only `/tmp` is writable |
| `CHROMA_MODEL_DIR` | `/tmp/chroma-models` | MiniLM ONNX cache lives outside the read-only bundle |
| `CORS_ORIGINS` | `https://grow-chatbox.vercel.app` | Browser origin allowed to call the API |
| `GROQ_API_KEY` | your key (secret) | LLM generation; empty ⇒ deterministic `extractive` mode |
| `GROQ_MODEL` | `qwen/qwen3.8-27b` | Generation model |
| `DEBUG` | `false` | keeps `/api/debug/retrieve` off |
| `MIN_SIMILARITY` | `0.42` | answerability gate |

Add or change the Groq key in **Settings → Environment Variables**, then redeploy
(`npx vercel deploy --prod` in `grow-chatbox-api`). `/api/health` reports
`"mode": "llm"` once the key is present.

### How the read-only filesystem is handled

* `app/core/runtime.py` runs at startup on Vercel: if `/tmp/chroma` has no
  `chroma.sqlite3`, it copies the bundled `Data/chroma` there (or rebuilds the index from
  `chunks.jsonl` when the bundle has none, which is what a deploy straight from Git does).
* `app/ingest.indexer.get_embedding_function()` points Chroma's ONNX model cache at
  `CHROMA_MODEL_DIR`, so the MiniLM model downloads to `/tmp` on the first query.
* `app/core/logging.py` falls back to stdout when `Data/logs` cannot be created.

`Data/chroma` stays out of Git; the deployed function has it because the CLI uploads the
working tree, and a Git-based deploy rebuilds it on the first cold start instead.

### Cold starts and state

The first request in a new instance stages the index and downloads the ~80 MB ONNX model
into `/tmp` (a few seconds); later requests are sub-second. Sessions and rate limits are
in memory, so a follow-up question can lose its scheme if Vercel routes it to a different
instance. For a single-session demo this is rare; add a shared store if it matters.

### Deploy

```powershell
$env:VERCEL_TOKEN = "<token>"          # never commit this
npx vercel link --project grow-chatbox-api
npx vercel deploy --prod --yes --token $env:VERCEL_TOKEN
```

Verify:

```powershell
curl https://grow-chatbox-api.vercel.app/api/health
curl https://grow-chatbox-api.vercel.app/api/corpus
curl -X POST https://grow-chatbox-api.vercel.app/api/chat `
  -H "Content-Type: application/json" `
  -d '{"message":"What is the expense ratio of HDFC Mid Cap Fund?","stream":false}'
```

---

## 3. UI — Vercel static project

Project `grow-chatbox`, settings:

| Setting | Value |
|---|---|
| Framework Preset | Vite |
| Root Directory | repository root |
| Install Command | `npm --prefix web ci` |
| Build Command | `npm --prefix web ci && npm --prefix web run build` |
| Output Directory | `web/dist` |
| Environment | `VITE_API_BASE=https://grow-chatbox-api.vercel.app` |

`VITE_API_BASE` is inlined at build time, so changing it needs a redeploy.

```powershell
npx vercel link --project grow-chatbox
npx vercel deploy --prod --yes --token $env:VERCEL_TOKEN
```

### Changing the API URL

1. UI project → Settings → Environment Variables → update `VITE_API_BASE` → redeploy.
2. API project → Environment → set `CORS_ORIGINS` to the UI origin (comma-separate preview
   domains) → redeploy.
3. Re-run the checklist in [section 5](#5-post-deploy-checklist).

---

## 4. Alternative: Render backend

[`render.yaml`](../render.yaml) still describes the same API as a normal long-lived
process, for cases where the Vercel function bundle limit is too tight:

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Psgoud95/grow-chatbox)

Then set the UI's `VITE_API_BASE` to the Render URL and its origin in `CORS_ORIGINS`.
Build command: `pip install -r requirements.txt` followed by the loader/chunker/chunk_qa/
indexer steps; start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. That host
gives a writable disk, so `CHROMA_DIR`/`CHROMA_MODEL_DIR` can stay at their defaults.

---

## 5. Post-deploy checklist

- [ ] `GET /api/health` → `200`, `index_loaded: true`, expected `mode`
- [ ] `GET /api/corpus` → exactly **5** pages, 62 chunks in `/api/meta`
- [ ] Expense-ratio question → correct value, one Groww citation, last-updated date
- [ ] Follow-up "What about the minimum SIP?" inherits the previous scheme
- [ ] "Should I buy…?" → refusal, not an answer
- [ ] PAN message → `pii_blocked`, no echo, no citation
- [ ] "HDFC Small Cap" → `out_of_scope`
- [ ] Statement-download question → `insufficient_context`
- [ ] Browser console shows no CORS or mixed-content errors
- [ ] SSE types the answer out instead of rendering it all at once
- [ ] `Facts-only. No investment advice.` is visible in the UI
- [ ] `GROQ_API_KEY` exists only in the Vercel dashboard, never in Git

---

## 6. Common deployment failures

| Symptom | Cause / fix |
|---|---|
| `LAMBDA_SIZE_EXCEEDED` | bundle over 500 MB: move ingestion/test-only packages out of `requirements.txt`, or switch to the Render service |
| `NOW_SANDBOX_WORKER_MAX_LAMBDA_SIZE` (250 MB) | the app was deployed as an `api/*.py` file function; use the FastAPI preset with the `app/main.py` entrypoint instead |
| `index_loaded: false` in health | `Data/` did not reach the function; check the deployment's file list, or let the cold-start rebuild run |
| First answer takes 5–20 s | new instance: index staging + ONNX model download into `/tmp`; later requests are warm |
| `mode: extractive` | `GROQ_API_KEY` missing or invalid on the API project; redeploy after adding it |
| `CORS policy` error in the browser | add the exact UI origin to `CORS_ORIGINS` and redeploy the API |
| 401 / Vercel login page | Deployment Protection is on for that environment; disable it for production or use the public alias |
| SSE arrives in one chunk | a proxy is buffering `/api/chat`; Vercel streams natively, so check custom rewrites |
| Follow-up loses the scheme | the request hit a different function instance; state is per instance |

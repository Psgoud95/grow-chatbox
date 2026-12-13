# Deployment guide

This app is a **FastAPI service with a persistent Chroma index and local ONNX
embeddings**, plus a static React UI. That shape matters for hosting: the API wants a
normal long-lived process with a writable disk, while the UI is a static bundle.

**Recommended topology**

```
Vercel (static React UI)  ──HTTPS──►  Render / Railway / Fly.io (FastAPI + Chroma)
        web/dist                         uvicorn app.main:app
```

Vercel is an excellent host for the UI. Running the whole app as Vercel serverless
functions is possible in principle but fights three platform limits — see
[All-Vercel option](#all-vercel-option-not-recommended).

**This deployment**

| Piece | URL | Host | Source |
|---|---|---|---|
| React UI | <https://grow-chatbox.vercel.app> | Vercel (`grow-chatbox`) | built from `web/` |
| API | <https://grow-chatbox-api.onrender.com> | Render (`render.yaml`) | repository `main` |

The UI talks to the API directly over HTTPS (no proxy), so the backend's `CORS_ORIGINS`
must contain the Vercel origin. Both services rebuild from the repository; no build
output is committed.

---

## 1. Before you deploy

### Local test

```powershell
# .env already copied from .env.example; paste your key
notepad .env

# rebuild the index if the corpus changed
& "C:\Users\Vertage\AppData\Local\Programs\Python\Python312\python.exe" -m app.ingest.loader --offline
& "C:\Users\Vertage\AppData\Local\Programs\Python\Python312\python.exe" -m app.ingest.chunker
& "C:\Users\Vertage\AppData\Local\Programs\Python\Python312\python.exe" -m app.ingest.chunk_qa
& "C:\Users\Vertage\AppData\Local\Programs\Python\Python312\python.exe" -m app.ingest.indexer

# build the UI
$env:PATH = "C:\Users\Vertage\AppData\Local\Programs\node\v22;" + $env:PATH
cd web; npm install; npm run build; cd ..

# serve
& "C:\Users\Vertage\AppData\Local\Programs\Python\Python312\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. With a key in `.env`, `/api/health` reports
`"mode": "llm"`-capable generation and answers are written by
`qwen/qwen3.8-27b`; without one it stays in deterministic `extractive` mode.

### Never commit secrets

`.env` is ignored by `.gitignore`. Only `.env.example` belongs in the repository.
Rotate any key that was ever pasted into a chat, log or screenshot.

---

## 2. Push the repository

Git is **not installed** on the current machine (`git` is not on `PATH`). Install it
first (winget: `winget install --id Git.Git -e --source winget`), then reopen the
terminal.

```powershell
git init
git add .
git commit -m "Groww HDFC facts-only RAG chatbot"
git branch -M main
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```

What is committed: `app/`, `web/` (without `node_modules`/`dist`), `config/`, `tests/`,
`scripts/`, `docs/`, `Data/raw` (2.1 MB of snapshots), `Data/processed`,
`Data/index`, `Data/eval`. Excluded: `.env`, `Data/chroma`, `web/node_modules`,
`web/dist`, caches.

`Data/chroma` is intentionally rebuildable. Both deployment paths below rebuild it
during the deploy (or you can commit its 1.4 MB and skip the index steps).

---

## 3. Backend — Render (recommended)

Render runs a normal process with a writable disk, which is what Chroma and ONNX expect.

### One-click blueprint (used for this deployment)

The repository ships [`render.yaml`](../render.yaml), so the service can be created without
clicking through every field:

1. Open
   <https://render.com/deploy?repo=https://github.com/Psgoud95/grow-chatbox>
   (the **Deploy to Render** button in the README) and authorize Render for GitHub.
2. Render reads `render.yaml` and shows one service, `grow-chatbox-api`, on the free plan in
   Singapore. Apply the blueprint.
3. When prompted for `GROQ_API_KEY`, paste the key (it is stored as a secret, never in git).
   Leaving it blank deploys in deterministic `extractive` mode.
4. Wait for the build (installs requirements, rebuilds extraction → chunks → Chroma, downloads
   the MiniLM ONNX model once) and the health check on `/api/health`.
5. The service URL is `https://grow-chatbox-api.onrender.com` (or the name Render shows if that
   subdomain is taken). If it differs, update `VITE_API_BASE` in the Vercel project and
   `CORS_ORIGINS` here, then redeploy both — see [Changing the API URL](#changing-the-api-url).

Free instances spin down after ~15 minutes idle; the first request afterwards can take 30–60 s.
ONNX + Chroma want roughly 400 MB, which is close to the free 512 MB ceiling — if the service
logs an out-of-memory restart, move it to a 2 GB (`starter`) instance; nothing else changes.

### Manual setup

1. **New → Web Service**, connect the repository.
2. **Runtime:** Python 3.12.
3. **Build command:**

   ```bash
   pip install -r requirements.txt && \
   python -m app.ingest.loader --offline && \
   python -m app.ingest.chunker && \
   python -m app.ingest.chunk_qa && \
   python -m app.ingest.indexer
   ```

   The loader uses the committed HTML (`--offline`), so no scraping happens at deploy
   time. The indexer creates `Data/chroma` and downloads the ONNX MiniLM model once
   during the build.

4. **Start command:**

   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```

5. **Health check path:** `/api/health`
6. **Instance:** at least **1 GB RAM** recommended (ONNX + Chroma + Python). A free
   instance may work but spins down after inactivity; the first request after a cold
   start can take several seconds.
7. **Environment:**

   | Key | Value |
   |---|---|
   | `PYTHON_VERSION` | `3.12.10` |
   | `GROQ_API_KEY` | your key (secret) |
   | `GROQ_MODEL` | `qwen/qwen3.8-27b` |
   | `CORS_ORIGINS` | `https://<your-app>.vercel.app` (comma-separate preview URLs if needed) |
   | `DEBUG` | `false` |
   | `MIN_SIMILARITY` | `0.42` |
   | `ALLOW_EXTRACTIVE_FALLBACK` | `true` |

8. Deploy, then verify:

   ```bash
   curl https://<api-host>/api/health
   curl -X POST https://<api-host>/api/chat \
     -H "Content-Type: application/json" \
     -d '{"message":"What is the expense ratio of HDFC Mid Cap Fund?","stream":false}'
   ```

### Railway / Fly.io

The same contract applies: Python 3.12, `pip install -r requirements.txt`, build the
index once, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Railway sets
`$PORT`; Fly.io needs a `Dockerfile` or `fly launch` with an internal port of 8000.
Keep a single instance: sessions and the rate limiter are in memory.

### Backend environment reference

| Variable | Required | Purpose |
|---|---|---|
| `GROQ_API_KEY` | recommended | LLM generation; empty = extractive mode |
| `GROQ_MODEL` | no | defaults to `qwen/qwen3.8-27b` |
| `CORS_ORIGINS` | yes for split deploy | comma-separated allowed browser origins |
| `CHROMA_DIR` | no | `Data/chroma` by default; point to `/tmp` only on serverless |
| `MIN_SIMILARITY` | no | answerability gate, default `0.42` |
| `DEBUG` | no | keep `false` in production (`/api/debug/retrieve`) |
| `RATE_LIMIT_*`, `SESSION_TTL_MINUTES` | no | defaults are demo-appropriate |

---

## 4. Frontend — Vercel

The production project is already created (`grow-chatbox`, framework Vite, output `dist`,
build env `VITE_API_BASE=https://grow-chatbox-api.onrender.com`) and serves
<https://grow-chatbox.vercel.app>.

Redeploy after a UI change, from `web/` with the Vercel CLI:

```powershell
$env:VERCEL_TOKEN = "<token>"      # never commit this
npx vercel@latest deploy --prod --yes --token $env:VERCEL_TOKEN
```

To make Vercel rebuild automatically on every push instead, install the GitHub app for the
account (<https://github.com/apps/vercel>) and relink the project to
`Psgoud95/grow-chatbox` with **Root Directory** `web`. The settings otherwise match a manual
import:

1. **Add New → Project**, import the same repository.
2. **Root Directory:** `web`
3. **Framework Preset:** Vite (auto-detected)
4. **Install Command:** `npm ci`
5. **Build Command:** `npm run build`
6. **Output Directory:** `dist`
7. **Environment Variables** (Production **and** Preview):

   | Key | Value |
   |---|---|
   | `VITE_API_BASE` | `https://<api-host>` (no trailing slash) |

   Vite inlines this at build time, so changing it requires a redeploy.

8. Deploy. Then add the final Vercel domain to the backend's `CORS_ORIGINS` and
   redeploy/restart the backend.

### Changing the API URL

If the Render service lands on a different subdomain:

1. Vercel → `grow-chatbox` → Settings → Environment Variables → set `VITE_API_BASE` to the
   new origin, then redeploy (the value is baked into the bundle).
2. Render → `grow-chatbox-api` → Environment → set `CORS_ORIGINS` to
   `https://grow-chatbox.vercel.app` (comma-separate any preview domains), then restart.
3. Re-run the checklist in [section 6](#6-post-deploy-checklist).

### Alternative: proxy `/api` through Vercel

If you prefer the browser to see one origin, add `web/vercel.json`:

```json
{
  "rewrites": [
    { "source": "/api/:path*", "destination": "https://<api-host>/api/:path*" }
  ]
}
```

Then `VITE_API_BASE` can stay empty and CORS is not involved. This adds one more hop
and another place SSE can buffer; test the streaming path before relying on it.

---

## 5. All-Vercel option (not recommended)

You *can* put FastAPI on Vercel's Python runtime, but this app stresses the platform:

| Constraint | Effect on this app |
|---|---|
| Function bundle size limit (250 MB unzipped) | `chromadb` + `onnxruntime` + `numpy` is heavy and can approach/exceed the limit |
| Read-only filesystem except `/tmp` | Chroma's SQLite/WAL writes fail; the index must be copied to `/tmp` at cold start, and `Data/logs/app.log` must fall back to stdout |
| Cold starts | loading ONNX + opening Chroma on every new instance is slow; the model may need downloading unless cached in the bundle |
| In-memory sessions | follow-up questions can land on a different instance and lose scheme context |
| Request duration limits | long SSE streams and slow cold starts are bounded |
| No persistent disk | a rebuilt index is not shared between instances |

If you still want to try, the minimum shape is:

```python
# api/index.py
from app.main import app  # Vercel's Python runtime picks up the ASGI `app`
```

```json
{
  "buildCommand": "npm --prefix web ci && npm --prefix web run build",
  "outputDirectory": "web/dist",
  "functions": {
    "api/index.py": { "maxDuration": 60, "memory": 1024 }
  },
  "rewrites": [{ "source": "/(.*)", "destination": "/api/index" }]
}
```

Then you must also:

* commit or bundle `Data/chroma` (remove it from `.gitignore`);
* copy it to `/tmp/chroma` on startup and set `CHROMA_DIR=/tmp/chroma`;
* make file logging optional so a read-only FS cannot crash startup;
* verify that FastAPI sees the original `/api/chat` path after the rewrite;
* test SSE through the platform, since buffering breaks the typing effect;
* accept that follow-ups and rate limits are per-instance.

This is a code change and an operational risk, which is why the split deployment is the
recommendation for this stack.

---

## 6. Post-deploy checklist

- [ ] `GET /api/health` → `200`, `index_loaded: true`, expected `mode`
- [ ] `GET /api/corpus` → exactly **5** pages, non-zero chunk counts
- [ ] Expense-ratio question → correct value, one Groww citation, last-updated date
- [ ] Follow-up "What about the minimum SIP?" inherits the previous scheme
- [ ] "Should I buy…?" → refusal, not an answer
- [ ] PAN message → `pii_blocked`, no echo, no citation
- [ ] "HDFC Small Cap" → `out_of_scope`
- [ ] Statement-download question → `insufficient_context`
- [ ] Browser console has no CORS or mixed-content errors
- [ ] SSE answer types out instead of appearing all at once
- [ ] `Facts-only. No investment advice.` is visible in the UI
- [ ] `GROQ_API_KEY` is set only in the host dashboard, never in git

## 7. Common deployment failures

| Symptom | Cause / fix |
|---|---|
| `CORS policy` error in the browser | add the exact Vercel origin to `CORS_ORIGINS`, restart the API |
| `index_loaded: false` in health | the deploy skipped the ingest/index build, or `Data/chroma` is missing; run the build steps |
| First answer takes 10–30 s | cold start + ONNX model load; use a paid always-on instance or keep it warm |
| `mode: extractive` | `GROQ_API_KEY` missing/invalid on the backend; check logs, redeploy |
| 502 on `/api/chat` | function/process memory too low for ONNX; raise RAM |
| Follow-up loses the scheme | multiple backend instances; pin to one instance |
| SSE arrives in one chunk | a proxy is buffering; disable compression/buffering for `/api/chat` |

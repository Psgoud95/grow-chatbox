# Groww MF Answers — facts-only HDFC Mutual Fund FAQ

A retrieval-augmented chat assistant that answers **factual** questions about four HDFC Mutual Fund
schemes and the HDFC AMC overview, using **only** five official Groww pages as its corpus.

Every answer is at most three sentences, carries exactly one citation link, a "Last updated from
sources" date, and the disclaimer **"Facts-only. No investment advice."** Advice, performance,
tax-advice and portfolio questions are refused with a relevant official link, and personal data
(PAN, Aadhaar, account numbers, OTPs, emails, phone numbers) is rejected before it reaches retrieval
or logs.

```
Corpus (5 Groww pages) -> Load -> Chunk -> Embed -> Retrieve -> Guard -> Answer -> API -> React UI
```

---

## 1. Stack

| Layer | Choice |
|---|---|
| Embeddings | `all-MiniLM-L6-v2` (384-d), served locally by Chroma's ONNX runtime (`ONNXMiniLM_L6_V2`) |
| Vector store | ChromaDB 1.5.9 (persistent, cosine) |
| Lexical search | BM25 (`rank-bm25`) fused with dense results using Reciprocal Rank Fusion |
| Reranking | MMR (`lambda=0.7`) plus scheme/fact-type boosts and a hard scheme scope |
| Generation | Groq `qwen/qwen3.8-27b` (JSON mode), with a grounded extractive fallback when no key is set |
| API | FastAPI + SSE streaming |
| UI | React 18 + Vite, hand-authored CSS design system |
| Tests | pytest (49 tests), golden-set evaluator (85 cases) |

---

## 2. Quickstart (Windows, PowerShell)

Prerequisites: Python 3.12, Node 20+.

```powershell
# 1. Python environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # optional: add GROQ_API_KEY

# 2. Build the knowledge base (raw HTML is already committed under Data/raw)
python -m app.ingest.loader --offline    # --refresh re-downloads the 5 pages
python -m app.ingest.chunker
python -m app.ingest.chunk_qa
python -m app.ingest.indexer

# 3. Build and serve the UI (FastAPI serves web/dist at /)
cd web
npm install
npm run build
cd ..

python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. API docs: <http://127.0.0.1:8000/docs>.

Frontend hot-reload instead of a static build:

```powershell
# terminal 1
python -m uvicorn app.main:app --port 8000
# terminal 2
cd web; npm run dev        # http://localhost:5173, proxies /api to :8000
```

> On this machine Python and Node are not on `PATH`. Use the full paths from the section
> [Troubleshooting](#12-troubleshooting) or add them to `PATH` first.

### Environment

`.env` (see `.env.example`):

| Key | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | empty | Enables LLM generation. Empty = deterministic extractive mode |
| `GROQ_MODEL` | `qwen/qwen3.8-27b` | Generation model |
| `DEBUG` | `false` | Enables `POST /api/debug/retrieve` |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated browser origins allowed to call the API (add your Vercel URL for a split deploy) |
| `MIN_SIMILARITY` | `0.42` | Dense similarity gate for "answerable" |
| `RATE_LIMIT_REQUESTS` | `20` | Requests per session per window |
| `RATE_LIMIT_WINDOW_SECONDS` | `300` | Rate-limit window |

Without a Groq key the app still answers every in-scope factual question from the verified fact
dictionary (`Data/index/facts.json`); the response `mode` is `extractive` instead of `llm`.

---

## 3. Corpus (exactly five pages)

| ID | Page | Role |
|---|---|---|
| `amc_hdfc` | [HDFC Mutual Fund — AMC overview](https://groww.in/mutual-funds/amc/hdfc-mutual-funds) | AMC AUM, scheme count, age |
| `hdfc_large_cap_direct` | HDFC Large Cap Fund — Direct Growth | Scheme facts |
| `hdfc_flexi_cap_direct` | HDFC Flexi Cap Fund — Direct Plan Growth (legacy slug `hdfc-equity-fund-direct-growth`) | Scheme facts |
| `hdfc_elss_direct` | HDFC ELSS Tax Saver Fund — Direct Plan Growth | Scheme facts, 3-year lock-in |
| `hdfc_mid_cap_direct` | HDFC Mid Cap Fund — Direct Growth | Scheme facts |

Snapshot date: **07 Dec 2026**. Raw HTML is stored in `Data/raw/`; extracted sections and facts in
`Data/processed/`. Nothing else is crawled, and links inside the pages are never followed.

---

## 4. API

| Method | Route | Description |
|---|---|---|
| `POST` | `/api/chat` | `{message, session_id?, stream?}` → JSON answer, or SSE when `stream=true` |
| `GET` | `/api/health` | Liveness + index/model status |
| `GET` | `/api/corpus` | The five pages, section titles, chunk counts, fetch dates |
| `GET` | `/api/examples` | Three starter questions + disclaimer |
| `GET` | `/api/meta` | Index manifest (model, dim, chunk count, build time) |
| `POST` | `/api/debug/retrieve` | Retrieval debug view (only when `DEBUG=true`) |

SSE event order: `status(checking)` → `status(answering)` → `delta…` → `citation` → `done`.

Response contract:

```json
{
  "answer": "The expense ratio of HDFC Mid Cap Fund is 0.73%.",
  "citation": {
    "title": "HDFC Mid Cap Fund — Direct Growth",
    "url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
    "section": "Scheme snapshot",
    "fetched_at": "2026-12-07T12:19:02Z",
    "source_id": "hdfc_mid_cap_direct"
  },
  "last_updated": "07 Dec 2026",
  "confidence": 0.75,
  "mode": "extractive",
  "verdict": "answered",
  "session_id": "..."
}
```

`verdict` values: `answered`, `refused`, `pii_blocked`, `insufficient_context`, `out_of_scope`,
`needs_scheme`, `rate_limited`.

---

## 5. Guardrails

| Stage | Behaviour |
|---|---|
| PII | PAN (regex), Aadhaar (regex + Verhoeff checksum), phone, email, OTP, account number → refused, values never echoed or logged |
| Advice / opinion | "should I…", "is it good…", "better…", "recommend…" → refusal + AMC link |
| Performance | returns, CAGR, "how much would X have grown" → refusal |
| Tax advice | "how much tax…", "ELSS or PPF…" → refusal |
| Portfolio | "my portfolio", "allocate", "5 lakh to invest" → refusal |
| Off-topic | RBI, weather, crypto, elections, etc. → refusal |
| Prompt injection | "ignore previous instructions" → refusal |
| Scope | Named scheme not in the five pages → `out_of_scope` |
| Scheme missing | "What is the expense ratio?" with no scheme → `needs_scheme` |
| Not in corpus | Statement download, bank changes → `insufficient_context` |
| Output | ≤3 sentences, one allow-listed citation, no advice language, no un-grounded numbers, no PII echo |

**Deliberate omissions:** the pages' "launched on 10 Dec 1999" line is the AMC incorporation date
repeated on every scheme page, so scheme launch dates are not published (asking for one yields
`insufficient_context`). Exit-load history rows are trimmed to the current value.

---

## 6. Evaluation

```powershell
python -m app.eval.run_eval                  # full golden set (85 cases)
python -m app.eval.run_eval --retrieval-only # source-routing only
python -m app.eval.run_eval --kind refusal   # one slice
```

Latest run (`Data/eval/report.md`):

| Metric | Value | Target |
|---|---|---|
| Cases | 85 | – |
| Factual accuracy | **1.00** | ≥ 0.90 |
| Refusal accuracy | **1.00** | ≥ 0.95 |
| PII block rate | **1.00** | 1.00 |
| Citation validity | **1.00** | 1.00 |
| Answer contract | **1.00** | ≥ 0.95 |
| Groundedness | **1.00** | – |
| Latency p50 / p95 | ~355 ms / ~730 ms | – |

Tests:

```powershell
python -m pytest -q      # 49 passed
```

---

## 7. Project layout

```
app/
  api/          routes, schemas, SSE
  core/         config, logging, utils, errors, chroma_compat
  ingest/       loader, extractor, chunker, chunk_qa, indexer, manifest
  retrieval/    query_parser, hybrid_retriever (dense + BM25 + RRF + MMR)
  guardrails/   pii, input_guard, output_guard, responses
  generation/   prompt_builder, groq_client, answer_assembler
  services/     orchestrator, session_store
  eval/         run_eval
config/         sources.yaml (allow-list), guardrails.yaml (lexicons)
Data/
  raw/          five downloaded HTML snapshots
  processed/    extracted sections + facts per page
  index/        chunks.jsonl, facts.json, reports, index_manifest.json
  eval/         golden_set.jsonl, report.md, report.json
  chroma/       persistent vector store
web/            React + Vite chat UI
tests/          49 pytest tests
scripts/        retrieval_smoke.py, ask_smoke.py, build_golden_set.py, demo.py
docs/           rag_walkthrough.md, deployment.md
```

---

## 8. Design decisions & deviations

1. **Chroma over a bespoke index** — the mandated stack; persistence and metadata filtering keep
   scheme scoping exact.
2. **ONNX embeddings instead of PyTorch** — `ONNXMiniLM_L6_V2` runs the same all-MiniLM-L6-v2
   weights (384-d) without a 2 GB torch install. Documented deviation from
   `sentence-transformers`; the model identity is unchanged.
3. **Hand-authored CSS instead of Tailwind** — removes a build dependency while keeping a tokenised
   design system (Groww green, 8-pt spacing, 22 px radii). Documented deviation.
4. **Extractive fallback** — guarantees the demo works offline and never fabricates a number. The
   Groq path is used automatically when `GROQ_API_KEY` is present.
5. **PII returns HTTP 200 with `verdict=pii_blocked`** — the UI explains the policy; a 422 would show
   a validation error instead of guidance.
6. **No scheme launch dates** — the source repeats the AMC date on every page; publishing it would be
   wrong.
7. **`insufficient_context` over guessing** — statement downloads and bank changes genuinely do not
   exist in the five pages.

---

## 9. Session & privacy

* Sessions are in-memory only (30-minute TTL, max 2,000), keyed by an opaque UUID. Chat text is never
  written to disk.
* PII is detected before retrieval and is never echoed, stored, or logged; the logger records only
  event names and PII *types*.
* Request bodies are capped at 500 characters (Pydantic) and 4 KB at the HTTP layer.
* Rate limit: 20 requests / 5 minutes per session.

---

## 10. Rebuilding after a source change

```powershell
python -m app.ingest.loader --refresh   # re-download the five allow-listed pages
python -m app.ingest.chunker
python -m app.ingest.chunk_qa
python -m app.ingest.indexer            # idempotent upsert + prune
python scripts/build_golden_set.py      # facts changed -> regenerate expectations
python -m app.eval.run_eval
```

---

## 11. Make targets

`make api`, `make web`, `make ingest`, `make chunk`, `make index`, `make eval`, `make test`,
`make lint`, `make demo`, `make install`, `make clean`. On Windows without `make`, each target maps
to the command shown in [Quickstart](#2-quickstart-windows-powershell).

`make demo` drives the running API through 12 turns (facts, follow-up, refusals, scope, PII,
insufficiency) and fails if any answer breaks the contract. `make lint` is a syntax check
(`compileall`); install `ruff` for style linting.

## 12. Deployment

| Piece | URL | Vercel project |
|---|---|---|
| Chat UI | <https://grow-chatbox.vercel.app> | `grow-chatbox` (static Vite build) |
| API | <https://grow-chatbox-api.vercel.app> | `grow-chatbox-api` (Python 3.12, FastAPI preset) |

Both run on Vercel from this repository. The API function stages `Data/chroma` into `/tmp`
at startup (`app/core/runtime.py`), caches the ONNX model in `/tmp`, and logs to stdout,
because the bundle is read-only; its bundle is ~400 MB against the 500 MB Python limit.
Set `GROQ_API_KEY` in the `grow-chatbox-api` project's environment to switch from
`extractive` to `llm` mode. `render.yaml` remains as an alternative long-lived host.
Steps, environment variables and failure modes: [`docs/deployment.md`](docs/deployment.md).

---

## 13. Troubleshooting

**`cygrpc` DLL blocked / `import grpc` fails.** Some Windows application-control policies block the
gRPC native DLL that Chroma imports for telemetry even when telemetry is off. `app/core/chroma_compat.py`
installs an inert stub for the unused OTLP exporter; it is imported by the indexer and retriever before
`chromadb`. Telemetry stays disabled.

**Chroma fails to load `onnxruntime` / a C++ runtime DLL is missing.** Install the Microsoft Visual C++
Redistributable (x64) and reopen the terminal. This machine needed it before Chroma 1.5.x would import;
Chroma 0.5.x cannot be used at all here because its `chroma-hnswlib` wheel fails to build.

**`'node' is not recognized` while installing `esbuild`.** Prepend Node to `PATH` for the npm command:

```powershell
$env:PATH = "C:\Users\<you>\AppData\Local\Programs\node\v22;" + $env:PATH
npm install
```

**`₹` prints as `?` in the console.** Set `$env:PYTHONIOENCODING="utf-8"` before running Python.

**Answers say `mode: extractive`.** No `GROQ_API_KEY` is configured — expected, and fully functional.
Add the key to `.env` and restart uvicorn to switch to `qwen/qwen3.8-27b`.

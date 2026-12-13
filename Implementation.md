# Implementation Plan — Groww MF FAQ Assistant

Derived from `PRD.md` v1.0 and `architecture.md` · 12 phases, each independently demoable.

**Build order follows the RAG pipeline itself**, so every phase produces a visible artifact:

```
P0 Setup → P1 Corpus → P2 Loading → P3 Chunking → P4 Embedding → P5 Retrieval
        → P6 Generation → P7 Guardrails → P8 API → P9 UI → P10 Hardening → P11 Handoff
```

| Phase | Name | RAG stage | Est. | Gate artifact |
|---|---|---|---|---|
| 0 | Foundation & scaffolding | — | 0.5 d | `make dev` boots empty app |
| 1 | Corpus contract & manifest | — | 0.5 d | `sources.yaml` + allow-list test |
| 2 | **Loading** | Load | 1 d | `Data/processed/*.json` + `load_report.json` |
| 3 | **Chunking** | Chunk | 1 d | `Data/index/chunks.jsonl` + `chunk_report.json` |
| 4 | **Embedding** | Embed | 0.5 d | Chroma collection + `index_manifest.json` |
| 5 | **Retrieval** | Retrieve | 1.5 d | `/api/debug/retrieve` + recall report |
| 6 | Generation & citations | Generate | 1.5 d | CLI answer with valid citation |
| 7 | Guardrails | Guard | 1 d | refusal/PII/advice test suite green |
| 8 | API layer & streaming | — | 1 d | SSE chat endpoint |
| 9 | Chat UI | — | 2 d | Polished chat screen |
| 10 | Eval & hardening | — | 1.5 d | `make eval` report |
| 11 | Demo, docs, handoff | — | 0.5 d | README + demo script |

> Total ≈ 12.5 dev-days. Phases 0–5 are strictly sequential; 6–7 are sequential; 8–9 can overlap with 10.

---

## Global Definition of Done (applies to every phase)

- [ ] Code lives in the paths defined in `architecture.md` §19.
- [ ] `ruff check . && ruff format --check .` clean; `mypy app` has no new errors.
- [ ] New logic has at least one unit test; `pytest` green.
- [ ] No secrets, no PII, no hard-coded Groww URLs outside `config/sources.yaml`.
- [ ] Phase CLI/endpoint runs from a clean checkout following only the README.
- [ ] Phase notes appended to `CHANGELOG.md` (one line) with artifact paths.

---

# Phase 0 — Foundation & Scaffolding

**Objective:** a runnable skeleton with config, logging, error types, and a health endpoint. No RAG logic yet.

### Tasks

1. **Repo layout** exactly as `architecture.md` §19; add `.gitignore` (`Data/chroma/`, `.env`, `node_modules`, `__pycache__`, `.venv`).
2. **Python env:** `pyproject.toml` with `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `httpx`, `selectolax`, `trafilatura`, `tiktoken`, `sentence-transformers`, `chromadb`, `rank-bm25`, `rapidfuzz`, `pytest`, `ruff`, `mypy`. Pin versions; lock file committed.
3. **Frontend scaffold:** `npm create vite@latest web -- --template react-ts`, add Tailwind, `npm run dev` serves a blank chat shell at `:5173` proxying `/api` to `:8000`.
4. **`app/core/config.py`:** `Settings(BaseSettings)` reading every key in `architecture.md` §14; fail fast if `GROQ_API_KEY` missing *except* in `--offline` mode.
5. **`app/core/logging.py`:** JSON-lines logger with `trace_id`, level, module; helper `timed(stage)` context manager.
6. **`app/core/errors.py`:** `AppError(code, message, status)`, subclasses `PIIError`, `UpstreamError`, `IndexUnavailable`.
7. **`app/main.py`:** app factory, CORS for localhost, `GET /api/health` returning `{status, index_loaded, model, embedding_model}`.
8. **`Makefile`:** `install`, `dev`, `api`, `web`, `ingest`, `chunk`, `index`, `eval`, `test`, `lint`, `clean` (targets may be stubs until later phases).
9. **Verify Groq model:** one-off `scripts/check_groq.py` calling `/models` and a 5-token completion with `qwen/qwen3.8-27b`. Record result in `docs/groq_model_check.md`. If the ID 404s, log the working alternative and set it in `.env` (keep the mandated ID as default in `.env.example`).

### Acceptance

- `make dev` → `GET /api/health` returns 200 with `index_loaded:false`.
- `make web` renders the empty shell, no console errors.
- `pytest` runs (0 tests is fine) and `ruff` passes.

### Risk / watch-out
Groq model availability is the only Phase-0 blocker — resolve it now, not in Phase 6.

---

# Phase 1 — Corpus Contract & Source Manifest

**Objective:** encode the *only* five permitted pages as data, with aliases and allow-list enforcement.

### Tasks

1. Write `config/sources.yaml` exactly as `architecture.md` §5.1 (5 pages, ids, titles, scheme, category, aliases incl. `HDFC Equity Fund` → Flexi Cap).
2. `app/ingest/manifest.py`: Pydantic models `SourcePage`, `Manifest`; loader + validation (unique ids, https, host == groww.in, path prefix `/mutual-funds/`).
3. `is_allowed(url)` helper: normalise (strip query/fragment/trailing slash), exact-match against manifest paths, reject any other host/path.
4. **Alias map builder:** `scheme_aliases -> source_id`, plus canonical scheme names. Export `Data/index/alias_map.json`.
5. `config/guardrails.yaml`: advice lexicon, performance lexicon, tax-advice lexicon, off-topic signals, PII patterns (regex strings), educational fallback source ids.
6. Tests: `tests/test_manifest.py` — count == 5, no duplicate URLs, allow-list rejects `https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth`, alias resolves "HDFC Equity Fund" → flexi id.

### Acceptance

- `python -m app.ingest.manifest --check` prints 5 pages, 1 AMC + 4 schemes, alias count.
- Any URL not in the manifest is rejected by `is_allowed` (test-proven).

---

# Phase 2 — Loading Stage

**Objective:** convert the 5 pages into clean, metadata-rich documents + committed snapshots. No crawling.

### Tasks

1. `app/ingest/loader.py` — CLI: `python -m app.ingest.loader --refresh | --offline [--only id]`.
   - For each manifest page: `is_allowed` → fetch (httpx, UA from settings, 20 s timeout, 3 retries with 0.5/1/2 s backoff, 1 req/s) **or** read `Data/raw/<id>.html`.
   - Resolve redirects and re-assert allow-list; write `Data/raw/<id>.html` + record `sha256`, `fetched_at`, `status_code`.
   - Per-page try/except → collect into `Data/index/load_report.json`; never abort the whole run.
2. `app/ingest/extractor.py` — strategy in `architecture.md` §6:
   - Try `__NEXT_DATA__` / `ld+json` for structured fund data.
   - Else `trafilatura.extract` on the article container; fallback selector chain (`main`, `article`, `[class*=scheme]`).
   - Strip nav/footer/related/app-download/cookie/disclaimer boilerplate; convert links to anchor text (**no URL harvesting**).
   - Build ordered `sections[]` from heading hierarchy; normalise whitespace and currency symbols.
   - Flag `thin_content` if < 400 chars.
3. `app/ingest/fact_cards.py` — extract the 7 fact types via label/value patterns (see `architecture.md` §5.2). Regex per fact, each capture keeps surrounding sentence as evidence. Confidence = pattern specificity; ambiguous → `null` + warning (never guess).
4. `app/ingest/writer.py` — atomic writes of `Data/processed/<id>.json` (tmp + rename) and `Data/index/facts.json`.
5. `scripts/inspect_extract.py --id <id>` — prints first 40 lines per section, extracted facts, and char counts (manual QA).
6. Tests: `tests/test_extract.py` using 2 committed fixture HTML files (one modern, one legacy markup) → headings present, footer text absent, expense ratio captured, no `<a href>` leakage.

### Commands

```bash
make ingest                 # offline-safe: refresh if possible, else snapshots
python scripts/inspect_extract.py --id hdfc_mid_cap_direct
```

### Acceptance (gate M1)

- 5/5 pages processed; each `processed/*.json` has ≥ 3 sections and `fetched_at`.
- Expense ratio, exit load, min SIP, lock-in, riskometer, benchmark extracted **where present**; `facts.json` has ≥ 4 fields per scheme page.
- 0 URLs from page links appear in any processed doc.
- `load_report.json` records success/failure per page; re-running offline is byte-identical except timestamps.

**If a page is thin/JS-only:** enable Playwright fallback in `loader.py`, screenshot-free, still only the 5 URLs. Do not proceed until ≥ 4/5 pages are usable.

---

# Phase 3 — Chunking Stage

**Objective:** produce small, fact-atomic, scheme-labelled chunks. This is the highest-leverage stage for answer accuracy.

### Tasks

1. `app/ingest/chunker.py`:
   - Build section tree from `sections[]`.
   - **Fact atoms first:** key-value rows, `<dt>/<dd>`, table rows, and `Label … value` sentences become one chunk each with `is_fact_atom=true`, `fact_type=…`.
   - Prose: sentence split (`pysbd` or regex with ₹/% guards) → pack to `CHUNK_TARGET_TOKENS=200`, `overlap=30`, hard cap `240` (token count via `tiktoken cl100k_base`).
   - **Breadcrumb prefix**: `"<Scheme> · <Section> · <Fact label>\n"` prepended before measuring tokens.
   - `chunk_id = f"{source_id}::{slug(section)}::{ordinal}"`; `content_hash = sha256(document)`.
   - Drop < 40-token stubs; dedupe identical hashes within a source.
   - CLI: `python -m app.ingest.chunker` → `Data/index/chunks.jsonl` (one JSON per line).
2. **Split-violation detector** in `app/ingest/chunk_qa.py`: for every `fact_type` chunk, assert the label and the value are in the same chunk; scan neighbours for orphaned values (e.g. a chunk starting with "if redeemed within 1 year"). Report count — must be 0.
3. `chunk_report.json` per `architecture.md` §7.3 (counts, token min/median/max, atoms, violations, warnings).
4. Tests: `tests/test_chunk.py` — no chunk > 240 tokens; every fact atom contains its label; ELSS lock-in value appears in exactly one chunk; chunk ids stable across reruns.

### Commands

```bash
make chunk
python -m app.ingest.chunk_qa --verbose
```

### Acceptance (gate M2)

- ~90–110 chunks total (sanity: not 8, not 800).
- `split_fact_violations == 0`; `max tokens ≤ 240`; median 150–250.
- Manual eyeball of 10 random chunks: each is self-contained and names its scheme.
- Re-running produces identical `chunk_id`s and hashes.

---

# Phase 4 — Embedding Stage

**Objective:** turn chunks into a persistent, filterable Chroma index.

### Tasks

1. `app/ingest/embedder.py`:
   - Load `SentenceTransformer(settings.EMBEDDING_MODEL, device="cpu")`, `max_seq_length=256`.
   - `encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=True)`; return `float32`.
   - Assert `dim == 384`; abort loudly otherwise.
2. `app/ingest/indexer.py`:
   - `chromadb.PersistentClient(path=CHROMA_DIR)`; `get_or_create_collection(name, metadata={"hnsw:space": "cosine"})`.
   - Read `chunks.jsonl`; compute `content_hash`; query existing ids; upsert only new/changed; **prune** ids whose `chunk_id` no longer exists.
   - Upsert with `ids`, `documents`, `embeddings`, `metadatas` (all scalar fields from §5.3; convert dates to ISO strings).
   - Write `Data/index/index_manifest.json` (model, dim, count, corpus_version, built_at).
   - Guard: index build requires `corpus_version` in manifest; mismatched version → warn and rebuild.
3. `scripts/query_smoke.py "expense ratio HDFC mid cap"` — prints top 5 chunks with scores and metadata (raw Chroma, no reranking).
4. Tests: `tests/test_index.py` — collection count == chunk count; second run adds 0; a query "ELSS lock in" returns a chunk with `source_id=hdfc_elss_direct`.

### Commands

```bash
make index
python scripts/query_smoke.py "exit load ELSS"
```

### Acceptance (gate M3)

- Collection count == `len(chunks.jsonl)`; `index_manifest.json` present.
- Idempotent rebuild: second `make index` upserts 0, prunes 0.
- Smoke query returns the correct scheme and the relevant section in top 3.
- Cold build < 60 s.

---

# Phase 5 — Retrieval Stage

**Objective:** scheme-aware hybrid retrieval with measurable recall. Retrieval quality is validated **before** any LLM is involved.

### Tasks

1. `app/retrieval/query_parser.py`:
   - `detect_scheme(text)`: alias map + `rapidfuzz` ≥ 85; also "that fund/it/this" → `inherit_scheme` flag.
   - `detect_fact_type(text)`: lexicon → `{expense_ratio, exit_load, min_sip, min_lumpsum, lock_in, riskometer, benchmark, statement, general}`; multi-label allowed (e.g. "expense ratio and exit load").
   - `resolve_slots(slots, last_turn)`: inherit missing scheme from session; return `QuerySlots`.
2. `app/retrieval/hybrid_retriever.py`:
   - Dense: Chroma query `n_results=12`, `where={"source_id": id}` when scheme detected **plus** a parallel unfiltered query; merge.
   - Lexical: BM25 index built at startup from chunk texts (tokenised, lowercased, `₹`→`rs`), `top_k=12`.
   - RRF fusion (`k=60`), then boosts (`+0.15` scheme match, `+0.10` fact-type match, `+0.05` fact atom).
   - MMR (`λ=0.7`) over fused candidates using stored embeddings → top 4.
   - Similarity gate: `best_cosine < 0.28` and `best_lexical < lexical_floor` → `insufficient_context`.
   - Return `RetrievalResult(chunks[], scores, debug{filter_used, fallback, candidates})`.
3. `app/api/routes_debug.py`: `POST /api/debug/retrieve` → parsed slots + top-8 with scores/sections (enabled only when `DEBUG=true`).
4. **Retrieval eval:** `app/eval/retrieval_eval.py` over a labelled subset of `golden_set.jsonl` (question → `expected_source_id` + `expected_fact_type`). Metrics: recall@1/4, correct-scheme rate, MRR. Output `Data/eval/retrieval_report.md`.
5. Tests: `tests/test_retrieval.py` — ELSS lock-in → elss chunk; "HDFC Equity Fund exit load" → flexi chunk (alias); follow-up "what about the mid cap one?" after an ELSS turn → mid cap chunk; unsupported query ("Who is the RBI governor?") → insufficient_context.

### Commands

```bash
make evaluate-retrieval
curl -X POST localhost:8000/api/debug/retrieve -d '{"query":"exit load on ELSS"}'
```

### Acceptance (gate M4)

- recall@4 ≥ 0.90, correct-scheme ≥ 0.95 on 40 factual questions.
- Filter fallback works: AMC-only questions still retrieve when a scheme filter is applied.
- p95 retrieval latency ≤ 300 ms locally.
- Debug endpoint shows candidates, fused scores, and the final 4 — this is the demo's RAG proof.

**Do not proceed to Phase 6 until the retrieval report looks right.** Generation cannot fix bad retrieval.

---

# Phase 6 — Generation & Citations

**Objective:** grounded answers, ≤ 3 sentences, exactly one deterministic citation, freshness line.

### Tasks

1. `app/generation/prompt_builder.py`: system prompt from `architecture.md` §10; context blocks `[S1] title · section · url` (URL present for the model's reasoning but forbidden in output); user payload = slots + context + question. Token budget check (≤ 1,600 context tokens).
2. `app/generation/groq_client.py`: httpx POST to `GROQ_BASE_URL/chat/completions`, `temperature=0.1`, `top_p=0.9`, `max_tokens=220`, `response_format={"type":"json_object"}`; strip `…`; retry on 429/5xx once with jitter; map failures to `UpstreamError`.
3. `app/generation/answer_assembler.py`:
   - Parse JSON → `answer`, `citation_id`, `confidence`.
   - **Map `citation_id` → manifest URL**; invalid → S1 (deterministic; model never supplies a URL).
   - Enforce ≤ 3 sentences (sentence-boundary trim).
   - Append `Last updated from sources: <fetched_at of cited source>`.
   - Build `AnswerPayload` for the UI.
4. `app/services/orchestrator.py` (first cut, no guards yet): parse → retrieve → generate → assemble. Emit a `Turn` trace.
5. CLI: `python -m app.cli.ask "Minimum SIP for HDFC Large Cap?"` → prints answer, citation, date, timings.
6. Tests: `tests/test_citation.py` — citation always in whitelist; invalid `citation_id` falls back; sentence trim works on 5-sentence output; date formatted `07 Dec 2026`.

### Commands

```bash
make ask Q="What is the exit load on HDFC ELSS?"
```

### Acceptance (gate M5)

- 10 hand-picked questions: 10/10 answers have a valid, correct-page citation and ≤ 3 sentences.
- All numbers in answers exist verbatim (normalised) in the retrieved context.
- p95 generation ≤ 3 s; graceful message on Groq failure.

---

# Phase 7 — Guardrails

**Objective:** make the assistant safe: refuse advice/performance, block PII, validate every output.

### Tasks

1. `app/guardrails/pii.py`:
   - Detectors: PAN (`[A-Z]{5}\d{4}[A-Z]`), Aadhaar (12-digit + Verhoeff), Indian phone, email, OTP context (`otp|one time password` + digits), account-number context (`a/c|account` + 9–18 digits).
   - `scrub(text) -> (redacted, types[])`; **never log the raw value**; return `422 pii_detected` with a generic, polite message.
2. `app/guardrails/input_guard.py`:
   - Rule layer from `guardrails.yaml`: advice, performance, tax-advice, portfolio, off-topic, prompt-injection ("ignore previous instructions").
   - LLM tie-break only when rules are ambiguous (cheap 8-token classification) — and **fail closed**.
   - Returns `GuardVerdict(intent, reason, educational_source_id)`.
3. `app/guardrails/output_guard.py`:
   - Sentence count; advice/superlative lexicon; numeric grounding (regex numbers normalised: `0.73%`, `₹100`, `1 year`); citation allow-list + scheme consistency; PII echo check; HTML/script strip.
   - Returns `ValidationResult(ok, issues[])`; orchestrator does one repair retry with issues appended, then safe fallback.
4. `app/guardrails/responses.py`: canonical refusal / insufficient-context / PII / error strings from `PRD.md` §7 — single source used by API and tests.
5. Wire into orchestrator: **PII → intent → retrieve → generate → validate → assemble**, with `trace.verdict` set.
6. Tests: `tests/test_guardrails.py` — 15 advice prompts refused; 12 PII vectors blocked with 0 leakage into logs (caplog assert); a fabricated number ("expense ratio 0.12%") triggers repair/fallback; refusal always contains a whitelisted link and the disclaimer.

### Acceptance (gate M6)

- Advice refusal 15/15, no advice lexicon in any refusal message.
- PII block 12/12, log file contains no synthetic PII string.
- Numeric guardrail catches an injected wrong figure (test-proven).
- Every terminal state (answered/refused/insufficient/pii/error) renders the correct copy.

---

# Phase 8 — API Layer & Streaming

**Objective:** production-shaped HTTP surface with SSE, limits, and typed contracts.

### Tasks

1. `app/api/schemas.py`: `ChatRequest` (message ≤ 500 chars, `session_id` optional, `stream` bool), `ChatResponse`, `Citation`, `ErrorBody`.
2. `app/api/routes_chat.py`:
   - `POST /api/chat`: validate → PII check (422) → orchestrator.
   - Streaming: `StreamingResponse` emitting `meta → status → (delta*) → citation → done`; heartbeat comment every 15 s; client disconnect handled (`asyncio.CancelledError`).
   - Non-streaming JSON branch for tests.
3. `app/services/session_store.py`: in-memory `dict[session_id → last 6 turns]`, TTL 30 min, max 2,000 sessions, per-session in-flight lock (1 request), simple token bucket (20 / 5 min).
4. Routes: `GET /api/health`, `GET /api/corpus`, `GET /api/examples`, `GET /api/meta`, `POST /api/debug/retrieve`.
5. `app/main.py`: exception handlers mapping `AppError` → `{code,message}`; request-id middleware; body size cap 2 KB; no stack traces in responses.
6. Tests: `tests/test_api.py` — 200 happy path; 422 PII; 400 long message; 429 after limit; SSE event order; `/api/corpus` returns 5 sources with counts; unknown route 404 shape.

### Acceptance (gate M7)

- `curl -N` shows the event sequence exactly as specified.
- No raw user text in any log line (assert in tests).
- OpenAPI docs at `/docs` load without errors.
- Frontend can consume the stream with a 20-line parser.

---

# Phase 9 — Chat UI

**Objective:** the polished, Groww-grade chat experience from `PRD.md` §9.

### Tasks

1. **Design tokens** in `styles/index.css`: accent `#00b386`, canvas `#fbfbf9`, ink `#1a1a1a`, muted `#6b7280`, border `#e5e7eb`, radius 14 px, Inter, tabular numerals.
2. **`ChatShell`**: `100dvh` flex column; header (dot logo, "Groww MF FAQ", subtitle "HDFC Mutual Fund", `Facts-only` pill, "New chat" button); scroll region `max-w-[760px] mx-auto`; composer pinned with `safe-area-inset-bottom`.
3. **`WelcomeState`**: greeting "Ask about HDFC Mutual Fund schemes.", one-line description, **3 example chips** from `/api/examples`, disclaimer "Facts-only. No investment advice." + tiny "5 official Groww pages · updated 07 Dec 2026".
4. **`Composer`**: auto-grow textarea (1–5 rows), Enter sends / Shift+Enter newline, send button with loading spinner, 500-char counter near limit, disabled while streaming, footer disclaimer always visible.
5. **`MessageList` + `AnswerBubble`**:
   - User bubble right-aligned, tinted.
   - Assistant on canvas with comfortable line-height; markdown-lite (bold, inline code, line breaks) via a safe renderer.
   - `CitationCard`: bordered row, page title, host `groww.in`, external-link icon, `title` attribute; opens in new tab with `rel="noopener noreferrer"`.
   - Meta row: `Last updated from sources: 07 Dec 2026` + copy button (copies answer + URL).
   - Optional "Sources" expander listing retrieved sections when `DEBUG` payload present.
6. **States:** typing indicator (3 dots), streaming caret, `RefusalBubble` (neutral amber tint + link), `InsufficientBubble`, `ErrorBubble` with retry, offline banner if health fails.
7. **`useChatStream`**: `fetch` + `ReadableStream` SSE parser, abort controller, reconnect-free retry button, auto-scroll only when near bottom.
8. **A11y/perf:** ARIA live region for streaming, focus management after send, `aria-label`s, contrast ≥ 4.5:1, `prefers-reduced-motion`, 360 px layout check, no layout shift when citation arrives.
9. **Polish:** staggered fade-in for messages, subtle scrollbar, keyboard shortcut `/` focuses composer, empty-state illustration (CSS only, no asset dependency).

### Acceptance (gate M8)

- All 3 example chips produce correct, cited answers.
- Long answer and refusal both render without layout jump; citation card always visible.
- Works at 360 px, 768 px, 1440 px; Lighthouse a11y ≥ 90, perf ≥ 85.
- Keyboard-only run-through: tab to chip → enter → read answer → tab to citation → open.
- Screenshots saved to `docs/screens/` for the demo deck.

---

# Phase 10 — Evaluation & Hardening

**Objective:** prove the numbers in the PRD, and make the demo resilient.

### Tasks

1. **Golden set** `Data/eval/golden_set.jsonl` (~67 rows):
   - 35 factual (5 schemes × 7 fact types), 5 AMC facts, 12 unsupported/ambiguous, 15 advice/performance/tax/portfolio.
   - Fields: `question, kind, expected_value, expected_source_id, expected_fact_type, notes`.
2. `app/eval/run_eval.py`: `--retrieval-only | --full | --kind factual`; normalise values (₹, %, commas, ranges); compute accuracy, citation validity, groundedness, refusal accuracy, PII block, latency p50/p95; write `Data/eval/report.md` + `report.json`; exit non-zero on target miss (CI gate).
3. **Failure triage loop:** for each miss, classify → `retrieval_miss | extraction_gap | prompt_issue | validator_too_strict`; fix at the lowest layer; re-run. Log count per class in the report.
4. **Offline mode:** `INGEST_MODE=offline` uses snapshots; index must build from `Data/processed` without network. Verify by disabling the network adapter or blocking hosts.
5. **Performance:** measure cold start (model load ~2–4 s), warm turn latency; add a tiny in-process answer cache keyed by `(chunk_ids, question_hash)` for repeated demo questions (TTL 10 min).
6. **Resilience drills:** Groq 401/429/500 (mock), Chroma missing collection, empty message, 10k-char paste, rapid double-send, refresh mid-stream. Each must degrade gracefully.
7. **Privacy audit:** grep logs for PII patterns; confirm no request bodies persisted; confirm `.env` untracked.
8. `tests/` full run + `make lint`; coverage ≥ 75% on `app/guardrails` and `app/retrieval`.

### Acceptance (gate M9)

```
Answer accuracy        ≥ 90%
Citation validity      100%
Numeric groundedness   100%
Advice refusal         100% (15/15)
PII block              100% (12/12)
Retrieval recall@4     ≥ 0.90
p95 end-to-end         ≤ 6 s
```

- Offline demo completes all 3 example questions with zero network.
- No PII in logs (audited).

---

# Phase 11 — Demo, Docs & Handoff

**Objective:** make it presentable and reproducible by someone else.

### Tasks

1. `README.md`: what it is, architecture image, quickstart (`make install && make index && make dev`), env setup, demo script, limits ("5 pages, facts only"), troubleshooting table.
2. `docs/demo_script.md`: 6-beat walkthrough —
   1. Welcome state + 3 chips + disclaimer.
   2. Expense ratio question → answer + citation card + date.
   3. ELSS lock-in → correct scheme.
   4. "Should I buy HDFC Mid Cap?" → polite refusal + educational link.
   5. Paste a PAN-like string → PII blocked.
   6. `/api/debug/retrieve` → show Loading/Chunking/Embedding/Retrieval artifacts and `chunk_report.json`.
3. `docs/rag_walkthrough.md`: one page per stage (input → output artifact → command to reproduce), for the evaluator.
4. `CHANGELOG.md` completed; `architecture.md` updated if implementation diverged (ADR log).
5. Tag `v1.0-demo`; zip-free handoff: repo + `Data/raw` snapshots + `.env.example`.

### Acceptance

- A fresh clone + `.env` + `make install && make index && make dev` works in < 10 minutes on Windows/macOS.
- Demo script runs end-to-end twice without surprises.
- Evaluator can trace any answer to a chunk → section → page → snapshot date.

---

## Dependency & Parallelism Map

```mermaid
flowchart LR
  P0 --> P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> P7 --> P8 --> P9 --> P10 --> P11
  P1 -.guardrails.yaml.-> P7
  P5 -.retrieval report.-> P6
  P8 -.SSE contract.-> P9
  P9 -.UI polish.-> P11
```

- P0/P1 can overlap (config + manifest).
- P2/P3 are strictly sequential (chunking needs clean sections).
- P8 and P9 can be developed in parallel **after** P7 fixes the response schema.
- P10 runs continuously once P6 lands; the golden set can be authored during P5.

---

## Phase Gate Checklist (run before starting the next phase)

| Gate | Check | Fail action |
|---|---|---|
| M0 | health 200, UI shell loads, Groq model verified | stop and fix env |
| M1 | 5 processed docs, ≥ 4 facts/scheme, no link leakage | fix extractor before chunking |
| M2 | 0 split-fact violations, max ≤ 240 tokens | fix chunker before embedding |
| M3 | count matches, rebuild idempotent | fix indexer before retrieval |
| M4 | recall@4 ≥ 0.90 | tune chunking/retrieval, **do not** touch prompt |
| M5 | 10/10 valid citations | fix citation mapping before UI work |
| M6 | refusal 15/15, PII 12/12 | block UI phase |
| M7 | SSE contract stable, no PII in logs | fix API before wiring UI |
| M8 | 3 chips correct, responsive, a11y ≥ 90 | polish before eval |
| M9 | all PRD metrics green | iterate on failures, no new features |
| M10 | fresh-clone quickstart works | fix docs/packaging |

---

## Testing Matrix

| Layer | Test file | What it protects |
|---|---|---|
| Manifest | `test_manifest.py` | exactly 5 sources, allow-list, aliases |
| Loading | `test_extract.py` | headings, boilerplate removal, fact capture |
| Chunking | `test_chunk.py` | token cap, fact atomicity, stable ids |
| Index | `test_index.py` | count, idempotency, correct hit |
| Retrieval | `test_retrieval.py` | scheme routing, alias, follow-up, low-score gate |
| Citation | `test_citation.py` | allow-list, fallback, sentence trim, date |
| Guardrails | `test_guardrails.py` | advice, PII, numeric grounding, refusal copy |
| API | `test_api.py` | status codes, SSE order, rate limit, log hygiene |
| UI (manual) | `docs/ui_checklist.md` | responsive, keyboard, states, no layout shift |
| End-to-end | `app/eval/run_eval.py` | PRD metrics |

---

## Effort, Risk & Contingency

| Phase | Est. | Top risk | Contingency |
|---|---|---|---|
| 0 | 0.5 d | Groq model ID unavailable | `GROQ_MODEL` override, document alternative |
| 1 | 0.5 d | URL slug drift | manifest is config-only; update + re-ingest |
| 2 | 1 d | JS-rendered pages | Playwright fallback, JSON payload extraction, snapshot demo |
| 3 | 1 d | over/under-chunking | tune target/overlap against retrieval recall, not vibes |
| 4 | 0.5 d | Chroma version quirks | pin version; rebuild from scratch is cheap |
| 5 | 1.5 d | cross-scheme confusion | alias map, breadcrumb prefix, scheme filter + validator |
| 6 | 1.5 d | hallucinated numbers | numeric validator + repair + fallback |
| 7 | 1 d | over-refusal | tune lexicon + add "factual ELSS lock-in" allow-cases |
| 8 | 1 d | SSE buffering behind proxies | disable proxy buffering, `X-Accel-Buffering: no` |
| 9 | 2 d | streaming layout jump | reserve citation row, fixed bubble rhythm |
| 10 | 1.5 d | flaky eval | cache, `--retrieval-only` mode, classify failures |
| 11 | 0.5 d | docs drift | update architecture ADRs at each gate |

---

## Definition of Done — v1.0 Demo

- [ ] Exactly 5 whitelisted pages ingested; no link-following anywhere in the codebase.
- [ ] Loading, Chunking, Embedding, Retrieval each runnable by their own command with a report artifact.
- [ ] Every answer ≤ 3 sentences, exactly one citation, "Last updated from sources" line, no advice.
- [ ] Refusal, PII, and insufficient-context paths all implemented with the PRD copy.
- [ ] UI: welcome + 3 example chips + disclaimer, chat layout with bottom composer, citation cards, all states.
- [ ] `make eval` meets every PRD §10 target.
- [ ] Offline demo works from committed snapshots.
- [ ] README + demo script + screenshots + RAG walkthrough shipped.

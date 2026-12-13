# Architecture — Groww Mutual Fund FAQ Assistant (HDFC MF, Facts-Only)

Companion to `PRD.md` (v1.0) · Build plan in `Implementation.md`

---

## 1. Design Goals & Principles

1. **Grounding over fluency.** The model is a *writer*, not a knowledge source. It only rephrases retrieved text.
2. **Citations are data, not prose.** The URL is copied from chunk metadata; the model never emits URLs.
3. **Deterministic where it matters.** Fact extraction, citation selection, length caps, numeric checks are code. Only phrasing is generative.
4. **Every RAG stage is a named, inspectable artifact.** Loading → Chunking → Embedding → Retrieval → Generation → Guardrails, each with its own module, CLI, and output.
5. **Safe by default.** PII rejected at the edge; advice refused before retrieval; validator before render.
6. **Demo-proof.** Works offline from committed snapshots; one command to run.

---

## 2. System Context

```mermaid
flowchart LR
    U[Retail user / support agent] -->|HTTPS| FE[React SPA<br/>Vite + Tailwind]
    FE -->|JSON + SSE| API[FastAPI gateway]
    API --> ORC[Query orchestrator]
    ORC --> GR1[Input guardrails<br/>PII · intent]
    ORC --> RET[Retrieval service<br/>hybrid + MMR]
    RET --> CHR[(ChromaDB<br/>persistent)]
    ORC --> GEN[Generation service<br/>Groq qwen3.8-27b]
    GEN --> GR2[Output validator<br/>citation · numbers · advice]
    GR2 --> ORC
    ORC -->|answer + citation + date| FE

    subgraph Offline[Index build pipeline - CLI]
      L[Loading] --> C[Chunking] --> E[Embedding] --> CHR
    end

    G[(groww.in<br/>5 whitelisted pages)] -.->|fetch once| L
    S[(Data/raw snapshots<br/>committed)] -.-> L
```

**Trust boundaries**

| Boundary | Control |
|---|---|
| Browser → API | Payload size cap, PII scrub, rate limit, no raw text logging |
| API → Groq | Only retrieved context + question; no PII; no history beyond last 2 turns |
| Groq → UI | Structured output schema + validator; model output never injected as HTML |
| Fetch → corpus | URL allow-list, no redirect to non-whitelisted hosts, no link following |

---

## 3. Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | React 18 + TypeScript + Vite + Tailwind CSS | Fast dev, full control of the chat layout, no component-library bloat |
| API | FastAPI + Uvicorn + Pydantic v2 | Async, SSE streaming, typed contracts, auto OpenAPI |
| Ingestion | `httpx`, `selectolax`/`BeautifulSoup`, `trafilatura` | Fast HTML → readable text; selective selectors |
| JS-render fallback | Playwright (optional dependency) | Only if static HTML lacks content; still only the 5 URLs |
| Chunking | `tiktoken` (token counting) + custom HTML sectioner | Respect MiniLM's 256-token window |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` | Mandated; 384-d; runs on CPU |
| Vector DB | `chromadb` (PersistentClient) | Mandated; local, zero-ops |
| Lexical index | `rank_bm25` (BM25Okapi) | Hybrid recall for exact scheme names/numbers |
| LLM | Groq API — `qwen/qwen3.8-27b` (`GROQ_MODEL`) | Mandated; low latency streaming |
| Config | `pydantic-settings` + YAML source manifest | Single source of truth for corpus + limits |
| Eval | `pytest` + custom harness | Golden-set regression |
| Packaging | `uv` or `pip-tools`, `npm` | Reproducible installs |

---

## 4. Component Architecture

```mermaid
flowchart TB
  subgraph FE[Frontend · web/]
    A1[ChatShell]
    A2[WelcomeState + ExampleChips]
    A3[MessageList / AnswerBubble]
    A4[CitationCard]
    A5[Composer]
    A6[useChatStream hook]
  end

  subgraph BE[Backend · app/]
    B1[api/routes_chat.py]
    B2[api/routes_debug.py]
    B3[services/orchestrator.py]
    B4[guardrails/input_guard.py]
    B5[guardrails/output_guard.py]
    B6[retrieval/query_parser.py]
    B7[retrieval/hybrid_retriever.py]
    B8[retrieval/rerank.py]
    B9[generation/prompt_builder.py]
    B10[generation/groq_client.py]
    B11[generation/answer_assembler.py]
    B12[ingest/loader.py]
    B13[ingest/extractor.py]
    B14[ingest/chunker.py]
    B15[ingest/fact_cards.py]
    B16[ingest/embedder.py]
    B17[ingest/indexer.py]
    B18[core/config.py · logging.py · errors.py]
  end

  A6 --> B1 --> B3
  B3 --> B4 --> B6 --> B7 --> B8 --> B9 --> B10 --> B5 --> B11 --> B3
  B7 --> CH[(Chroma)]
  B12 --> B13 --> B14 --> B15 --> B16 --> B17 --> CH
```

---

## 5. Data Model

### 5.1 Source manifest — `config/sources.yaml`

```yaml
corpus_version: "2026-12-07"
amc: "HDFC Mutual Fund"
pages:
  - id: amc_hdfc
    title: "HDFC Mutual Fund — AMC Overview"
    url: https://groww.in/mutual-funds/amc/hdfc-mutual-funds
    doc_type: amc
    scheme: null
    aliases: []
  - id: hdfc_large_cap_direct
    title: "HDFC Large Cap Fund — Direct Growth"
    url: https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth
    doc_type: scheme
    scheme: "HDFC Large Cap Fund"
    category: "Large Cap"
    aliases: ["HDFC Large Cap Fund", "HDFC Large Cap"]
  - id: hdfc_flexi_cap_direct
    title: "HDFC Flexi Cap Fund — Direct Plan Growth"
    url: https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth
    doc_type: scheme
    scheme: "HDFC Flexi Cap Fund"
    category: "Flexi Cap"
    aliases: ["HDFC Flexi Cap Fund", "HDFC Equity Fund", "HDFC Flexi Cap"]
  - id: hdfc_elss_direct
    title: "HDFC ELSS Tax Saver Fund — Direct Plan Growth"
    url: https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth
    doc_type: scheme
    scheme: "HDFC ELSS Tax Saver Fund"
    category: "ELSS"
    aliases: ["HDFC ELSS", "HDFC Tax Saver", "ELSS Tax Saver"]
  - id: hdfc_mid_cap_direct
    title: "HDFC Mid Cap Fund — Direct Growth"
    url: https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth
    doc_type: scheme
    scheme: "HDFC Mid Cap Fund"
    category: "Mid Cap"
    aliases: ["HDFC Mid Cap Fund", "HDFC Midcap"]
```

**Allow-list enforcement:** `loader.assert_allowed(url)` checks scheme+host exact match against this file. Redirects are resolved and re-checked; any off-list target aborts that page.

### 5.2 Extracted document — `Data/processed/<source_id>.json`

```json
{
  "source_id": "hdfc_mid_cap_direct",
  "url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
  "title": "HDFC Mid Cap Fund — Direct Growth",
  "doc_type": "scheme",
  "scheme": "HDFC Mid Cap Fund",
  "category": "Mid Cap",
  "fetched_at": "2026-12-07T09:12:00Z",
  "content_hash": "sha256:…",
  "extractor": "trafilatura@1.8+selectors",
  "sections": [
    { "heading": "Fund details", "level": 2, "text": "…", "order": 3 },
    { "heading": "Exit load", "level": 3, "text": "Exit load of 1% if redeemed within 1 year…", "order": 7 }
  ],
  "facts": {
    "expense_ratio_direct": { "value": "0.73%", "raw": "0.73%", "section": "Fund details", "confidence": 0.95 },
    "exit_load": { "value": "1% before 1 year", "raw": "…", "section": "Exit load", "confidence": 0.9 },
    "min_sip": { "value": "₹100", "section": "Investment details", "confidence": 0.93 },
    "min_lumpsum": { "value": "₹5,000", "section": "Investment details", "confidence": 0.9 },
    "lock_in": { "value": "No lock-in", "section": "Fund details", "confidence": 0.9 },
    "riskometer": { "value": "Very High", "section": "Riskometer", "confidence": 0.97 },
    "benchmark": { "value": "NIFTY Midcap 150 TRI", "section": "Fund details", "confidence": 0.95 }
  },
  "warnings": []
}
```

### 5.3 Chunk record (index unit)

| Field | Type | Notes |
|---|---|---|
| `chunk_id` | str | `"{source_id}::{section_slug}::{ordinal}"` — stable, deterministic |
| `document` | str | Chunk text (≤ 900 chars), prefixed with a breadcrumb header: `"<Scheme> · <Section>\n"` |
| `embedding` | float[384] | MiniLM, L2-normalised |
| `source_id` | str | FK to manifest |
| `url` / `title` / `scheme` / `category` / `doc_type` | str | Citation data |
| `section` | str | Heading path |
| `fact_type` | str \| null | `expense_ratio`, `exit_load`, `min_sip`, `lock_in`, `riskometer`, `benchmark`, `statement`, `general` |
| `fetched_at` | ISO str | Freshness |
| `content_hash` | str | Dedup / skip re-embed |
| `token_count` | int | QA metric |
| `corpus_version` | str | Index versioning |
| `is_fact_atom` | bool | True for key-value/table rows |

Chroma metadata supports `where` filters on scalar fields; `document` holds the text; embeddings stored in the collection.

### 5.4 Fact cards (structured overlay)

A JSON table `Data/index/facts.json`:

```json
{
  "hdfc_mid_cap_direct": {
    "scheme": "HDFC Mid Cap Fund",
    "expense_ratio_direct": "0.73%",
    "exit_load": "1% if redeemed within 1 year",
    "min_sip": "₹100",
    "lock_in": "No lock-in",
    "riskometer": "Very High",
    "benchmark": "NIFTY Midcap 150 TRI",
    "url": "…",
    "fetched_at": "2026-12-07"
  }
}
```

**Role:** a *verification dictionary*, not a shortcut answerer. The retriever can boost fact-atomic chunks and the output validator can cross-check numbers against it. If a fact is missing, the pipeline must say so.

### 5.5 Turn record (in-memory only)

```json
{
  "session_id": "uuid",
  "turn_id": 3,
  "intent": "factual",
  "fact_type": "exit_load",
  "scheme": "HDFC ELSS Tax Saver Fund",
  "chunk_ids": ["hdfc_elss_direct::exit-load::0"],
  "citation": { "title": "…", "url": "…", "fetched_at": "2026-12-07" },
  "latency_ms": { "guard": 4, "retrieve": 180, "generate": 2100, "validate": 12 },
  "verdict": "answered | refused | insufficient_context | pii_blocked | error"
}
```

---

## 6. Stage 1 — Loading

**Goal:** turn 5 live pages into 5 clean, metadata-rich documents. No crawling.

```mermaid
sequenceDiagram
    participant CLI
    participant L as loader.py
    participant W as web (groww.in)
    participant X as extractor.py
    participant FS as Data/
    CLI->>L: python -m app.ingest.loader --refresh
    L->>L: load sources.yaml + assert allow-list
    loop each page (sequential, 1 rps)
        alt offline mode
            L->>FS: read Data/raw/<id>.html
        else refresh
            L->>W: GET url (UA, retry ×3, 20s timeout)
            W-->>L: HTML
            L->>FS: write snapshot + sha256
        end
        L->>X: extract(html)
        X->>X: strip nav/footer/ads/related-links
        X->>X: detect boilerplate & paywall stubs
        X-->>L: sections[] + title + text
        L->>FS: write processed/<id>.json
    end
    L-->>CLI: load_report.json (ok/failed, chars, sections, warnings)
```

**Extraction strategy**

1. Prefer JSON payloads embedded in the HTML (`__NEXT_DATA__`, `application/ld+json`) for heading/table fidelity.
2. Fall back to main-content extraction (`trafilatura`) constrained to the article container.
3. Normalise: collapse whitespace, remove zero-width chars, unify ₹/INR, keep `%` and numbers verbatim.
4. Drop modules: header, footer, nav, "People also viewed", app-download banners, disclaimers boilerplate, cookie text.
5. **No link harvesting.** Links inside content are stripped to anchor text; they are never queued.

**Failure handling:** per-page try/catch → `warnings[]`; a page with < 400 chars of content is flagged `thin_content` and excluded from the index (never replaced with synthetic text).

**Outputs:** `Data/raw/*.html`, `Data/processed/*.json`, `Data/index/load_report.json`.

---

## 7. Stage 2 — Chunking

**Constraint that drives everything:** `all-MiniLM-L6-v2` truncates at **256 tokens**. Chunks must fit *below* that or retrieval silently loses tail content.

### 7.1 Strategy — "structure-aware, fact-atomic, small"

```
for each document:
  build section tree from headings (H1/H2/H3)
  for each section:
    1. lift key-value pairs (label/value rows, <dt>/<dd>, table rows,
       "Expense ratio 0.73%" patterns) into atomic blocks → never split
    2. split remaining prose on sentence boundaries into ~200-token windows,
       overlap 15% (≈30 tokens), hard cap 240 tokens
    3. prepend a breadcrumb header to every chunk:
         "HDFC Mid Cap Fund · Fund details · Expense ratio"
  dedupe by content_hash; drop < 40-token stubs
```

**Why not fixed-window?** It cuts an exit-load sentence in half and destroys the label→value link, which is exactly the failure mode that produces wrong numbers.

**Why not one chunk per page?** MiniLM's 256-token window would silently drop most of the page, and citation would lose section precision.

**Why the breadcrumb prefix?** MiniLM has no scheme context from a bare sentence like "1% if redeemed within 1 year." Prefixing the scheme name makes dense vectors scheme-aware and cuts cross-scheme confusion.

### 7.2 Fact-atomic blocks

| Pattern | Example | Handling |
|---|---|---|
| Label/value row | `Expense ratio 0.73%` | One chunk, `fact_type=expense_ratio`, `is_fact_atom=true` |
| Table row | `Exit load | 1% within 1 year` | One chunk; header row prepended as context |
| Definition list | `<dt>Benchmark</dt><dd>NIFTY…</dd>` | One chunk |
| Inline sentence | "The scheme charges an expense ratio of 0.73%." | Sentence-level chunk |
| Long prose section | "About the fund…" | 200-token windows with overlap |

### 7.3 Chunk QA report — `Data/index/chunk_report.json`

```json
{
  "corpus_version": "2026-12-07",
  "total_chunks": 96,
  "per_source": { "hdfc_mid_cap_direct": 24, "amc_hdfc": 18 },
  "tokens": { "min": 22, "median": 196, "max": 238 },
  "fact_atoms": 34,
  "split_fact_violations": 0,
  "dropped_stubs": 3,
  "warnings": ["amc_hdfc: section 'Downloads' has no extractable text"]
}
```

Gate: `split_fact_violations == 0` and `max <= 256`.

---

## 8. Stage 3 — Embedding & Indexing

```mermaid
flowchart LR
  CH[chunks.jsonl] --> D{content_hash<br/>already indexed?}
  D -->|yes| SKIP[skip]
  D -->|no| B[Batched encode<br/>batch=32, normalize=True]
  B --> V[vectors.npy + manifest]
  V --> U[Chroma upsert<br/>cosine, HNSW]
  U --> IDX[(groww_hdfc_faq)]
```

- Model loaded once, CPU, `max_seq_length=256`, `normalize_embeddings=True`.
- Batch size 32; progress bar; deterministic ordering by `chunk_id`.
- Collection: `groww_hdfc_faq`, `hnsw:space=cosine`, metadata filters on `source_id`, `scheme`, `fact_type`, `doc_type`.
- **Idempotency:** `chunk_id` is the primary key; unchanged `content_hash` → skip. Changed corpus → upsert + prune stale IDs by comparing `corpus_version`.
- Index manifest `Data/index/index_manifest.json`: model name, dim, count, corpus_version, build time, git-ish build id.
- Cold build target: < 60 s on CPU for ~100 chunks.

---

## 9. Stage 4 — Retrieval

### 9.1 Query understanding (`query_parser.py`)

| Step | Method | Output |
|---|---|---|
| Normalise | lowercase, strip punctuation noise, keep ₹/% | clean text |
| Scheme detection | alias map + fuzzy match (rapidfuzz ≥ 85) | `scheme`, `source_id`, confidence |
| Fact-type detection | keyword lexicon (expense/TER → expense_ratio; exit load; SIP; lock-in; risk; benchmark; statement/capital gain/1042) | `fact_type` |
| Follow-up resolution | if no scheme and `fact_type` missing → inherit last turn's scheme; pronoun "it/that/this fund" → last scheme | resolved slots |
| Intent/guard | see §11 | `intent` |

### 9.2 Hybrid retrieval (`hybrid_retriever.py`)

```
dense  : embed(query) → Chroma.query(n_results=12, where=filter?)
lexical: BM25Okapi over chunk texts → top 12
fuse   : Reciprocal Rank Fusion, k=60
boost  : +0.15 if chunk.scheme == detected_scheme
         +0.10 if chunk.fact_type == detected_fact_type
         +0.05 if is_fact_atom
diversify: MMR (λ=0.7) → top 4
gate   : if best cosine < 0.28 AND best lexical < threshold → insufficient_context
```

**Filter policy:** if a scheme is confidently detected, filter `where={"source_id": id}` and run a parallel unfiltered query; if the filtered pool is empty, fall back to unfiltered (prevents "AMC page only has the answer" dead-ends) and flag `filter_fallback=true` for the debug panel.

### 9.3 Context assembly

- Top 4 chunks, ordered by fused score, deduped by `source_id + section`.
- Budget: ≤ 1,600 tokens of context.
- Each block labelled `[S1] <title> · <section> · <url>` so the model can reference but **not** reproduce URLs.
- Citation selection is **deterministic**: `citation_id = highest-scoring chunk's source_id` (tie-break: fact-atom > section relevance). The model only returns `citation_id ∈ {S1..S4}`; the assembler maps it to the manifest URL. Invalid ID → fallback to S1.

---

## 10. Stage 5 — Generation

**Prompt contract (system):**

```
You are a facts-only FAQ assistant for HDFC Mutual Fund schemes on Groww.
Answer ONLY from the CONTEXT blocks. Use at most 3 sentences.
Return JSON: {"answer": str, "citation_id": "S1".."S4", "confidence": 0-1,
              "refused": bool, "refusal_reason": str|null}
Rules:
- Never give advice, opinions, recommendations, or predictions.
- Never compute or compare returns.
- Never state a number that is not in CONTEXT.
- If CONTEXT is insufficient, set confidence < 0.4 and say you couldn't find it.
- Do not include URLs in "answer"; the UI adds the citation.
```

**User message:** parsed slots + context blocks + the raw question (PII-stripped).

**Controls:** `temperature=0.1`, `top_p=0.9`, `max_tokens=220`, `response_format={"type":"json_object"}`. Any `…` reasoning blocks are stripped before parsing. One repair retry with the validator's failure reasons appended; then safe fallback.

**Layers:** `prompt_builder` → `groq_client` (retry on 429/5xx with jitter, 1 retry) → `output_guard` → `answer_assembler` (sentence trim, citation card, "Last updated", disclaimer).

**Streaming:** the API streams a `status` event, then token deltas of the *answer field only* (parsed incrementally), then a final `meta` event with citation + date. If JSON streaming is unreliable, stream a "thinking" status then deliver atomically — the UI supports both (`answer_delta` optional).

---

## 11. Guardrails

```mermaid
flowchart TB
    Q[User message] --> PII{PII detector}
    PII -->|hit| R1[pii_blocked:<br/>polite notice, no storage]
    PII -->|clean| CLS{Intent classifier}
    CLS -->|advice / performance / tax / portfolio| R2[refusal + educational link]
    CLS -->|off-topic| R3[out_of_scope + AMC link]
    CLS -->|factual| RET[Retrieval]
    RET -->|low score| R4[insufficient_context]
    RET --> GEN[Generation]
    GEN --> VAL{Output validator}
    VAL -->|pass| ANS[Answer + citation]
    VAL -->|fail| REPAIR[repair retry ×1] --> VAL
    VAL -->|still fail| R5[safe fallback answer]
```

### 11.1 Input guard

| Check | Implementation |
|---|---|
| PII | Regex: PAN `[A-Z]{5}[0-9]{4}[A-Z]`, Aadhaar 12-digit + Verhoeff, phone `(\+91)?[6-9]\d{9}`, email, OTP context, account-number context. Returns `pii_types[]`, no echo of the value |
| Advice | Lexicon + patterns: should I, buy/sell/hold, good/bad fund, recommend, worth it, better than, will it rise, safe or risky, which fund for me. LLM tie-break for ambiguous cases |
| Performance | returns, CAGR, XIRR, profit, "how much will ₹10k become", past performance, compare returns |
| Tax advice | "how much tax", "save tax", "ELSS vs PPF", "tax bracket" (factual ELSS lock-in is still allowed) |
| Off-topic | no mutual-fund entities and no known fact type |
| Size | ≤ 500 chars, ≤ 2 KB body |

Ambiguity policy: **when unsure, refuse** — a wrong refusal is cheap; a wrong recommendation is not.

### 11.2 Output validator

| Rule | Failure action |
|---|---|
| Sentences ≤ 3 | trim at sentence boundary |
| No advice lexicon / imperative verbs / superlatives | repair retry → fallback |
| Citation is a whitelisted URL matching a retrieved chunk | replace with S1 |
| Every numeric token appears in context (normalised) | repair with offending numbers → fallback |
| No PII echoed | strip + block |
| Ends with "Last updated from sources: <date>" | assembler appends |
| No raw HTML / no script | sanitise markdown-lite only |

---

## 12. API Contract

### 12.1 `POST /api/chat` (SSE)

Request:
```json
{ "session_id": "uuid|null", "message": "Exit load on HDFC ELSS?", "stream": true }
```

SSE events:
```
event: meta      data: {"session_id":"…","turn_id":1}
event: status    data: {"stage":"retrieving"}
event: delta     data: {"text":"HDFC ELSS Tax Saver Fund"}
event: citation  data: {"title":"HDFC ELSS Tax Saver Fund — Direct Plan Growth","url":"https://groww.in/…","fetched_at":"2026-12-07"}
event: done      data: {"verdict":"answered","last_updated":"07 Dec 2026","latency_ms":2310}
event: error     data: {"code":"upstream_unavailable","message":"…"}
```

Non-streaming returns one JSON object with `answer`, `citation`, `last_updated`, `verdict`, `confidence`, `trace_id`.

### 12.2 Other endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | liveness + index loaded + model name |
| `GET /api/corpus` | manifest + per-source chunk counts + fetched dates (powers the "Sources" drawer) |
| `GET /api/examples` | the 3 canonical example questions (single source for UI + eval) |
| `POST /api/debug/retrieve` | returns parsed slots + top-k chunks with scores (demo/debug only, gated by `DEBUG=true`) |
| `GET /api/meta` | corpus version, embedding model, chunk count, build time |

### 12.3 Errors

`400 invalid_request` · `413 too_large` · `422 pii_detected` · `429 rate_limited` · `502 upstream_unavailable` (Groq) · `503 index_unavailable` — all with `{code, message, retry_after?}` and no stack traces.

---

## 13. Frontend Architecture

```
web/src/
  App.tsx
  components/ChatShell.tsx        // header, scroll container, composer
  components/WelcomeState.tsx     // greeting + 3 chips + disclaimer
  components/MessageList.tsx
  components/AnswerBubble.tsx     // markdown-lite + citation card + meta row
  components/CitationCard.tsx
  components/Composer.tsx
  components/TrustBanner.tsx      // "Facts-only. No investment advice."
  components/StatusPill.tsx       // streaming / refused / error
  hooks/useChatStream.ts          // fetch + ReadableStream SSE parser
  lib/api.ts · lib/markdown.ts · lib/format.ts
  styles/index.css                // Tailwind + design tokens
```

**State:** `messages[]`, `isStreaming`, `sessionId`, `error`. No Redux; `useReducer` is enough.

**Layout:** `100dvh` flex column; `main` scrolls, composer sticky; `max-w-[760px]` centred; safe-area padding for mobile; auto-scroll only when the user is near the bottom.

**Rendering safety:** answers are rendered as text with a tiny allow-list (bold, inline code, line breaks) — never `dangerouslySetInnerHTML`.

**Design tokens:** `--accent: #00b386` (Groww-ish green, not exact brand copy), `--canvas: #fbfbf9`, `--ink: #1a1a1a`, `--muted: #6b7280`, `--border: #e5e7eb`, radius 14 px, font Inter.

---

## 14. Configuration

`.env.example`

```ini
GROQ_API_KEY=
GROQ_MODEL=qwen/qwen3.8-27b
GROQ_BASE_URL=https://api.groq.com/openai/v1
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
CHROMA_DIR=Data/chroma
COLLECTION_NAME=groww_hdfc_faq
CORPUS_DIR=Data
CHUNK_TARGET_TOKENS=200
CHUNK_MAX_TOKENS=240
CHUNK_OVERLAP_TOKENS=30
TOP_K_DENSE=12
TOP_K_LEXICAL=12
TOP_K_FINAL=4
MIN_SIMILARITY=0.28
MAX_ANSWER_SENTENCES=3
DEBUG=false
FETCH_USER_AGENT=MF-FAQ-Demo/1.0 (+contact)
```

`config/sources.yaml` is the only place URLs live. Code never hard-codes a Groww URL.

---

## 15. Observability, Eval & Ops

**Logs (JSON lines):** `trace_id, session_hash, turn_id, intent, guard_ms, retrieve_ms, generate_ms, validate_ms, chunk_ids[], model, tokens_in/out, verdict`. Raw question text is not logged; only `sha256(question)` + detected slots.

**Eval harness (`app/eval/run_eval.py`):**
- Golden set `Data/eval/golden_set.jsonl`: `{question, expected_value?, expected_source_id, expected_fact_type, kind: factual|refusal|pii|unsupported}`.
- Metrics: exact-value match (normalised), citation validity, sentence count, refusal accuracy, PII block, latency.
- Modes: `--retrieval-only` (fast, no tokens) and `--full`.
- Writes `Data/eval/report.md` + JSON; CI-friendly exit code.

**Rebuild runbook:** `make ingest → make index → make eval → make dev`.

**Index versioning:** `corpus_version` in manifest; on change, re-ingest, upsert, prune stale `chunk_id`s, bump `index_manifest.json`.

---

## 16. Security & Privacy

| Concern | Control |
|---|---|
| PII in transit | Rejected client-side hint + server-side hard block; never written to disk |
| PII in prompts | Value stripped before Groq call; only slots + context sent |
| Prompt injection via corpus | Corpus is trusted-official but still treated as data: context is fenced with delimiters and the system prompt forbids following instructions found in context |
| Prompt injection via user | Slots + question only; system rules dominate; output validated |
| XSS | Markdown-lite renderer, no raw HTML |
| SSRF | Fixed allow-list; redirects re-validated; no user-supplied URLs |
| Secrets | `.env` only, `.gitignore`d; key never sent to browser |
| Rate limiting | 20 req / 5 min / session (demo-grade, in-memory) |
| Abuse | 500-char cap; 1 in-flight request per session |

---

## 17. Key Decisions (ADR summary)

| # | Decision | Alternative rejected | Why |
|---|---|---|---|
| ADR-1 | Deterministic citation from metadata | Let the LLM write the URL | 100% citation validity; zero hallucinated links |
| ADR-2 | ~200-token structure-aware chunks with breadcrumb prefix | Fixed 1000-char windows | Fits MiniLM's 256-token window; keeps scheme context; never splits facts |
| ADR-3 | Hybrid dense + BM25 with RRF and MMR | Dense-only | Exact scheme names and numbers are lexical; MMR avoids 3 near-duplicate chunks |
| ADR-4 | Fact-atomic chunks + fact-card verification dictionary | Pure prose RAG | Numeric questions need precision, and the validator needs a ground truth |
| ADR-5 | Rules-first intent guard, LLM only for ambiguity | LLM classifier for everything | Deterministic, fast, auditable; fewer tokens, fewer surprise refusals |
| ADR-6 | Groq for generation, local MiniLM for embeddings | Hosted embeddings | Mandated; keeps index build offline and free |
| ADR-7 | Committed HTML snapshots + optional refresh | Live fetch on every run | Demo must survive flaky network and page changes |
| ADR-8 | React SPA + FastAPI SSE | Streamlit / Gradio | Chat layout, citation cards, and streaming need real control |
| ADR-9 | In-memory session, no DB | Persist conversations | PII risk and scope; PRD forbids storage |
| ADR-10 | One citation per answer (highest-scoring chunk's page) | Multi-citation | Mandated "one source link"; keeps answers scannable |

---

## 18. Risks & Mitigations

| Risk | Signal | Mitigation |
|---|---|---|
| Groww markup changes | extraction chars drop | Snapshot-based demo, `load_report` warnings, selector tests |
| JS-only content | thin HTML (`<400` chars) | Playwright fallback, JSON payload extraction |
| MiniLM truncation | long chunks lose tail facts | Hard 240-token cap + QA report gate |
| Wrong scheme | answer cites a different scheme | Metadata filter + scheme-consistency validator |
| LLM emits advice | lexicon hit | Output validator + repair + fallback |
| Groq rate limits / model ID | 429/404 | Retry with jitter, `GROQ_MODEL` override, graceful error UI |
| Stale values | old `fetched_at` | Surface date; refresh command; "as per source" phrasing |
| Cost creep | tokens/turn | Top-4 chunks, 1,600-token context cap, 220 output tokens |

---

## 19. Directory Layout

```
grow-chatbot/
  PRD.md
  architecture.md
  Implementation.md
  README.md
  Makefile
  .env.example
  config/
    sources.yaml
    guardrails.yaml          # advice/performance lexicons
  Data/
    raw/                     # committed HTML snapshots
    processed/               # extracted docs
    index/                   # chunk_report, facts.json, manifests
    eval/                    # golden_set.jsonl, report.md
    chroma/                  # persistent vector store (gitignored)
  app/
    main.py                  # FastAPI app factory
    api/                     # routes_chat.py, routes_debug.py, schemas.py
    core/                    # config.py, logging.py, errors.py
    ingest/                  # loader.py, extractor.py, chunker.py, fact_cards.py,
                             # embedder.py, indexer.py, cli.py
    retrieval/               # query_parser.py, hybrid_retriever.py, rerank.py
    generation/              # prompt_builder.py, groq_client.py, answer_assembler.py
    guardrails/              # input_guard.py, pii.py, output_guard.py
    services/                # orchestrator.py, session_store.py
    eval/                    # run_eval.py, metrics.py
  tests/
    test_extract.py test_chunk.py test_retrieval.py
    test_guardrails.py test_api.py test_citation.py
  web/
    index.html vite.config.ts tailwind.config.js
    src/…
```

---

## 20. What "Done" Looks Like

1. `make ingest && make index` builds a corpus of ~90–110 chunks from exactly 5 pages.
2. `make dev` opens a chat UI that greets, offers 3 examples, and answers with one citation + date.
3. Advice, performance, and PII prompts are refused cleanly, with a corpus link.
4. `make eval` prints: accuracy ≥ 90%, citation validity 100%, refusal 100%, PII block 100%.
5. `/api/debug/retrieve` visibly shows Loading → Chunking → Embedding → Retrieval for any question — the demo's proof that RAG is real.

# How the RAG pipeline works

This document walks through the assistant stage by stage, in the order the code runs.
Each stage is a separate, individually runnable phase so you can inspect its output
before moving on — the same decomposition used in `Implementation.md`.

```
        ┌──────────────┐
        │  5 HTML pages│   Data/raw/*.html
        └──────┬───────┘
               │ 1. load + extract        app.ingest.loader / extractor
               ▼
        ┌──────────────┐
        │   sections   │   Data/processed/{id}.json   (text + facts)
        └──────┬───────┘
               │ 2. chunk                 app.ingest.chunker / chunk_qa
               ▼
        ┌──────────────┐
        │    chunks    │   Data/index/chunks.jsonl   (62 chunks, 60 fact atoms)
        └──────┬───────┘
               │ 3. embed                 app.ingest.indexer
               ▼
        ┌──────────────┐
        │    Chroma    │   Data/chroma  (all-MiniLM-L6-v2, 384-d, cosine)
        └──────┬───────┘
               │
   user ──► 4. guard ──► 5. parse ──► 6. retrieve ──► 7. generate ──► 8. validate
               │                                                        │
               └──────────────► 9. assemble (citation, date, disclaimer) ◄┘
                                          │
                                    10. API / UI
```

---

## 0. Corpus: exactly five pages

`config/sources.yaml` is the **single allow-list**. Every page carries an `id`, title,
URL, document type, scheme/category labels and aliases.

| ID | Page | Why |
|---|---|---|
| `amc_hdfc` | HDFC Mutual Fund AMC overview | AUM, number of schemes, AMC age |
| `hdfc_large_cap_direct` | HDFC Large Cap Fund — Direct Growth | scheme facts |
| `hdfc_flexi_cap_direct` | HDFC Flexi Cap — Direct Plan Growth | scheme facts; Groww still serves it at the legacy slug `hdfc-equity-fund-direct-growth` |
| `hdfc_elss_direct` | HDFC ELSS Tax Saver — Direct Plan Growth | scheme facts + 3-year lock-in |
| `hdfc_mid_cap_direct` | HDFC Mid Cap — Direct Growth | scheme facts |

Two rules are enforced in code, not by convention:

1. **No crawling.** Links inside a page are never followed; only URLs already in the
   manifest are fetched.
2. **No out-of-corpus scheme.** If a question names an HDFC scheme that is not one of
   the four, the app returns `out_of_scope` with the AMC link instead of reaching for
   another page.

---

## 1. Loading and extraction

```powershell
python -m app.ingest.loader --offline   # use Data/raw
python -m app.ingest.loader --refresh   # re-download the five pages
python -m app.ingest.loader --only hdfc_elss_direct
```

`manifest.py` normalises URLs (trailing slash, tracking params) and validates every
source against the allow-list. `loader.py` writes both the raw HTML and a processed
artifact per page:

```json
{
  "source_id": "hdfc_elss_direct",
  "url": "https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth",
  "fetched_at": "2026-12-07T12:19:02Z",
  "sections": [{"heading": "Exit load", "text": "...", "order": 3}],
  "facts": {"expense_ratio_direct": {"value": "1.18%", "section": "Scheme snapshot"}}
}
```

Extraction is Groww-specific and intentionally conservative:

* the page's `.layout-main` root is used; scripts, nav, footers, CTAs and checkboxes
  are dropped;
* performance, holdings and portfolio sections are dropped entirely — the product is
  facts-only;
* the exit-load **history table** is trimmed to the current sentence, so a 2015 row
  cannot leak old values (`"1% if redeemed within 1 year"`, not `"... 16 Feb 2015"`);
* the AMC-level AUM paragraph embedded in each scheme page is removed so it cannot
  contradict the scheme's own AUM;
* the "scheme launched by HDFC Mutual Fund … made available on 10 Dec 1999" sentence
  is the **AMC incorporation date repeated on every page**, so scheme launch dates are
  deliberately not published;
* facts are regex-extracted into a dictionary and tagged with their source section.

Output is deterministic: the same HTML produces byte-identical sections and facts.

---

## 2. Chunking

```powershell
python -m app.ingest.chunker
python -m app.ingest.chunk_qa
```

Two chunk shapes are produced:

* **fact atoms** — one labelled fact per chunk (`"Exit load of 1% if redeemed within
  1 year."`). These are what a factual question should retrieve.
* **prose chunks** — objective/benchmark/AMC paragraphs packed to ~200 tokens with
  30-token overlap.

Chunk IDs are stable and human-readable:

```
hdfc_elss_direct::exit-load::002
└─ source ────────┘  └ section ┘ └ index
```

`chunk_qa.py` enforces the invariants that matter for retrieval:

| Gate | Meaning |
|---|---|
| `split_fact_violations == 0` | a sentence containing a fact label is never split across chunks |
| `orphan_value_chunks == 0` | no chunk starts with a bare value (`"0.73%."`) |
| `max_tokens <= 240` | embedding window respected |
| every fact atom has a label | `infer_fact_type()` finds a known label |

The report is written to `Data/index/chunk_qa_report.json`; a violation exits non-zero
so it can gate a rebuild.

---

## 3. Embedding and the vector index

```powershell
python -m app.ingest.indexer           # upsert changed chunks
python -m app.ingest.indexer --force   # rebuild all
```

* Model: **all-MiniLM-L6-v2**, 384 dimensions. It is served by Chroma's bundled ONNX
  runtime (`ONNXMiniLM_L6_V2`) — same weights and output dimensionality as
  `sentence-transformers`, without a PyTorch install.
* Distance: cosine. Chunks store metadata (`source_id`, `url`, `section`, `fact_type`,
  `fetched_at`, `is_fact_atom`) so retrieval can filter and cite without a second lookup.
* The build is **idempotent**: chunk IDs are content-derived, unchanged chunks are
  skipped, removed chunks are pruned. `Data/index/index_manifest.json` records model,
  dimension, counts and build time.

> Windows note: some application-control policies block `cygrpc`. `app/core/chroma_compat.py`
> installs an inert stub for the unused OTLP telemetry exporter and is imported before
> `chromadb`; telemetry remains disabled.

---

## 4. Query parsing

`app/retrieval/query_parser.py` turns text into slots before any search happens:

```python
QuerySlots(
    query="what about the minimum sip?",
    schemes=["hdfc_elss_direct"],       # inherited from the previous turn
    inherited_scheme="hdfc_elss_direct",
    fact_types=["min_sip"],
)
```

* **Scheme aliases** — official names, short names ("mid cap"), the legacy
  "HDFC Equity Fund", and category words. Longest alias wins, so "HDFC ELSS Tax Saver"
  cannot be shadowed by a shorter match.
* **Fact lexicon** — expense ratio, exit load, stamp duty, minimum SIP/lumpsum,
  lock-in, riskometer, benchmark, AUM, NAV, rating, fund manager, statement.
* **Follow-ups** — a scheme is inherited **only** when the message contains an explicit
  marker (`it`, `that`, `its`, `what about`, `and for`, `how about`, or no scheme plus a
  short elliptical question). A new question such as "Who is the RBI governor?" starts
  clean and is refused.

---

## 5. Hybrid retrieval

`app/retrieval/hybrid_retriever.py`, in order:

1. **Dense search** — Chroma top-12 over the whole corpus, plus top-12 inside the
   scheme filter when a scheme is known.
2. **Lexical search** — BM25 top-12 over the same chunks. This catches exact tokens the
   embedding blurs: `0.73`, `ELSS`, `NIFTY 500`, `₹500`.
3. **Reciprocal Rank Fusion** — `1 / (60 + rank)` summed over both rankings, so a chunk
   that both methods like outranks one that only one method likes.
4. **Boosts** — `×1.25` for the in-scope scheme, `×1.20` for a requested fact type,
   `×1.05` for fact atoms.
5. **Hard scheme scope** — if a scheme is named, candidates from other schemes are
   removed after fusion. A question about Mid Cap can never be answered from the ELSS page.
6. **MMR** — `λ = 0.7`, picking 4 chunks that are relevant but not near-duplicates.
7. **Sufficiency gates**:
   * dense similarity ≥ `MIN_SIMILARITY` (0.42) **or** a positive BM25 hit;
   * the requested fact type must be present in the top candidates (otherwise
     `insufficient_context` instead of quoting an unrelated sentence);
   * a named scheme must exist in the corpus (otherwise `out_of_scope`).

Every stage records its candidates and scores in `RetrievalResult.debug`, exposed by
`POST /api/debug/retrieve` when `DEBUG=true`.

### Worked example

> "What is the minimum SIP for HDFC ELSS Tax Saver Fund?"

| Step | Result |
|---|---|
| parse | scheme `hdfc_elss_direct`, fact `min_sip` |
| dense | `hdfc_elss_direct::scheme-snapshot::001` ("Minimum SIP: ₹500") |
| BM25 | same chunk, high score on `minimum sip` |
| filter | all other schemes dropped |
| MMR | keeps the SIP atom plus snapshot context |
| gate | similarity 0.61 ≥ 0.42, `min_sip` covered → sufficient |

---

## 6. Guardrails

Guardrails run **before** retrieval, so a blocked message never touches the index and
is never written to a log or session.

`app/guardrails/input_guard.py` classifies the message:

| Intent | Example | Result |
|---|---|---|
| `pii` | PAN, Aadhaar, phone, email, OTP, account number | `pii_blocked`, no citation, values never echoed |
| `advice` | "should I buy…", "is it good", "better than", "recommend" | `refused` + AMC link |
| `performance` | returns, CAGR, "how much would 10k have grown" | `refused` |
| `tax_advice` | "how much tax will I save", "ELSS or PPF" | `refused` |
| `portfolio` | "my portfolio", "allocate", "5 lakh to invest" | `refused` |
| `off_topic` | RBI, weather, crypto, elections | `refused` |
| `prompt_injection` | "ignore previous instructions" | `refused` |

PII detection is deliberately redundant:

* regexes are **case-insensitive** (a lowercase `pan` or `otp` must match);
* Aadhaar uses the **Verhoeff checksum**, not just 12 digits;
* `scrub()` can redact values for logging; production paths simply never log the text.

`output_guard.py` validates the generated answer against the retrieved context:

* ≤ 3 sentences (trims, then flags);
* exactly one citation, and its URL must be in the manifest allow-list;
* no advice verbs;
* every number in the answer must appear in the context;
* no PII fragments.

A failed validation triggers one repair attempt, then the deterministic extractive
answer.

---

## 7. Generation

`app/generation/prompt_builder.py` builds a strict prompt from the retrieved chunks and
the parsed slots: answer in ≤ 3 sentences, use only the supplied context, one citation
key (`S1`…), JSON output `{answer, citation_id, confidence, refused}`.

`groq_client.py` calls Groq (`qwen/qwen3.8-27b`) in JSON mode with a timeout and one
retry, strips ` thinking` blocks some models emit, and parses defensively.

If `GROQ_API_KEY` is absent — or the call fails after retries — `answer_assembler.py`
answers from `Data/index/facts.json` using per-fact templates:

```
The expense ratio of HDFC Mid Cap Fund is 0.73%.
```

This is why the demo is fully functional offline and why the response carries
`mode: "extractive"` instead of `"llm"`. The LLM never gets to invent a number: the
validator would reject it.

---

## 8. Assembly: the answer contract

Every response, including refusals, is assembled in one place
(`answer_assembler.assemble`):

* `answer` — ≤ 3 sentences, no URL text inside it;
* `citation` — exactly one `{title, url, section, fetched_at, source_id}`;
* `last_updated` — human date from `fetched_at` (`07 Dec 2026`);
* `disclaimer` — `"Facts-only. No investment advice."`
* `verdict` — `answered`, `refused`, `pii_blocked`, `insufficient_context`,
  `out_of_scope`, `needs_scheme`.

Refusal and insufficiency copy never embeds a link; the citation card is the only link,
so there is never a second, unchecked URL on screen.

---

## 9. API

`app/api/routes.py` (FastAPI):

| Route | Notes |
|---|---|
| `POST /api/chat` | JSON, or SSE when `stream=true` |
| `GET /api/health` | index + model status |
| `GET /api/corpus` | five pages with chunk counts and fetch dates |
| `GET /api/examples` | three starter questions |
| `GET /api/meta` | index manifest |
| `POST /api/debug/retrieve` | retrieval trace, `DEBUG=true` only |

SSE order is fixed: `status(checking)` → `status(answering)` → `delta…` → `citation`
→ `done`. The UI relies on the final two events to attach the card and re-enable input.

Sessions are in-memory (30 min TTL) and scoped by opaque UUID for follow-ups; rate limit
is 20 requests / 5 minutes per session. Message length is capped at 500 characters by
Pydantic (422 beyond that).

---

## 10. UI

`web/src` is React + Vite with hand-authored CSS (no UI framework):

* welcome state with three example chips wired to `/api/examples`;
* bottom-fixed composer that grows to a max height, `Enter` to send, `Shift+Enter` for a
  newline, stop button while streaming;
* answer bubbles, a citation card, a "Last updated from sources" line, a collapsible
  retrieved-sources list, and the persistent disclaimer;
* knowledge-base panel listing exactly the five indexed pages;
* responsive down to 360 px with no horizontal overflow.

`npm run build` emits `web/dist`, which FastAPI mounts at `/` (alongside `/api`).

---

## 11. Evaluation and tests

```powershell
python scripts/build_golden_set.py    # expectations generated from facts.json
python -m app.eval.run_eval           # 85 cases -> Data/eval/report.md
python -m pytest -q                   # 49 tests
```

The golden set is generated, not hand-typed: each factual row's `expect_value` comes
from the extracted fact dictionary, so it cannot drift from the corpus silently.
Guardrail rows are hand-written and reviewed.

Scored metrics: factual accuracy (value present *and* correct source page), refusal
accuracy, PII block rate (verdict **and** no echoed fragment), citation validity,
answer contract (≤ 3 sentences, one allow-listed URL, last-updated present), groundedness,
and p50/p95 latency. `run_eval` exits non-zero when a PRD target is missed, so it works
as a CI gate.

---

## 12. Debugging and tuning

| Symptom | First place to look | Fix |
|---|---|---|
| "I couldn't find that" for an in-corpus fact | `POST /api/debug/retrieve` | check parse slots; add an alias or lexicon phrase |
| Wrong scheme cited | debug `candidates` | alias collision or missing scheme scope in `query_parser` |
| Answer quotes an unrelated sentence | `fact_type` on the chunk | add the fact to `FACT_PATTERNS` / `query_parser` |
| Advice question answered | `config/guardrails.yaml` → `advice_patterns` | add the pattern, add a test vector |
| PII slips through | `app/guardrails/pii.py` | add regex; keep it case-insensitive |
| `mode: extractive` unexpectedly | `.env` | set `GROQ_API_KEY` and restart uvicorn |
| Chroma import fails | `app/core/chroma_compat.py` | confirm it is imported before `chromadb` |
| UI shows old bundle | `web/dist` | `npm run build`, hard-refresh |

Tunables live in `.env` (see `.env.example`): `MIN_SIMILARITY`, `TOP_K_*`,
`RRF_K`, `MMR_LAMBDA`, `CONTEXT_TOKEN_BUDGET`, rate-limit values.

---

## 13. Adding a page (deliberately not a one-liner)

The corpus is a product decision, not a config detail. Adding a sixth page requires:

1. a new entry in `config/sources.yaml` (id, URL, scheme, category, aliases);
2. `python -m app.ingest.loader --refresh` to fetch and extract it;
3. a check that the extractor picks up its facts (scheme layout can differ);
4. `python -m app.ingest.chunker && python -m app.ingest.chunk_qa`;
5. `python -m app.ingest.indexer`;
6. `python scripts/build_golden_set.py && python -m app.eval.run_eval`;
7. updating the "five official pages" copy in the UI and README.

Until all of that passes, the assistant continues to say it covers five pages — which is
the honest answer.

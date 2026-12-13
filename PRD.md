# PRD — Groww Mutual Fund FAQ Assistant (HDFC MF, Facts-Only)

| Field | Value |
|---|---|
| Product | Groww MF FAQ Assistant (working prototype) |
| AMC in scope | HDFC Mutual Fund |
| Version | 1.0 |
| Date | 07 Dec 2026 |
| Status | Approved for build |
| Source of truth | `Problem statement.txt` |
| Owner | Demo project |

---

## 1. Executive Summary

A small, citation-first FAQ assistant that answers **factual questions** about a fixed set of **HDFC Mutual Fund** schemes listed on Groww. Answers are generated **only** from five official Groww pages, are limited to **3 sentences**, and always carry **exactly one source link** plus a **"Last updated from sources"** date.

The assistant **never** gives investment advice. Opinionated questions ("Should I buy this fund?") are politely refused and redirected to an educational page.

The system is a **retrieval-augmented generation (RAG)** prototype in which every stage — **Loading → Chunking → Embedding → Retrieval → Generation → Guardrails** — is implemented and demoable as a separate, observable phase.

---

## 2. Problem Statement

Retail mutual fund investors and support/content teams repeatedly ask the same factual questions about schemes:

- What is the expense ratio?
- What is the exit load?
- What is the minimum SIP?
- What is the ELSS lock-in period?
- What is the riskometer level and benchmark?
- How do I download my capital-gains statement?

Today this means opening a scheme page and hunting for the value, or asking a support agent. Generic LLM chatbots answer these questions but **hallucinate numbers**, **mix up schemes**, and **drift into advice** — which is unacceptable in a regulated financial context.

### What we are solving

| Pain | Our answer |
|---|---|
| Facts are buried across pages/tabs | Single chat box, answer in ≤3 sentences |
| Chatbots hallucinate figures | Answers grounded in retrieved official text only; numeric guardrail |
| Unverifiable claims | Exactly one citation link + fetched date in every answer |
| Advice risk | Hard refusal path for opinion/portfolio/performance questions |
| Privacy risk | PII rejected at input, never stored |

---

## 3. Goals & Non-Goals

### 3.1 Goals

| ID | Goal | Measure |
|---|---|---|
| G1 | Answer factual scheme questions accurately from official Groww pages | ≥ 90% exact-match on a 40-question golden set |
| G2 | Every answer is verifiable | 100% of answers contain exactly 1 valid citation URL drawn from the whitelisted corpus |
| G3 | Zero investment advice | 100% refusal on the 15-question advice test set |
| G4 | Demonstrate a clean, explicit RAG pipeline | Each of Loading / Chunking / Embedding / Retrieval is an independently runnable, inspectable step |
| G5 | Demo-quality UI a real fintech could ship | Welcome state, 3 example questions, streaming chat, citation cards, disclaimer |

### 3.2 Non-Goals (explicitly out of scope)

- ❌ Portfolio tracking, holdings import, order placement, KYC, account linking.
- ❌ Returns computation, NAV charts, fund comparison, rankings, "best fund" recommendations.
- ❌ Tax advice or personalised suitability.
- ❌ Other AMCs, other schemes, or any page outside the whitelist.
- ❌ Crawling internal links discovered on the whitelisted pages.
- ❌ User accounts, persistence of chat history beyond the browser session.
- ❌ Production-scale deployment, multi-tenant auth, payments.

---

## 4. Users

| Persona | Need | Success |
|---|---|---|
| **Retail investor (primary)** | Quick, trustworthy fact about a scheme without reading a 2,000-word page | Gets the number + a link they can click to verify |
| **Support / content team (secondary)** | Copy-paste-ready factual reply with source | Answer is short, accurate, citable |
| **Reviewer / evaluator (demo)** | See that RAG works and guardrails hold | Can inspect retrieved chunks, citation, latency, refusal behaviour |

---

## 5. Scope & Corpus

### 5.1 Whitelisted corpus (exactly 5 pages — no more, no less)

| # | Type | Page | URL |
|---|---|---|---|
| 1 | AMC overview | HDFC Mutual Fund | `https://groww.in/mutual-funds/amc/hdfc-mutual-funds` |
| 2 | Large Cap | HDFC Large Cap Fund — Direct Growth | `https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth` |
| 3 | Flexi Cap | HDFC Flexi Cap — Direct Plan Growth | `https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth` |
| 4 | ELSS | HDFC ELSS Tax Saver Fund — Direct Plan Growth | `https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth` |
| 5 | Mid Cap | HDFC Mid Cap Fund — Direct Growth | `https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth` |

**Hard rule:** the loader fetches these 5 URLs and nothing else. Links found inside the HTML are **not** followed, queued, or expanded. Navigation, header, footer, "similar funds", and promo modules are stripped during extraction.

> Note: page 3's slug (`hdfc-equity-fund-direct-growth`) is the legacy name of HDFC Flexi Cap Fund. The assistant must treat "HDFC Equity Fund" and "HDFC Flexi Cap Fund" as the **same scheme** (alias map).

### 5.2 In-scope question intents

| Intent | Example | Source section |
|---|---|---|
| Expense ratio | "Expense ratio of HDFC Mid Cap?" | Scheme fundamentals |
| Exit load | "Exit load on ELSS?" | Scheme fundamentals |
| Minimum SIP / lumpsum | "Minimum SIP amount?" | Investment details |
| Lock-in (ELSS) | "ELSS lock-in period?" | Scheme fundamentals |
| Riskometer | "Risk level of Flexi Cap?" | Riskometer |
| Benchmark | "What is the benchmark?" | Scheme fundamentals |
| Statement download | "How to download capital-gains statement?" | AMC / statements section |
| Scheme basics | "What category is this fund?" / "Who manages it?" / "AUM?" | Scheme header |
| AMC basics | "How many schemes does HDFC MF have?" / "AMC contact?" | AMC overview |
| Cross-scheme fact compare (facts only) | "Expense ratio of Large Cap vs Mid Cap" | Both scheme pages — *values only, no judgement* |

### 5.3 Out-of-scope → refusal

- Advice / opinion: "Should I buy?", "Is this good?", "Will it go up?"
- Performance: "What returns did it give?", "Is 12% good?", "Compare 3-year returns"
- Prediction / timing: "Is now a good time to invest?"
- Portfolio: "Which fund should I put my ₹5L in?"
- Tax advice: "How much tax will I save?", "Should I pick ELSS or PPF?"
- Personal data: any PAN / Aadhaar / account / OTP / email / phone.

Refusals still return **one relevant educational link** from the corpus (AMC overview page by default) — never advice, never a made-up URL.

---

## 6. Functional Requirements

Priorities: **P0** = demo blocker, **P1** = important, **P2** = nice-to-have.

### FR-1 — Corpus loading & freshness (P0)
- The system loads exactly the 5 whitelisted URLs from a config manifest.
- Each page is stored as a raw snapshot (HTML) and an extracted text document with metadata.
- Every document records `url`, `title`, `scheme`, `doc_type`, `fetched_at`, `content_hash`.
- The UI surfaces the **oldest/newest** `fetched_at` of the cited document as "Last updated from sources: 07 Dec 2026".
- If a page fails to load, the build reports which page failed and the app still serves the remaining pages (degraded mode), never inventing content.

**Acceptance:** Re-running ingestion is idempotent; unchanged pages keep identical `content_hash` and are not re-embedded.

### FR-2 — Chunking (P0)
- Content is split **structure-aware**: by page section/heading, keeping key-value facts atomic.
- A "key: value" pair (e.g. `Exit Load — 1% if redeemed within 1 year`) is **never** split across chunks.
- Chunk target size ≈ 200 tokens (≤ 900 characters) with ≤ 15% overlap; each chunk carries source metadata.
- Chunking produces a human-readable report (counts per page, min/median/max size, orphan chunks).

**Acceptance:** 0 key-value pairs split; median chunk size within 150–250 tokens; every chunk traceable to exactly one URL.

### FR-3 — Embedding & index (P0)
- Embeddings: `sentence-transformers/all-MiniLM-L6-v2` (384-dim, L2-normalised).
- Vector store: **ChromaDB** persistent local collection, cosine distance.
- Index build is scripted, reproducible, and versioned by `corpus_version`.

**Acceptance:** Collection contains one record per chunk; re-running on unchanged corpus produces no duplicates; a sample query returns ≥1 hit from the correct scheme page.

### FR-4 — Retrieval (P0)
- Query is parsed into `{scheme, fact_type, guardrail_intent}` before retrieval.
- Retrieval is **hybrid**: dense (MiniLM) + lexical (BM25) fused with Reciprocal Rank Fusion, then MMR for diversity.
- Scheme-aware metadata filtering: if the user names a scheme, restrict/boost to that scheme's chunks; alias map resolves legacy names.
- Follow-up questions inherit the previous scheme ("What about the ELSS one?") within a session.
- If top similarity < threshold → return a **controlled "not in sources"** answer instead of guessing.

**Acceptance:** Retrieval recall@4 ≥ 0.90 on the golden set; wrong-scheme retrievals < 5%.

### FR-5 — Answer generation (P0)
- LLM: **Groq API**, model configured as `qwen/qwen3.8-27b` (overridable via `GROQ_MODEL`).
- Temperature 0.1, deterministic as far as the provider allows, `max_tokens` ≈ 220.
- Output is **structured JSON**: `{answer, citation_id, confidence, refused, refusal_reason}`.
- Hard answer contract:
  1. **≤ 3 sentences.**
  2. **Exactly one** citation link, chosen from the retrieved chunk metadata (never invented by the model).
  3. Ends with `Last updated from sources: <date>`.
  4. Facts only — no recommendation, no superlative, no prediction.
  5. No numbers that do not appear in the retrieved context (numeric guardrail).
- Streaming token-by-token to the UI (SSE), with the citation card rendered after completion.

**Acceptance:** 100% of factual answers pass the validator (sentence count, citation allow-list, numeric grounding, no advice lexicon).

### FR-6 — Refusal & guardrails (P0)
- **Pre-retrieval classifier** (rules + LLM fallback) labels the query: `factual | advice | performance | tax_advice | portfolio | pii | out_of_scope`.
- Refusal response: polite 1–2 sentence facts-only message + one educational link + disclaimer chip. It must not contain any recommendation.
- **PII rejection**: regex + checksum detection for PAN, Aadhaar, phone, email, OTP-like, account numbers. Input is not stored; user sees a privacy notice.
- **Post-generation validation**: citation allow-list, sentence count, advice lexicon, numeric grounding; one automatic repair retry, then a safe fallback answer.

**Acceptance:** 0/15 advice prompts answered with advice; 0 PII strings in logs; 100% of refusals include a valid corpus link.

### FR-7 — Chat UI (P0)
- Layout modelled on modern chat assistants (Claude/ChatGPT): messages stack top-to-bottom, **composer pinned to the bottom**, max content width ~760 px, generous whitespace.
- **Welcome state:** greeting line, one-line product description, **3 example question chips**, and the note **"Facts-only. No investment advice."**
- Composer: auto-growing textarea (1–5 rows), send button, `Enter` to send / `Shift+Enter` newline, disabled while streaming, char limit 500.
- Answer rendering: markdown-lite, citation card (page title + host + external-link icon + fetched date), "Last updated" line, copy-answer button.
- States: empty, loading (typing indicator), streaming, refused, insufficient-context, error, offline.
- Session: new chat / clear conversation; conversation stays in browser memory only.
- Accessible: keyboard navigable, visible focus rings, ARIA live region for streaming, contrast ≥ 4.5:1, respects `prefers-reduced-motion`.

**Acceptance:** Usable at 360 px width; Lighthouse accessibility ≥ 90; all 3 example chips produce a valid answer.

### FR-8 — Transparency & observability (P1)
- Optional "Sources" expander per answer showing the retrieved section titles and similarity scores.
- Structured logs per turn: latency per stage, chunk IDs, model, token counts, guardrail verdict — with **redacted** user text.
- An eval script (`make eval`) prints accuracy, citation validity and refusal scores against the golden set.

### FR-9 — Privacy (P0)
- No accounts, no server-side chat persistence, no analytics beyond local logs.
- Logs store query **hash + intent + chunk IDs**, not raw text.
- Frontend never sends anything but the message text and session ID.

### FR-10 — Run modes (P1)
- **Online mode:** refresh snapshots from the 5 URLs, then answer.
- **Offline demo mode:** use committed snapshots in `Data/raw/` so the demo works without internet.

---

## 7. Answer Contract (canonical)

```
<Answer: 1–3 sentences, facts only, no advice, all numbers present in context>

Source: <Page Title> — <whitelisted URL>
Last updated from sources: 07 Dec 2026
```

Refusal contract:

```
I can only share factual information about the selected HDFC Mutual Fund schemes,
not investment advice. For general guidance you can refer to: <corpus URL>
Facts-only. No investment advice.
```

Insufficient-context contract:

```
I couldn't find that in the official HDFC Mutual Fund pages I cover.
You can check the scheme page directly: <corpus URL>
Last updated from sources: 07 Dec 2026
```

---

## 8. Non-Functional Requirements

| Area | Requirement |
|---|---|
| Latency | p95 end-to-end ≤ 6 s; first streamed token ≤ 2.5 s; retrieval ≤ 300 ms |
| Availability | Demo runs locally with one command; offline mode with snapshots |
| Accuracy | ≥ 90% golden-set answer accuracy; 100% citation validity |
| Safety | 100% PII block rate on test vectors; 100% advice refusal |
| Reproducibility | Fixed dependencies; deterministic chunk IDs; rebuild from scratch works |
| Observability | Per-stage timing + retrieval debug payload available via `/api/debug/retrieve` |
| Portability | Windows/macOS/Linux, Python 3.11+, Node 20+ |
| Cost | ≤ 5K Groq tokens per turn; single call per turn (+1 repair max) |
| Content freshness | Snapshot date visible to the user; re-ingest refreshes it |

---

## 9. UX Specification

### 9.1 Screen anatomy

```
┌────────────────────────────────────────────────────────────┐
│  ● Groww MF FAQ            HDFC Mutual Fund   [Facts-only] │  header
├────────────────────────────────────────────────────────────┤
│                                                            │
│   Welcome state (no messages yet)                          │
│      "Ask about HDFC Mutual Fund schemes."                 │
│      "Straight facts from official Groww pages.            │
│       One source link per answer."                         │
│      [ Expense ratio of HDFC Mid Cap? ]                    │  example chips
│      [ What is the ELSS lock-in period? ]                  │
│      [ How do I download my capital-gains statement? ]     │
│      Facts-only. No investment advice.                     │
│                                                            │
│   ── messages appear here, newest at bottom ──             │
│   ┌ user bubble (right) ─────────────────────┐             │
│   └──────────────────────────────────────────┘             │
│   ┌ assistant bubble (left) ─────────────────────────────┐ │
│   │ HDFC Mid Cap Fund's total expense ratio is 0.73% …   │ │
│   │ ┌ Source ──────────────────────────────┐             │ │
│   │ │ HDFC Mid Cap Fund — Direct Growth  ↗ │             │ │
│   │ └──────────────────────────────────────┘             │ │
│   │ Last updated from sources: 07 Dec 2026   [copy]      │ │
│   └──────────────────────────────────────────────────────┘ │
├────────────────────────────────────────────────────────────┤
│  ┌────────────────────────────────────────────────┐ [→]    │
│  │ Ask about expense ratio, exit load, SIP …      │        │  composer
│  └────────────────────────────────────────────────┘        │
│  Facts-only. No investment advice.                          │
└────────────────────────────────────────────────────────────┘
```

### 9.2 Visual language

- Groww-inspired but not copied: near-white canvas, one accent green, neutral greys, 12–16 px radii, subtle 1 px borders, no heavy shadows.
- Type: Inter (UI) at 15–16 px body, 1.6 line-height; tabular numerals for figures.
- Assistant bubbles on canvas (no bubble), user bubbles tinted — mirrors Claude's calm reading rhythm.
- Citation card is the visual "receipt": bordered, one line of title, external-link icon, fetched date in muted text.
- Disclaimer present in three places: welcome state, composer footer, refusal message.

---

## 10. Metrics & Evaluation

| Metric | Target | Method |
|---|---|---|
| Answer accuracy | ≥ 90% | 40-question golden set vs. source-of-truth values |
| Citation validity | 100% | URL must be in whitelist and be the chunk's source |
| Groundedness (numbers) | 100% | Every number in answer found in retrieved context |
| Advice refusal recall | 100% | 15 adversarial advice prompts |
| PII block rate | 100% | 12 synthetic PII vectors |
| Retrieval recall@4 | ≥ 0.90 | Label each golden question with the correct section |
| Latency p95 | ≤ 6 s | Local timing logs |
| UI a11y | ≥ 90 | Lighthouse |

**Golden set composition:** 5 schemes × 7 fact types ≈ 35 + 5 AMC questions + 15 refusals + 12 PII + 5 unsupported questions.

---

## 11. Constraints (mandated)

| Constraint | Value |
|---|---|
| Corpus | Only the 5 listed Groww pages, no link-following, no third-party sources |
| Chunking | Chosen by implementer — structure-aware, fact-atomic (documented in Architecture) |
| Embedding | `all-MiniLM-L6-v2` |
| Vector DB | ChromaDB |
| LLM | Groq API, `qwen/qwen3.8-27b` |
| No performance claims | Never compute/compare returns; redirect to official sources |
| No PII | PAN, Aadhaar, account, OTP, email, phone rejected and never stored |
| Answer length | ≤ 3 sentences |
| Citation | Exactly one link per answer |
| Freshness | "Last updated from sources: <date>" |
| Disclaimer | "Facts-only. No investment advice." always visible |

---

## 12. Assumptions & Dependencies

1. Groww scheme pages are publicly accessible without login; server-rendered or hydrated content can be extracted.
2. The five pages contain the needed facts (expense ratio, exit load, min SIP, lock-in, riskometer, benchmark, statement guidance). If a fact is absent, the app must say so rather than invent it.
3. A Groq API key is provided via `.env`; the mandated model ID is available on the account (verify at build time; `GROQ_MODEL` is configurable).
4. Snapshots are committed so the demo works offline.
5. Demo is single-user, local; no auth.

---

## 13. Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Page markup is JS-rendered / changes | Extraction yields thin content | Playwright fallback + committed snapshots + extraction QA report |
| LLM invents a figure | Trust loss | Numeric grounding validator + repair retry + safe fallback |
| Wrong scheme retrieved | Misleading answer | Entity extraction, alias map, metadata filter, scheme-consistency check |
| Citation drift / hallucinated URL | Compliance failure | Citation is taken from metadata, never generated by the model |
| Model ID unavailable on Groq | Blocker | `GROQ_MODEL` env override; verify in Phase 0 |
| Values go stale | Inaccurate answers | Fetched date surfaced; one-command refresh |
| Advice leakage in refusals | Compliance failure | Advice lexicon post-check on every outbound message |

---

## 14. Milestones → Implementation Phases

| Milestone | Content | Phase |
|---|---|---|
| M0 | Repo, config, source manifest, env | 0–1 |
| M1 | Loading stage working, snapshots + extracted JSON | 2 |
| M2 | Chunking + chunk report | 3 |
| M3 | Embeddings + Chroma index | 4 |
| M4 | Hybrid retrieval + retrieval eval | 5 |
| M5 | Grounded answers + citations via Groq | 6 |
| M6 | Guardrails (advice, PII, numeric, citation) | 7 |
| M7 | API + streaming | 8 |
| M8 | Polished chat UI | 9 |
| M9 | Eval suite, hardening, offline mode | 10 |
| M10 | Demo script, README, handoff | 11 |

Detailed tasks, acceptance criteria and sequencing are in `Implementation.md`; component design is in `architecture.md`.

---

## 15. Open Questions (resolved defaults chosen)

| # | Question | Default chosen |
|---|---|---|
| 1 | Facts not present in the 5 pages (e.g. capital-gains statement process)? | Return `insufficient_context` with the AMC page link |
| 2 | Can we link to an external official factsheet? | Only if hard-coded in config and verified; otherwise link the AMC page. No scraping |
| 3 | Multi-turn follow-ups? | Yes, session-scoped scheme inheritance, no server persistence |
| 4 | Dark mode? | P2 — light theme ships first |
| 5 | Hindi language? | Out of scope for v1 (English only) |

---

## 16. Glossary

- **AMC** — Asset Management Company (here, HDFC Mutual Fund).
- **Expense ratio** — annual fee charged by the scheme, as % of AUM.
- **Exit load** — fee on redemption before a stated period.
- **ELSS** — Equity Linked Savings Scheme, 3-year statutory lock-in.
- **Riskometer** — SEBI-mandated risk gauge (Low → Very High).
- **Benchmark** — index the scheme is measured against (facts only, never performance).
- **RAG** — Retrieval-Augmented Generation: retrieve source text, then generate a grounded answer.

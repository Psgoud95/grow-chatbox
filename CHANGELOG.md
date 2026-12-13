# Changelog

One line per phase; artifact paths are relative to the repo root. Snapshot date 2026-12-07.

## Phase 0 — Corpus definition
- Locked the corpus to five Groww pages in `config/sources.yaml` (AMC + Large Cap, Flexi Cap, ELSS, Mid Cap), with the legacy `hdfc-equity-fund-direct-growth` slug as the Flexi Cap URL.

## Phase 1 — Loading
- Added `app/ingest/manifest.py` (URL allow-list, normalisation, aliases) and `app/ingest/loader.py` (`--refresh`, `--offline`, `--only`); 5/5 pages loaded to `Data/raw/` with fetch dates in `Data/processed/`.

## Phase 2 — Extraction
- Added `app/ingest/extractor.py`: Groww-specific section/fact extraction, performance and holdings dropped, exit-load history trimmed, AMC-level AUM and AMC incorporation date removed from scheme pages; 13–14 facts per scheme, 3 AMC facts.

## Phase 3 — Chunking
- Added `app/ingest/chunker.py` and `chunk_qa.py`: 62 chunks (60 fact atoms), median 25 tokens, max 210; gates `split_fact_violations=0`, `orphan_value_chunks=0` in `Data/index/chunk_qa_report.json`.

## Phase 4 — Embedding
- Added `app/ingest/indexer.py` and `app/core/chroma_compat.py`: all-MiniLM-L6-v2 via Chroma ONNX into `Data/chroma` collection `groww_hdfc_faq`; idempotent upsert/prune, manifest in `Data/index/index_manifest.json`.

## Phase 5 — Retrieval
- Added `app/retrieval/query_parser.py` and `hybrid_retriever.py`: scheme/fact slots, scoped follow-ups, dense + BM25 + RRF, boosts, MMR, hard scheme scope, similarity and fact-coverage gates; smoke output in `Data/index/retrieval_smoke.txt`.

## Phase 6 — Guardrails
- Added `app/guardrails/{pii,input_guard,output_guard,responses}.py`: PAN/Aadhaar (Verhoeff)/phone/email/OTP/account blocking, advice/performance/tax/portfolio/off-topic/prompt-injection refusals, citation allow-list, 3-sentence and grounded-number validation.

## Phase 7 — Generation
- Added `app/generation/{prompt_builder,groq_client,answer_assembler}.py`: Groq `qwen/qwen3.8-27b` JSON mode with retry and think-tag stripping, one validator repair attempt, deterministic extractive fallback from `Data/index/facts.json`.

## Phase 8 — Orchestration
- Added `app/services/orchestrator.py` and `session_store.py`: guard → parse → needs-scheme → retrieve → generate → validate → assemble, in-memory sessions with TTL and 20/300 s rate limit; CLI entry in `app/cli.py`.

## Phase 9 — API
- Added `app/api/{schemas,routes}.py` and `app/main.py`: `/api/chat` (JSON + SSE), `/api/health`, `/api/examples`, `/api/corpus`, `/api/meta`, gated `/api/debug/retrieve`; CORS, trace IDs, static `web/dist`, consistent error shapes.

## Phase 10 — Chat UI
- Added `web/` (React + Vite): welcome state with three example chips, bottom composer with Enter/Shift+Enter and stop, streaming answers, single citation card, last-updated line, retrieved-sources list, knowledge-base panel, responsive CSS; `npm run build` green, Lighthouse a11y/best-practices/SEO 100.

## Phase 11 — Evaluation, tests, docs
- Added `Data/eval/golden_set.jsonl` (85 generated/reviewed cases), `app/eval/run_eval.py` (accuracy, refusals, PII, citation validity, contract, groundedness, p50/p95; non-zero exit on misses), 49 pytest tests, `scripts/demo.py`, `scripts/build_golden_set.py`, README, Makefile, `.env.example`, `.gitignore`, `docs/rag_walkthrough.md`.

## Phase 12 — Deployment
- Shipped both halves to **Vercel**: `grow-chatbox` (static Vite UI) and `grow-chatbox-api` (FastAPI framework preset, ~400 MB bundle). Added `app/core/runtime.py` to stage `Data/chroma` into `/tmp` and rebuild it when the bundle has none, `/tmp` model cache wiring in the indexer, stdout fallback for file logging, `.python-version`, `.vercelignore`, and a Vercel-first `docs/deployment.md`; `render.yaml` kept as the long-lived-host alternative.

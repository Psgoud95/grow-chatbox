"""HTTP surface: chat (SSE + JSON), corpus, health, debug retrieval."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Iterator

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.api.schemas import ChatRequest, ChatResponse
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.utils import read_json
from app.guardrails import responses
from app.ingest.manifest import load_manifest
from app.retrieval.query_parser import parse_query
from app.services.orchestrator import Orchestrator

router = APIRouter(prefix="/api")

EXAMPLES = [
    "What is the expense ratio of HDFC Mid Cap Fund?",
    "What is the lock-in period for HDFC ELSS Tax Saver Fund?",
    "What is the minimum SIP for HDFC Large Cap Fund?",
]


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _word_chunks(text: str, size: int = 4) -> Iterator[str]:
    words = text.split(" ")
    for i in range(0, len(words), size):
        piece = " ".join(words[i : i + size])
        yield piece if i == 0 else " " + piece


def _orchestrator(request: Request) -> Orchestrator:
    orch = getattr(request.app.state, "orchestrator", None)
    if orch is None:
        raise AppError(
            "The knowledge index is not loaded. Run the ingest and index steps first.",
            code="index_unavailable",
            status=503,
        )
    return orch


@router.post("/chat")
async def chat(payload: ChatRequest, request: Request):
    settings = get_settings()
    orch = _orchestrator(request)

    if payload.stream:
        async def event_stream():
            try:
                if payload.session_id:
                    yield _sse("meta", {"session_id": payload.session_id})
                yield _sse("status", {"stage": "checking"})
                result = await asyncio.to_thread(orch.answer, payload.message, payload.session_id)
                body = result.payload.as_dict()
                retrieval = result.trace.get("retrieval") or {}
                sources = [
                    {
                        "section": chunk["section"],
                        "scheme": chunk["scheme"],
                        "fact_type": chunk["fact_type"],
                        "score": chunk["score"],
                    }
                    for chunk in retrieval.get("candidates", [])[:3]
                ]

                if body["verdict"] == "rate_limited":
                    yield _sse("error", {"code": "rate_limited", "message": responses.RATE_LIMITED})
                    return

                yield _sse("status", {"stage": "answering"})
                for piece in _word_chunks(body["answer"]):
                    yield _sse("delta", {"text": piece})
                    await asyncio.sleep(0.012)

                if body.get("citation"):
                    yield _sse("citation", body["citation"])
                yield _sse(
                    "done",
                    {
                        "session_id": result.session_id,
                        "verdict": body["verdict"],
                        "last_updated": body["last_updated"],
                        "confidence": body["confidence"],
                        "mode": body["mode"],
                        "sources": sources,
                        "latency_ms": result.trace.get("timings", {}),
                    },
                )
            except Exception as exc:  # noqa: BLE001 - never leak a stack trace
                yield _sse("error", {"code": "internal_error", "message": responses.UPSTREAM_ERROR})

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    result = await asyncio.to_thread(orch.answer, payload.message, payload.session_id)
    body = result.payload.as_dict()
    if body["verdict"] == "rate_limited":
        return JSONResponse(
            status_code=429,
            content={"code": "rate_limited", "message": responses.RATE_LIMITED},
        )
    return ChatResponse(session_id=result.session_id, **{k: body[k] for k in body if k != "meta"})


@router.get("/health")
async def health() -> dict[str, Any]:
    settings = get_settings()
    chunks = settings.index_dir / "chunks.jsonl"
    index_manifest = settings.index_dir / "index_manifest.json"
    return {
        "status": "ok",
        "index_loaded": chunks.exists() and index_manifest.exists(),
        "model": settings.groq_model,
        "embedding_model": settings.embedding_model,
        "mode": "llm" if settings.groq_api_key else "extractive",
    }


@router.get("/examples")
async def examples() -> dict[str, Any]:
    return {"examples": EXAMPLES, "disclaimer": responses.DISCLAIMER}


@router.get("/corpus")
async def corpus() -> dict[str, Any]:
    settings = get_settings()
    manifest = load_manifest()
    report_path = settings.index_dir / "chunk_report.json"
    report = read_json(report_path) if report_path.exists() else {"per_source": {}}
    pages = []
    for page in manifest.pages:
        processed = settings.processed_dir / f"{page.id}.json"
        doc = read_json(processed) if processed.exists() else {}
        pages.append(
            {
                "id": page.id,
                "title": page.title,
                "url": page.url,
                "doc_type": page.doc_type,
                "scheme": page.scheme,
                "category": page.category,
                "fetched_at": doc.get("fetched_at"),
                "chunks": report.get("per_source", {}).get(page.id, 0),
                "sections": [s["heading"] for s in doc.get("sections", [])],
            }
        )
    return {"amc": manifest.amc, "corpus_version": manifest.corpus_version, "pages": pages}


@router.get("/meta")
async def meta() -> dict[str, Any]:
    settings = get_settings()
    path = settings.index_dir / "index_manifest.json"
    if not path.exists():
        raise AppError("Index has not been built yet.", code="index_unavailable", status=503)
    return read_json(path)


@router.post("/debug/retrieve")
async def debug_retrieve(request: Request, payload: dict[str, Any]):
    settings = get_settings()
    if not settings.debug:
        raise AppError("Debug endpoints are disabled.", code="not_found", status=404)
    query = str(payload.get("query", "")).strip()
    if not query:
        raise AppError("query is required", code="invalid_request", status=400)
    slots = parse_query(query)
    result = request.app.state.orchestrator.retriever.retrieve(slots)
    return {
        "query": query,
        "slots": {
            "schemes": slots.schemes,
            "scheme_names": slots.scheme_names,
            "fact_types": slots.fact_types,
        },
        "sufficient": result.sufficient,
        "best_similarity": result.best_similarity,
        "filter_fallback": result.filter_fallback,
        "chunks": [
            {
                "chunk_id": c.chunk_id,
                "section": c.metadata["section"],
                "scheme": c.metadata["scheme"],
                "fact_type": c.metadata["fact_type"],
                "score": round(c.final_score, 5),
                "dense": round(c.dense_score, 4),
                "lexical": round(c.lexical_score, 3),
                "document": c.document,
            }
            for c in result.chunks
        ],
        "debug": result.debug,
    }

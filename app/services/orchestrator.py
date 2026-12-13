"""Query orchestrator: guard -> parse -> retrieve -> generate -> validate -> assemble."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger, log_event, timed
from app.core.utils import human_date, read_json
from app.generation.answer_assembler import AnswerPayload, assemble, extractive_answer, fact_value
from app.generation.groq_client import GroqClient
from app.generation.prompt_builder import build_messages
from app.guardrails import responses
from app.guardrails.input_guard import classify
from app.guardrails.output_guard import validate
from app.guardrails.pii import detect_pii
from app.ingest.manifest import Manifest, load_manifest
from app.retrieval.hybrid_retriever import HybridRetriever, build_context
from app.retrieval.query_parser import parse_query
from app.services.session_store import SessionState, SessionStore

logger = get_logger(__name__)

# Facts that only make sense for one named scheme. "statement" and AMC facts
# are deliberately excluded: they are answerable without a scheme scope.
SCHEME_FACTS = {
    "expense_ratio",
    "exit_load",
    "stamp_duty",
    "min_sip",
    "min_lumpsum",
    "lock_in",
    "riskometer",
    "benchmark",
    "nav",
    "rating",
    "fund_manager",
    "launch_date",
}


@dataclass
class TurnResult:
    payload: AnswerPayload
    session_id: str
    trace: dict[str, Any]


class Orchestrator:
    def __init__(self, retriever: HybridRetriever | None = None, sessions: SessionStore | None = None) -> None:
        self.settings = get_settings()
        self.manifest: Manifest = load_manifest()
        self.retriever = retriever or HybridRetriever()
        self.sessions = sessions or SessionStore(
            ttl_minutes=self.settings.session_ttl_minutes,
            max_sessions=2000,
        )
        self.groq = GroqClient()
        self.facts: dict[str, Any] = read_json(self.settings.index_dir / "facts.json")

    # ------------------------------------------------------------------
    def _source_url(self, source_id: str | None, site_map: dict[str, dict[str, Any]]) -> str:
        if source_id and source_id in site_map:
            return str(site_map[source_id]["url"])
        page = self.manifest.by_id("amc_hdfc")
        return page.url if page else "https://groww.in/mutual-funds/amc/hdfc-mutual-funds"

    def _refusal(self, intent: str, source_id: str | None) -> AnswerPayload:
        page = self.manifest.by_id(source_id or "amc_hdfc")
        fetched = None
        if page:
            processed = self.settings.processed_dir / f"{page.id}.json"
            if processed.exists():
                fetched = read_json(processed).get("fetched_at")
        citation = (
            {
                "title": page.title,
                "url": page.url,
                "section": "AMC overview",
                "fetched_at": fetched,
                "source_id": page.id,
            }
            if page
            else None
        )
        return assemble(
            answer=responses.REFUSAL,
            citation=citation,
            confidence=0.0,
            mode="guardrail",
            verdict="refused",
            meta={"reason": intent},
        )

    def _needs_scheme(self) -> AnswerPayload:
        page = self.manifest.by_id("amc_hdfc")
        fetched = None
        if page:
            processed = self.settings.processed_dir / f"{page.id}.json"
            if processed.exists():
                fetched = read_json(processed).get("fetched_at")
        citation = (
            {
                "title": page.title,
                "url": page.url,
                "section": "AMC overview",
                "fetched_at": fetched,
                "source_id": page.id,
            }
            if page
            else None
        )
        return assemble(
            answer=responses.NEEDS_SCHEME,
            citation=citation,
            confidence=0.3,
            mode="guardrail",
            verdict="needs_scheme",
            meta={"reason": "scheme_missing"},
        )

    def _insufficient(self, slots, retrieval, site_map) -> AnswerPayload:
        source_id = slots.primary_scheme or "amc_hdfc"
        page = self.manifest.by_id(source_id) or self.manifest.by_id("amc_hdfc")
        fetched = None
        if page:
            processed = self.settings.processed_dir / f"{page.id}.json"
            if processed.exists():
                fetched = read_json(processed).get("fetched_at")
        citation = (
            {
                "title": page.title,
                "url": page.url,
                "section": "Page",
                "fetched_at": fetched,
                "source_id": page.id,
            }
            if page
            else None
        )
        answer = responses.INSUFFICIENT
        return assemble(
            answer=answer,
            citation=citation,
            confidence=0.2,
            mode="guardrail",
            verdict="insufficient_context",
            meta={"best_similarity": retrieval.best_similarity if retrieval else None},
        )

    # ------------------------------------------------------------------
    def answer(self, message: str, session_id: str | None = None, *, debug: bool = False) -> TurnResult:
        settings = self.settings
        timings: dict[str, float] = {}
        state = self.sessions.get(session_id)

        if not self.sessions.check_rate_limit(
            state, settings.rate_limit_requests, settings.rate_limit_window_seconds
        ):
            payload = assemble(
                answer=responses.RATE_LIMITED,
                citation=None,
                confidence=0.0,
                mode="guardrail",
                verdict="rate_limited",
            )
            return TurnResult(payload, state.session_id, {"timings": timings})

        # ---- guardrails (input) -------------------------------------
        with timed("guard", timings):
            pii_types = detect_pii(message)
            verdict = classify(message) if not pii_types else None

        if pii_types:
            log_event(logger, "pii_blocked", types=pii_types, session=state.session_id)
            payload = assemble(
                answer=responses.PII_BLOCKED,
                citation=None,
                confidence=0.0,
                mode="guardrail",
                verdict="pii_blocked",
                meta={"pii_types": pii_types},
            )
            return TurnResult(payload, state.session_id, {"guard": "pii", "timings": timings})

        if verdict is None:  # pragma: no cover - defensive
            verdict = classify(message)

        if verdict.intent != "factual":
            if verdict.intent == "injection":
                payload = assemble(
                    answer=responses.INJECTION_BLOCKED,
                    citation=None,
                    confidence=0.0,
                    mode="guardrail",
                    verdict="refused",
                    meta={"reason": "injection"},
                )
            else:
                payload = self._refusal(verdict.intent, verdict.educational_source)
            log_event(logger, "guard_refusal", intent=verdict.intent, session=state.session_id)
            return TurnResult(payload, state.session_id, {"guard": verdict.intent, "timings": timings})

        # ---- retrieval ----------------------------------------------
        slots = parse_query(message, last_scheme=state.last_scheme)
        # "what about the ELSS one?" keeps the previous fact type.
        if not slots.fact_types and state.last_fact_types:
            slots.fact_types = list(state.last_fact_types)

        unknown_scheme = re.search(
            r"\bhdfc\b[^?.]{0,60}\b(fund|scheme|cap|elss|etf|index|fof)\b", message, re.I
        )
        if (
            unknown_scheme
            and not slots.schemes
            and not slots.inherited_scheme
            and "amc" not in slots.fact_types
        ):
            page = self.manifest.by_id("amc_hdfc")
            fetched = None
            processed = self.settings.processed_dir / "amc_hdfc.json"
            if processed.exists():
                fetched = read_json(processed).get("fetched_at")
            citation = (
                {
                    "title": page.title,
                    "url": page.url,
                    "section": "AMC overview",
                    "fetched_at": fetched,
                    "source_id": page.id,
                }
                if page
                else None
            )
            payload = assemble(
                answer=responses.UNKNOWN_SCHEME,
                citation=citation,
                confidence=0.2,
                mode="guardrail",
                verdict="out_of_scope",
                meta={"reason": "scheme_not_in_corpus"},
            )
            return TurnResult(payload, state.session_id, {"guard": "unknown_scheme", "timings": timings})

        # A scheme-level fact with no scheme named cannot be answered honestly.
        if (
            not slots.schemes
            and not slots.inherited_scheme
            and set(slots.fact_types) & SCHEME_FACTS
        ):
            payload = self._needs_scheme()
            return TurnResult(payload, state.session_id, {"guard": "needs_scheme", "timings": timings})

        with timed("retrieve", timings):
            retrieval = self.retriever.retrieve(slots)
            context, citations = build_context(retrieval.chunks, settings.context_token_budget)

        if not retrieval.sufficient or not citations:
            payload = self._insufficient(slots, retrieval, {})
            return TurnResult(
                payload,
                state.session_id,
                {"retrieval": retrieval.debug, "timings": timings},
            )

        top = retrieval.chunks[0]
        citation = dict(citations["S1"])
        citation["section"] = top.metadata["section"]
        source_id = citation["source_id"]
        facts = self.facts.get(source_id, {}) or {}
        extra_numbers = set()
        from app.core.utils import numbers_in

        for value in facts.values():
            if isinstance(value, dict) and value.get("value"):
                extra_numbers |= numbers_in(str(value["value"]))

        # If a requested scheme fact exists nowhere for the retrieved scheme,
        # say so instead of quoting an unrelated sentence.
        covered_facts = {chunk.metadata["fact_type"] for chunk in retrieval.chunks[:4]}
        missing_facts = [
            fact
            for fact in slots.fact_types
            if fact in SCHEME_FACTS and fact not in covered_facts and fact_value(facts, fact) is None
        ]
        if missing_facts:
            payload = self._insufficient(slots, retrieval, {})
            return TurnResult(
                payload,
                state.session_id,
                {
                    "retrieval": retrieval.debug,
                    "guard": "fact_missing",
                    "missing": missing_facts,
                    "timings": timings,
                },
            )

        if slots.schemes:
            state.last_scheme = slots.schemes[0]
        state.last_fact_types = slots.fact_types

        # ---- generation ---------------------------------------------
        mode = "extractive"
        confidence = 0.75
        answer_text: str | None = None
        issues: list[str] = []

        if self.groq.available:
            with timed("generate", timings):
                messages = build_messages(message, slots, context)
                try:
                    data = self.groq.complete_json(messages)
                    answer_text = str(data.get("answer", "")).strip()
                    citation_key = str(data.get("citation_id", "S1")).upper()
                    if citation_key in citations:
                        citation = dict(citations[citation_key])
                        citation["section"] = top.metadata["section"]
                    confidence = float(data.get("confidence", 0.7) or 0.7)
                    mode = "llm"
                    if data.get("refused"):
                        payload = self._refusal("model_refusal", source_id)
                        return TurnResult(payload, state.session_id, {"retrieval": retrieval.debug, "timings": timings})
                except Exception as exc:  # noqa: BLE001 - fall back to extraction
                    log_event(logger, "generation_failed", error=str(exc)[:200])
                    answer_text = None

        if not answer_text:
            answer_text = extractive_answer(slots, facts, retrieval.chunks)
            mode = "extractive"
            confidence = min(confidence, 0.8)

        with timed("validate", timings):
            check = validate(
                answer_text,
                context=context,
                citation_url=citation["url"],
                allowed_urls={p.url for p in self.manifest.pages},
                max_sentences=settings.max_answer_sentences,
                extra_numbers=extra_numbers,
            )
            issues = check.issues
            if not check.ok and mode == "llm":
                # one repair attempt with explicit feedback
                try:
                    repair_messages = messages + [
                        {"role": "assistant", "content": answer_text},
                        {
                            "role": "user",
                            "content": "Your answer failed validation: "
                            + "; ".join(issues)
                            + ". Rewrite it using only numbers present in CONTEXT, at most 3 sentences, no advice.",
                        },
                    ]
                    data = self.groq.complete_json(repair_messages)
                    answer_text = str(data.get("answer", "")).strip()
                    key = str(data.get("citation_id", "S1")).upper()
                    if key in citations:
                        citation = dict(citations[key])
                        citation["section"] = top.metadata["section"]
                    check = validate(
                        answer_text,
                        context=context,
                        citation_url=citation["url"],
                        allowed_urls={p.url for p in self.manifest.pages},
                        max_sentences=settings.max_answer_sentences,
                        extra_numbers=extra_numbers,
                    )
                    issues = check.issues
                except Exception:  # noqa: BLE001
                    pass

            if not check.ok:
                # last resort: deterministic extraction that only uses source text
                fallback = extractive_answer(slots, facts, retrieval.chunks)
                fallback_check = validate(
                    fallback,
                    context=context,
                    citation_url=citation["url"],
                    allowed_urls={p.url for p in self.manifest.pages},
                    max_sentences=settings.max_answer_sentences,
                    extra_numbers=extra_numbers,
                )
                if fallback_check.ok:
                    answer_text = fallback
                    check = fallback_check
                    mode = "extractive_fallback"
                else:
                    payload = assemble(
                        answer=responses.INSUFFICIENT,
                        citation=citation,
                        confidence=0.2,
                        mode="guardrail",
                        verdict="insufficient_context",
                        meta={"issues": issues},
                    )
                    return TurnResult(payload, state.session_id, {"retrieval": retrieval.debug, "timings": timings})

        payload = assemble(
            answer=check.answer,
            citation=citation,
            confidence=confidence,
            mode=mode,
            verdict="answered",
            meta={"retrieval": retrieval.debug if debug else None},
        )

        log_event(
            logger,
            "turn_answered",
            scheme=slots.primary_scheme,
            fact_types=slots.fact_types,
            chunks=[c.chunk_id for c in retrieval.chunks],
            verdict="answered",
            mode=mode,
            timings=timings,
        )

        return TurnResult(
            payload,
            state.session_id,
            {
                "retrieval": retrieval.debug,
                "timings": timings,
                "guard": "factual",
                "issues": issues,
            },
        )

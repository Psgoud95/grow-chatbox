"""Turn a model response (or a deterministic extraction) into the answer contract."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.core.utils import human_date, split_sentences, truncate_sentences
from app.retrieval.hybrid_retriever import RetrievedChunk
from app.retrieval.query_parser import QuerySlots

TEMPLATES: dict[str, str] = {
    "expense_ratio": "The expense ratio of {scheme} is {value}.",
    "exit_load": "{scheme} has an exit load of {value}.",
    "stamp_duty": "The stamp duty on investment for {scheme} is {value}.",
    "min_sip": "The minimum SIP for {scheme} is {value}.",
    "min_lumpsum": "The minimum lumpsum investment for {scheme} is {value}.",
    "lock_in": "{scheme} has a lock-in period of {value}.",
    "riskometer": "{scheme} is rated {value} risk on the riskometer.",
    "benchmark": "The benchmark for {scheme} is {value}.",
    "aum": "The fund size (AUM) of {scheme} is {value}.",
    "nav": "The latest NAV of {scheme} is {value}.",
    "fund_manager": "{scheme} is managed by {value}.",
    "launch_date": "{scheme} was launched on {value}.",
    "rating": "{scheme} has a Groww rating of {value}.",
    "amc_scheme_count": "HDFC Mutual Fund has {value} schemes.",
    "amc_aum": "HDFC Mutual Fund's total AUM is {value}.",
    "amc_age": "HDFC Mutual Fund is {value} old.",
}

FACT_KEYS: dict[str, str] = {
    "expense_ratio": "expense_ratio_direct",
    "exit_load": "exit_load",
    "stamp_duty": "stamp_duty",
    "min_sip": "min_sip",
    "min_lumpsum": "min_lumpsum",
    "lock_in": "lock_in",
    "riskometer": "riskometer",
    "benchmark": "benchmark",
    "aum": "aum",
    "nav": "nav",
    "fund_manager": "fund_manager",
    "launch_date": "launch_date",
    "rating": "rating",
    "amc_scheme_count": "amc_scheme_count",
    "amc_aum": "amc_aum",
    "amc_age": "amc_age",
    "amc": "amc_scheme_count",
}


@dataclass
class AnswerPayload:
    answer: str
    citation: dict[str, Any] | None
    last_updated: str | None
    confidence: float
    mode: str
    verdict: str
    meta: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "citation": self.citation,
            "last_updated": self.last_updated,
            "confidence": round(self.confidence, 2),
            "mode": self.mode,
            "verdict": self.verdict,
            "meta": self.meta,
        }


def fact_value(facts: dict[str, Any], fact_type: str) -> str | None:
    key = FACT_KEYS.get(fact_type)
    if not key:
        return None
    raw = facts.get(key)
    if isinstance(raw, dict):
        raw = raw.get("value")
    if raw is None:
        return None
    value = str(raw).strip().rstrip(".")
    value = re.sub(r"(?<=\d)(Cr|crore|lakh)\b", r" \1", value, flags=re.I)
    return value or None


def _scheme_name(slots: QuerySlots, facts: dict[str, Any]) -> str:
    # Prefer the scheme actually retrieved: the answer and citation must agree.
    scheme = facts.get("scheme")
    if isinstance(scheme, str) and scheme:
        return scheme
    if slots.scheme_names:
        return slots.scheme_names[0]
    return "The scheme"


TEMPLATE_TYPE = {"amc": "amc_scheme_count"}


def extractive_answer(
    slots: QuerySlots,
    facts: dict[str, Any],
    chunks: list[RetrievedChunk],
) -> str:
    """Grounded, deterministic answer used when no LLM key is configured."""
    scheme = _scheme_name(slots, facts)
    for fact_type in slots.fact_types:
        value = fact_value(facts, fact_type)
        if not value:
            continue
        template_type = TEMPLATE_TYPE.get(fact_type, fact_type)
        template = TEMPLATES.get(template_type)
        if not template:
            continue
        if template_type == "exit_load" and value.lower() in {"nil", "none", "no exit load"}:
            return f"{scheme} has no exit load (Nil)."
        return template.format(scheme=scheme, value=value)

    if chunks:
        body = chunks[0].document.split("\n", 1)[-1]
        sentences = split_sentences(body)
        if sentences:
            return truncate_sentences(" ".join(sentences), 2)
    return "I couldn't find that in the official HDFC Mutual Fund pages I cover."


def assemble(
    *,
    answer: str,
    citation: dict[str, Any] | None,
    confidence: float,
    mode: str,
    verdict: str = "answered",
    meta: dict[str, Any] | None = None,
) -> AnswerPayload:
    return AnswerPayload(
        answer=answer.strip(),
        citation=citation,
        last_updated=human_date(citation.get("fetched_at")) if citation else None,
        confidence=confidence,
        mode=mode,
        verdict=verdict,
        meta=meta or {},
    )

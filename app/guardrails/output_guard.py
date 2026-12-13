"""Output validation: citation, length, advice, numeric grounding, PII echo."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.utils import numbers_in, split_sentences, truncate_sentences
from app.guardrails.pii import detect_pii

ADVICE_OUTPUT = re.compile(
    r"\b(you should|i recommend|we recommend|advisable|best (?:fund|option|choice)|guaranteed|"
    r"assured returns|will (?:rise|fall|go up|double)|buy now|sell now|hold on|invest in this fund|"
    r"good fund|safe bet)\b",
    re.I,
)

HTML = re.compile(r"<[^>]+>")

# Numbers that are part of the answer scaffolding, not factual claims.
SCAFFOLD_NUMBERS = {"1", "2", "3"}


@dataclass
class ValidationResult:
    ok: bool
    answer: str
    issues: list[str] = field(default_factory=list)


def sanitize(answer: str) -> str:
    answer = HTML.sub("", answer)
    answer = answer.replace("**", "").replace("`", "")
    return " ".join(answer.split()).strip()


def validate(
    answer: str,
    *,
    context: str,
    citation_url: str,
    allowed_urls: set[str],
    max_sentences: int = 3,
    extra_numbers: set[str] | None = None,
) -> ValidationResult:
    issues: list[str] = []
    answer = sanitize(answer)

    if not answer:
        return ValidationResult(False, "", ["empty answer"])

    if citation_url not in allowed_urls:
        issues.append("citation is not in the whitelisted corpus")

    sentences = split_sentences(answer)
    if len(sentences) > max_sentences:
        answer = truncate_sentences(answer, max_sentences)
        issues.append("answer exceeded the sentence limit")

    if ADVICE_OUTPUT.search(answer):
        issues.append("answer contains advice language")

    if detect_pii(answer):
        issues.append("answer echoes personal data")

    context_numbers = numbers_in(context) | (extra_numbers or set())
    unsupported = sorted(n for n in numbers_in(answer) if n not in context_numbers)
    if unsupported:
        issues.append(f"numbers not present in the retrieved source: {', '.join(unsupported[:4])}")

    if not re.search(r"[.!?]$", answer):
        answer += "."

    return ValidationResult(not issues, answer, issues)

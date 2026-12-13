"""Query understanding: scheme slots, fact type, follow-up inheritance."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz  # noqa: F401  # kept for future typo-tolerant matching

from app.ingest.manifest import Manifest, load_manifest

FACT_LEXICON: dict[str, list[str]] = {
    "expense_ratio": [
        r"expense ratio",
        r"total expense",
        r"\bter\b",
        r"annual (?:fee|charge)",
        r"how much .{0,20}charge",
    ],
    "exit_load": [r"exit load", r"exit fee", r"redemption (?:fee|charge)", r"early (?:exit|withdrawal)"],
    "stamp_duty": [r"stamp duty"],
    "min_sip": [r"minimum sip", r"min\.? sip", r"sip amount", r"smallest sip", r"sip start", r"start (?:a )?sip"],
    "min_lumpsum": [r"minimum lumpsum", r"minimum (?:investment|amount)", r"lump ?sum", r"one[- ]time investment"],
    "lock_in": [r"lock[\s-]?in", r"lock in period", r"withdrawal period"],
    "riskometer": [r"riskometer", r"risk (?:level|grade|category)", r"how risky", r"risk profile"],
    "benchmark": [r"benchmark", r"which index", r"track(?:s|ed)? .{0,20}index"],
    "statement": [r"capital[- ]gains? statement", r"account statement", r"download .{0,20}statement", r"statement"],
    "fund_basics": [
        r"who (?:manages|is the fund manager)",
        r"fund manager",
        r"managed by",
        r"launch(?:ed)?",
        r"\baum\b",
        r"fund size",
        r"category",
        r"\bnav\b",
        r"rating",
    ],
    "fund_manager": [r"who manages", r"fund manager", r"managed by"],
    "aum": [r"\baum\b", r"fund size", r"asset under management"],
    "nav": [r"\bnav\b", r"nav as of"],
    "launch_date": [r"launch(?:ed)?", r"when was .{0,30}started"],
    "rating": [r"\brating\b", r"rated how"],
    "amc_scheme_count": [
        r"how many schemes",
        r"number of schemes",
        r"schemes (?:does|do) .{0,40}(?:have|manage)",
    ],
    "amc_aum": [r"total aum", r"aum of (?:the )?(?:amc|hdfc mutual fund)", r"mutual fund.{0,20}aum"],
    "amc_age": [r"how old", r"\bage\b", r"incorporat", r"\binception\b"],
    "amc": [r"\bamc\b", r"fund house", r"hdfc mutual fund"],
}

FACT_PRIORITY = [
    "expense_ratio",
    "exit_load",
    "stamp_duty",
    "min_sip",
    "min_lumpsum",
    "lock_in",
    "riskometer",
    "benchmark",
    "statement",
    "fund_manager",
    "aum",
    "nav",
    "launch_date",
    "rating",
    "fund_basics",
    "amc_scheme_count",
    "amc_aum",
    "amc_age",
    "amc",
]

FOLLOW_UP = re.compile(
    r"\b(it|its|that|this|the same|what about|and for|and the|how about|also)\b",
    re.I,
)


@dataclass
class QuerySlots:
    query: str
    schemes: list[str] = field(default_factory=list)
    scheme_names: list[str] = field(default_factory=list)
    fact_types: list[str] = field(default_factory=list)
    inherited_scheme: str | None = None
    is_follow_up: bool = False

    @property
    def primary_scheme(self) -> str | None:
        return self.schemes[0] if self.schemes else self.inherited_scheme


def detect_schemes(text: str, manifest: Manifest | None = None) -> list[tuple[str, str]]:
    manifest = manifest or load_manifest()
    lowered = " ".join(text.lower().replace("&", "and").split())
    found: list[tuple[str, str]] = []

    # Alias table, longest first, so specific names win over category words.
    aliases = sorted(manifest.alias_map().items(), key=lambda kv: len(kv[0]), reverse=True)
    consumed: list[tuple[int, int]] = []
    for alias, source_id in aliases:
        for match in re.finditer(rf"\b{re.escape(alias)}\b", lowered):
            span = match.span()
            if any(s < span[1] and span[0] < e for s, e in consumed):
                continue
            consumed.append(span)
            if source_id not in [sid for sid, _ in found]:
                found.append((source_id, alias))
            break

    if found:
        return found

    # No fuzzy fallback: guessing a scheme is worse than saying we don't cover it.
    return []


def detect_fact_types(text: str) -> list[str]:
    lowered = text.lower()
    hits: list[str] = []
    for fact_type in FACT_PRIORITY:
        for pattern in FACT_LEXICON[fact_type]:
            if re.search(pattern, lowered):
                hits.append(fact_type)
                break
    return hits


def parse_query(text: str, last_scheme: str | None = None) -> QuerySlots:
    manifest = load_manifest()
    matches = detect_schemes(text, manifest)
    schemes = [sid for sid, _ in matches]
    names = [manifest.by_id(sid).scheme for sid, _ in matches if manifest.by_id(sid)]

    # Only an explicit follow-up marker inherits the previous scheme; a brand new
    # question (e.g. "who is the RBI governor?") must not be forced into a scope.
    is_follow_up = bool(FOLLOW_UP.search(text))
    inherited = None
    if not schemes and is_follow_up and last_scheme:
        inherited = last_scheme
        page = manifest.by_id(last_scheme)
        if page:
            names = [page.scheme]

    return QuerySlots(
        query=text.strip(),
        schemes=schemes,
        scheme_names=[n for n in names if n],
        fact_types=detect_fact_types(text),
        inherited_scheme=inherited,
        is_follow_up=is_follow_up,
    )

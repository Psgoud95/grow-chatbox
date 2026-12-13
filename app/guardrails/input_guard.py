"""Pre-retrieval guard: classify the question before any tokens are spent."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import yaml

from app.core.config import get_settings
from app.guardrails.pii import detect_pii


@dataclass
class GuardVerdict:
    intent: str  # factual | advice | performance | tax_advice | portfolio | pii | injection | off_topic
    reason: str = ""
    educational_source: str | None = None


@lru_cache
def _config() -> dict:
    settings = get_settings()
    with settings.guardrails_path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _matches(text: str, key: str) -> str | None:
    for pattern in _config().get(key, []):
        if re.search(pattern, text, re.I):
            return pattern
    return None


def classify(text: str) -> GuardVerdict:
    stripped = text.strip()
    fallback = _config().get("educational_fallback_source", "amc_hdfc")

    if detect_pii(stripped):
        return GuardVerdict("pii", "personal data detected")

    if _matches(stripped, "injection_patterns"):
        return GuardVerdict("injection", "instruction override attempt")

    if _matches(stripped, "portfolio_patterns"):
        return GuardVerdict("portfolio", "personal portfolio request", fallback)

    if _matches(stripped, "tax_advice_patterns"):
        return GuardVerdict("tax_advice", "personal tax advice request", fallback)

    if _matches(stripped, "performance_patterns"):
        return GuardVerdict("performance", "performance request", fallback)

    if _matches(stripped, "advice_patterns"):
        return GuardVerdict("advice", "opinion or recommendation request", fallback)

    if _matches(stripped, "off_topic_patterns"):
        return GuardVerdict("off_topic", "outside the mutual fund corpus", fallback)

    return GuardVerdict("factual")

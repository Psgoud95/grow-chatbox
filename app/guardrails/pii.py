"""PII detection. Values are never echoed back or logged."""

from __future__ import annotations

import re
from functools import lru_cache

import yaml

from app.core.config import get_settings

VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_valid(number: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", number)]
    if len(digits) != 12:
        return False
    checksum = 0
    for i, digit in enumerate(reversed(digits)):
        checksum = VERHOEFF_D[checksum][VERHOEFF_P[i % 8][digit]]
    return checksum == 0


@lru_cache
def _patterns() -> dict[str, re.Pattern[str]]:
    settings = get_settings()
    with settings.guardrails_path.open("r", encoding="utf-8") as fh:
        config = yaml.safe_load(fh)
    raw = config.get("pii_patterns", {})
    return {
        name: re.compile(pattern, re.IGNORECASE)
        for name, pattern in raw.items()
        if name != "aadhaar"
    }


@lru_cache
def _aadhaar_pattern() -> re.Pattern[str]:
    settings = get_settings()
    with settings.guardrails_path.open("r", encoding="utf-8") as fh:
        config = yaml.safe_load(fh)
    return re.compile(config["pii_patterns"]["aadhaar"], re.IGNORECASE)


def detect_pii(text: str) -> list[str]:
    found: list[str] = []
    for name, pattern in _patterns().items():
        if pattern.search(text):
            found.append(name)
    for match in _aadhaar_pattern().finditer(text):
        if verhoeff_valid(match.group(0)):
            found.append("aadhaar")
            break
    return sorted(set(found))


def scrub(text: str) -> tuple[str, list[str]]:
    types = detect_pii(text)
    redacted = text
    for name, pattern in _patterns().items():
        redacted = pattern.sub(f"[{name.upper()}_REDACTED]", redacted)
    redacted = _aadhaar_pattern().sub("[AADHAAR_REDACTED]", redacted)
    return redacted, types

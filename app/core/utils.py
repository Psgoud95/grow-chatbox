"""Small helpers shared by every stage."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------
# Tokens
# --------------------------------------------------------------------------
_ENC = None
_ENC_TRIED = False


def _encoder():
    global _ENC, _ENC_TRIED
    if _ENC is None and not _ENC_TRIED:
        _ENC_TRIED = True
        try:  # pragma: no cover - depends on local cache/network
            import tiktoken

            _ENC = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _ENC = None
    return _ENC


def count_tokens(text: str) -> int:
    """Token count with an offline-safe heuristic fallback."""
    enc = _encoder()
    if enc is not None:
        return len(enc.encode(text))
    # ~1.3 tokens per word is a decent English approximation.
    return max(1, int(len(text.split()) * 1.3))


# --------------------------------------------------------------------------
# Text
# --------------------------------------------------------------------------
_WS = re.compile(r"[ \t\u00a0]+")
_BLANK = re.compile(r"\n{3,}")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = _WS.sub(" ", text)
    text = _BLANK.sub("\n\n", text)
    return text.strip()


def slugify(text: str, max_len: int = 60) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    text = re.sub(r"[\s_-]+", "-", text)
    return text[:max_len].strip("-") or "section"


ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "rs", "inr", "e.g", "i.e", "vs", "ltd", "pvt", "no"}


def split_sentences(text: str) -> list[str]:
    """Sentence splitter that survives ₹, %, initials and 'Rs.' style tokens."""
    text = normalize_text(text)
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9₹(])", text)
    out: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        # Re-join fragments split after a known abbreviation.
        if out and out[-1].rstrip(".").split(" ")[-1].lower() in ABBREVIATIONS:
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    if out and not out[-1].endswith((".", "!", "?")):
        out[-1] += "."
    return out


def truncate_sentences(text: str, max_sentences: int) -> str:
    sentences = split_sentences(text)
    if len(sentences) <= max_sentences:
        return " ".join(sentences).strip()
    return " ".join(sentences[:max_sentences]).strip()


# --------------------------------------------------------------------------
# Hashing / files
# --------------------------------------------------------------------------
def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    tmp.replace(path)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(path)


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------
def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def human_date(iso: str | None) -> str | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso
    return dt.strftime("%d %b %Y")


# --------------------------------------------------------------------------
# Numbers
# --------------------------------------------------------------------------
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def normalize_number(token: str) -> str:
    token = token.replace("₹", "").replace("Rs.", "").replace("Rs", "").replace(",", "")
    token = token.strip().replace(" ", "")
    token = token.rstrip(".")
    if token.endswith("%"):
        token = token[:-1]
    if not token:
        return token
    # strip leading zeros and trailing decimal zeros: 04 -> 4, 0.730 -> 0.73
    if "." in token:
        head, _, tail = token.partition(".")
        head = head.lstrip("0") or "0"
        tail = tail.rstrip("0") or "0"
        token = f"{head}.{tail}"
    else:
        token = token.lstrip("0") or "0"
    return token


def numbers_in(text: str) -> set[str]:
    out: set[str] = set()
    for match in _NUM_RE.finditer(text):
        out.add(normalize_number(match.group(0)))
    return out

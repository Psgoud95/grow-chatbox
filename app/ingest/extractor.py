"""HTML -> clean, sectioned documents.

Only the five whitelisted pages are ever parsed, and links inside them are
turned into plain text: nothing is followed or queued (PRD §5.1).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from bs4 import BeautifulSoup

from app.core.utils import iso_now, normalize_text, sha256_text
from app.ingest.manifest import SourcePage

REMOVE_TAGS = ("script", "style", "noscript", "svg", "iframe", "form", "button", "nav", "footer")
NOISE_CLASS_HINTS = ("footer", "cookie", "banner", "advert", "promo", "appDownload", "topNav")

SKIP_LINE = re.compile(
    r"^(?:[;|•·\-–—]+|invest now|view details|compare|sign up|check past data|view all|read more|show more)$",
    re.I,
)
# Signed percentages are returns; unsigned ones (expense ratio) are facts.
PERFORMANCE_LINE = re.compile(r"^[+\-]\d+(?:\.\d+)?%$")
RETURN_LABELS = {"1y returns", "3y returns", "5y returns", "7y returns", "10y returns", "1y", "3y", "5y"}

RISK_RE = re.compile(r"^(low|moderate|high|very high)( to (low|moderate|high|very high))? risk$", re.I)
LOCKIN_RE = re.compile(r"(\d+)\s*y(?:ear)?s?\s*lock[\s-]?in", re.I)


def _soup(html: str) -> BeautifulSoup:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(REMOVE_TAGS):
        tag.decompose()
    for hint in NOISE_CLASS_HINTS:
        for node in soup.select(f'[class*="{hint}"]'):
            node.decompose()
    return soup


def _clean_lines(root: Any) -> list[str]:
    raw = re.sub(r"[ \t\u00a0]+", " ", root.get_text("\n"))
    lines: list[str] = []
    for line in raw.split("\n"):
        line = normalize_text(line)
        if not line or SKIP_LINE.match(line):
            continue
        if line.lower() in RETURN_LABELS:
            continue
        if len(line) <= 40 and PERFORMANCE_LINE.match(line):
            continue
        lines.append(line)
    # collapse adjacent duplicates (label/value blocks often repeat)
    out: list[str] = []
    for line in lines:
        if not out or out[-1].lower() != line.lower():
            out.append(line)
    return out


def _find(lines: list[str], label: str, start: int = 0, exact: bool = False) -> int:
    target = label.lower()
    for i in range(start, len(lines)):
        current = lines[i].lower()
        if (current == target) if exact else (target in current):
            return i
    return -1


def _next_value(lines: list[str], label: str, offsets: int = 2) -> str | None:
    idx = _find(lines, label)
    if idx < 0:
        return None
    for j in range(idx + 1, min(idx + 1 + offsets, len(lines))):
        candidate = lines[j]
        if candidate.lower() != label.lower() and len(candidate) <= 120:
            return candidate
    return None


def _section(heading: str, text: str, order: int) -> dict[str, Any]:
    return {"heading": heading, "level": 2, "text": normalize_text(text), "order": order}


# --------------------------------------------------------------------------
# Scheme pages
# --------------------------------------------------------------------------
_LABELS = {
    "Expense ratio": "Expense ratio",
    "Min. for SIP": "Minimum SIP",
    "Fund size (AUM)": "Fund size (AUM)",
    "Rating": "Rating",
}


def _header_facts(lines: list[str], stop: int) -> dict[str, str]:
    head = lines[:stop]
    facts: dict[str, str] = {}
    for label, key in _LABELS.items():
        value = _next_value(head, label)
        if value:
            facts[key] = value
    nav_idx = _find(head, "NAV:")
    if nav_idx >= 0:
        nav_label = head[nav_idx]
        facts["NAV"] = nav_label.replace("NAV:", "").strip()
        if nav_idx + 1 < len(head):
            facts["NAV value"] = head[nav_idx + 1]
    return facts


def _extract_scheme(lines: list[str], page: SourcePage) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    about_idx = max((i for i, line in enumerate(lines) if line.lower() == "about"), default=-1)
    obj_idx = _find(lines, "Investment Objective")
    bench_idx = _find(lines, "Fund benchmark")
    params_idx = _find(lines, "Scheme Information Document")
    if params_idx < 0:
        params_idx = _find(lines, "Fund house")
    exit_idx = _find(lines, "Exit load, stamp duty and tax")
    compare_idx = _find(lines, "Compare similar funds")
    calc_idx = _find(lines, "Return calculator")

    if about_idx < 0 or obj_idx < 0:
        raise ValueError(f"{page.id}: could not locate the about/objective sections")

    header = _header_facts(lines, calc_idx if calc_idx > 0 else 40)
    risk = next((line for line in lines[:40] if RISK_RE.match(line)), None)
    lock = next((line for line in lines[:40] if LOCKIN_RE.search(line)), None)

    mgmt_idx = _find(lines, "Fund management")
    tax_idx = _find(lines, "Tax implication")

    about_lines = [
        l
        for l in lines[about_idx + 1 : obj_idx]
        if re.sub(r"[^a-z0-9]", "", l.lower())
        not in {
            re.sub(r"[^a-z0-9]", "", (page.title or "").lower()),
            re.sub(r"[^a-z0-9]", "", (page.scheme or "").lower()),
        }
    ]
    about_text = " ".join(about_lines).strip(" ;")
    # The scheme pages repeat the AMC-level AUM inside the about paragraph; drop
    # that clause so the scheme AUM fact is not contradicted.
    about_text = re.sub(
        r"The fund currently has an Asset Under Management\(AUM\) of [^.]*? and the Latest NAV",
        "The latest NAV",
        about_text,
        flags=re.I,
    )
    # Every scheme page carries the *fund house* incorporation sentence
    # ("... made available to investors on 10 Dec 1999"), which is not this
    # scheme's launch date. Remove it rather than publish a wrong fact.
    about_text = re.sub(r"[^.]*?Scheme launched by HDFC Mutual Fund\.", "", about_text, flags=re.I)
    about_text = re.sub(
        r"This scheme was made available to investors on \d{1,2} [A-Za-z]{3,9} \d{4}\.",
        "",
        about_text,
        flags=re.I,
    )
    about_text = " ".join(about_text.split())
    objective_text = " ".join(lines[obj_idx + 1 : bench_idx]).strip(" ;")
    benchmark = lines[bench_idx + 1] if bench_idx + 1 < len(lines) else ""

    # Fund house block: keep only stable, factual fields.
    house_lines: list[str] = []
    if params_idx >= 0 and exit_idx > params_idx:
        keep_labels = {"fund house", "rank (total assets)", "total aum", "date of incorporation", "launch date", "website"}
        block = lines[params_idx:exit_idx]
        for i, line in enumerate(block):
            low = line.lower()
            if any(low.startswith(k) for k in keep_labels) and i + 1 < len(block):
                house_lines.append(f"{line}: {block[i + 1]}")
            elif low.startswith("fund house") and i + 1 < len(block):
                house_lines.append(f"Fund house: {block[i + 1]}")

    exit_lines = []
    if exit_idx >= 0:
        stops = [i for i in (compare_idx, mgmt_idx, about_idx, tax_idx) if i > exit_idx]
        end = min(stops) if stops else len(lines)
        exit_lines = lines[exit_idx:end]

    # De-duplicate the exit-load sentence (it appears in the glossary block too)
    # and drop bare section labels.
    exit_seen: set[str] = set()
    cleaned_exit: list[str] = []
    for line in exit_lines:
        key = line.lower().rstrip(":")
        if key in {"exit load, stamp duty and tax", "exit load", "stamp duty"}:
            continue
        if key in exit_seen:
            continue
        exit_seen.add(key)
        cleaned_exit.append(line)
    exit_lines = cleaned_exit

    sections: list[dict[str, Any]] = []
    order = 0

    snapshot = []
    name = page.scheme or page.title
    if page.category:
        snapshot.append(f"{name} is a mutual fund scheme in the {page.category} category from HDFC Mutual Fund.")
    for label, value in header.items():
        if label == "NAV":
            snapshot.append(f"NAV as of {value}.")
        elif label == "NAV value":
            snapshot.append(f"Latest NAV: {value}.")
        else:
            snapshot.append(f"{label}: {value}.")
    if risk:
        snapshot.append(f"{name} is rated {risk.replace(' Risk', '')} risk on the riskometer.")
    if lock:
        snapshot.append(lock.replace("•", " ").strip() + ".")
    if about_text:
        snapshot.append(about_text)
    sections.append(_section("Scheme snapshot", " ".join(snapshot), order := order + 1))

    if objective_text:
        sections.append(_section("Investment objective", objective_text, order := order + 1))
    if benchmark:
        sections.append(_section("Fund benchmark", f"Fund benchmark: {benchmark}.", order := order + 1))
    if house_lines:
        sections.append(_section("Fund house", " ".join(house_lines), order := order + 1))
    if exit_lines:
        sections.append(_section("Exit load", " ".join(exit_lines), order := order + 1))

    facts = _scheme_facts(lines, header, risk, lock, benchmark, about_text, page)
    return sections, facts


def _scheme_facts(
    lines: list[str],
    header: dict[str, str],
    risk: str | None,
    lock: str | None,
    benchmark: str,
    about_text: str,
    page: SourcePage,
) -> dict[str, Any]:
    joined = " ".join(lines)
    facts: dict[str, Any] = {"category": page.category, "scheme": page.scheme}

    def put(key: str, value: str | None, section: str, confidence: float = 0.9) -> None:
        if value:
            facts[key] = {"value": value.strip(), "section": section, "confidence": confidence}

    put("expense_ratio_direct", header.get("Expense ratio"), "Scheme snapshot", 0.95)
    put("min_sip", header.get("Minimum SIP"), "Scheme snapshot", 0.95)
    put("aum", header.get("Fund size (AUM)"), "Scheme snapshot", 0.9)
    put("nav", header.get("NAV value"), "Scheme snapshot", 0.9)
    put("rating", header.get("Rating"), "Scheme snapshot", 0.8)

    if risk:
        put("riskometer", re.sub(r"\s*risk$", "", risk, flags=re.I), "Scheme snapshot", 0.95)
    if lock:
        match = LOCKIN_RE.search(lock)
        put("lock_in", f"{match.group(1)} years" if match else lock, "Scheme snapshot", 0.95)
    if benchmark:
        put("benchmark", benchmark, "Fund benchmark", 0.95)

    # Exit load: prefer the concrete scheme sentence, then an explicit "Nil".
    # The history table repeats the sentence under older dates, so stop before
    # the next row's date ("16 Feb 2015") instead of swallowing it.
    exit_match = re.search(
        r"Exit load of ([^.]+?)(?=\.\s|\.$| Stamp duty| Tax implication| Exit load| \d{1,2} [A-Za-z]{3,9} \d{4}|$)",
        joined,
        re.I,
    )
    if exit_match:
        value = re.sub(r"\s+\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}\b.*$", "", exit_match.group(1)).strip()
        put("exit_load", value, "Exit load", 0.9)
    else:
        nil_match = re.search(r"exit load\s*:?\s*(nil|no exit load)\b", joined, re.I)
        if nil_match:
            put("exit_load", "Nil", "Exit load", 0.8)

    # Stamp duty is printed with the exit-load block on every scheme page.
    stamp = re.search(r"Stamp duty on investment:\s*([0-9.]+%)", joined, re.I)
    if stamp:
        put("stamp_duty", stamp.group(1), "Exit load", 0.85)

    # Minimum lumpsum from the About paragraph.
    lump = re.search(r"Minimum Lumpsum Investment is (?:set to )?(₹[\d,]+)", about_text, re.I)
    if lump:
        put("min_lumpsum", lump.group(1), "Scheme snapshot", 0.9)

    manager = re.search(r"([A-Z][A-Za-z.\-]+(?: [A-Z][A-Za-z.\-]+)*) is the Current Fund Manager", about_text)
    if manager:
        put("fund_manager", manager.group(1), "Scheme snapshot", 0.9)

    # No launch_date for schemes: the date on every page is the AMC's
    # incorporation date, not the scheme's own launch date.

    if page.category == "ELSS" and "lock_in" not in facts:
        put("lock_in", "3 years", "Scheme snapshot", 0.8)

    return facts


# --------------------------------------------------------------------------
# AMC page
# --------------------------------------------------------------------------
def _extract_amc(lines: list[str], page: SourcePage) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    list_idx = _find(lines, "List of HDFC Mutual Fund")
    key_idx = _find(lines, "Key information")
    if key_idx < 0:
        key_idx = _find(lines, "about HDFC Mutual Fund")

    overview_end = list_idx if list_idx > 0 else (key_idx if key_idx > 0 else min(40, len(lines)))
    overview = lines[:overview_end]

    # Header: name + three summary facts, then the descriptive paragraphs.
    summary: list[str] = [overview[0]] if overview else []
    idx = 1
    while idx < len(overview):
        label = overview[idx]
        if label in {"AUM", "No of Schemes", "AMC Age"} and idx + 1 < len(overview):
            summary.append(f"{label}: {overview[idx + 1]}")
            idx += 2
            continue
        break
    paragraphs = overview[idx:]
    sections: list[dict[str, Any]] = []
    order = 0
    sections.append(_section("AMC overview", " ".join(summary + paragraphs), order := order + 1))

    if key_idx > 0:
        block: list[str] = []
        stop = _find(lines, "Why invest with", key_idx)
        end = stop if stop > key_idx else min(key_idx + 60, len(lines))
        chunk = lines[key_idx:end]
        skip_prefixes = ("address", "phone", "e-mail", "email", "custodian", "registrar")

        i = 0
        while i < len(chunk):
            line = chunk[i]
            low = line.lower()
            if low == "key information" or (low.startswith("about ") and len(low) < 40):
                i += 1
                continue
            if any(low.startswith(p) for p in skip_prefixes):
                i += 2
                continue
            if len(line) <= 80 and not line.endswith(".") and i + 1 < len(chunk):
                block.append(f"{line}: {chunk[i + 1]}")
                i += 2
            else:
                block.append(line)
                i += 1
        sections.append(_section("Key information", " ".join(dict.fromkeys(block)), order := order + 1))

    aum = _next_value(lines, "AUM")
    schemes = _next_value(lines, "No of Schemes")
    age = _next_value(lines, "AMC Age")
    facts: dict[str, Any] = {}
    if aum:
        facts["amc_aum"] = {"value": aum, "section": "AMC overview", "confidence": 0.9}
    if schemes:
        facts["amc_scheme_count"] = {"value": schemes, "section": "AMC overview", "confidence": 0.9}
    if age:
        facts["amc_age"] = {"value": age, "section": "AMC overview", "confidence": 0.85}
    return sections, facts


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def extract_document(html: str, page: SourcePage, fetched_at: str | None = None) -> dict[str, Any]:
    soup = _soup(html)
    root = soup.select_one(".layout-main") or soup.body or soup
    lines = _clean_lines(root)
    if len(lines) < 10:
        raise ValueError(f"{page.id}: thin content after extraction")

    if page.doc_type == "amc":
        sections, facts = _extract_amc(lines, page)
    else:
        sections, facts = _extract_scheme(lines, page)

    sections = [s for s in sections if s["text"].strip()]
    body = "\n".join(s["text"] for s in sections)

    warnings: list[str] = []
    if len(body) < 400:
        warnings.append("thin_content")
    if not facts:
        warnings.append("no_facts_extracted")

    return {
        "source_id": page.id,
        "url": page.url,
        "title": page.title,
        "doc_type": page.doc_type,
        "scheme": page.scheme,
        "category": page.category,
        "fetched_at": fetched_at or iso_now(),
        "content_hash": sha256_text(body),
        "extractor": "bs4+layout-main/v1",
        "sections": sections,
        "facts": facts,
        "warnings": warnings,
    }


def legacy_timestamp(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)

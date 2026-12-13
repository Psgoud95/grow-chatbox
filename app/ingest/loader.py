"""Stage 1 — Loading. Fetches only the five whitelisted pages, or reads snapshots.

Usage:
    python -m app.ingest.loader --refresh
    python -m app.ingest.loader --offline
    python -m app.ingest.loader --offline --only hdfc_mid_cap_direct
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.utils import iso_now, read_json, sha256_text, write_json
from app.ingest.extractor import extract_document
from app.ingest.manifest import Manifest, SourcePage, is_allowed, load_manifest


def _raw_path(source_id: str) -> Path:
    return get_settings().raw_dir / f"{source_id}.html"


def _meta_path(source_id: str) -> Path:
    return get_settings().raw_dir / f"{source_id}.meta.json"


def fetch_html(page: SourcePage) -> str:
    settings = get_settings()
    if not is_allowed(page.url):
        raise ValueError(f"refusing to fetch non-whitelisted url: {page.url}")

    headers = {
        "User-Agent": settings.fetch_user_agent,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-IN,en;q=0.9",
    }
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=settings.fetch_timeout_s, follow_redirects=True) as client:
                response = client.get(page.url, headers=headers)
            if not is_allowed(str(response.url)):
                raise ValueError(f"redirected outside the corpus: {response.url}")
            response.raise_for_status()
            return response.text
        except Exception as exc:  # noqa: BLE001 - retried below
            last_error = exc
            time.sleep(0.5 * (2**attempt))
    raise RuntimeError(f"failed to fetch {page.url}: {last_error}") from last_error


def load_one(page: SourcePage, *, refresh: bool) -> dict[str, Any]:
    settings = get_settings()
    raw = _raw_path(page.id)
    meta = read_json(_meta_path(page.id)) if _meta_path(page.id).exists() else {}

    if refresh:
        html = fetch_html(page)
        fetched_at = iso_now()
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(html, encoding="utf-8")
        write_json(_meta_path(page.id), {"source_id": page.id, "url": page.url, "fetched_at": fetched_at, "status": 200})
    else:
        if not raw.exists():
            raise FileNotFoundError(f"no snapshot for {page.id}; run with --refresh once")
        html = raw.read_text(encoding="utf-8")
        fetched_at = meta.get("fetched_at") or iso_now()

    doc = extract_document(html, page, fetched_at=fetched_at)
    doc["html_hash"] = sha256_text(html)
    write_json(settings.processed_dir / f"{page.id}.json", doc)
    return doc


def run(*, refresh: bool, only: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    settings.ensure_dirs()
    manifest: Manifest = load_manifest()
    started = iso_now()
    results: list[dict[str, Any]] = []

    for page in manifest.pages:
        if only and page.id != only:
            continue
        record: dict[str, Any] = {"source_id": page.id, "url": page.url, "ok": False}
        try:
            doc = load_one(page, refresh=refresh)
            record.update(
                {
                    "ok": True,
                    "sections": len(doc["sections"]),
                    "chars": sum(len(s["text"]) for s in doc["sections"]),
                    "facts": len(doc["facts"]),
                    "warnings": doc["warnings"],
                    "fetched_at": doc["fetched_at"],
                }
            )
        except Exception as exc:  # noqa: BLE001 - one page must not break the build
            record["error"] = str(exc)
        results.append(record)
        time.sleep(0.2)

    report = {
        "corpus_version": manifest.corpus_version,
        "started_at": started,
        "finished_at": iso_now(),
        "mode": "refresh" if refresh else "offline",
        "pages": results,
        "ok": sum(1 for r in results if r["ok"]),
        "failed": sum(1 for r in results if not r["ok"]),
    }
    write_json(settings.index_dir / "load_report.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the whitelisted corpus.")
    parser.add_argument("--refresh", action="store_true", help="fetch the five pages (otherwise use snapshots)")
    parser.add_argument("--offline", action="store_true", help="explicit offline mode")
    parser.add_argument("--only", default=None, help="restrict to one source id")
    args = parser.parse_args()

    report = run(refresh=args.refresh and not args.offline, only=args.only)
    for page in report["pages"]:
        status = "OK " if page["ok"] else "ERR"
        detail = (
            f"{page['sections']:2d} sections, {page['chars']:5d} chars, {page['facts']} facts"
            if page["ok"]
            else page.get("error", "")
        )
        print(f"[{status}] {page['source_id']:24s} {detail}")
    print(f"\n{report['ok']}/{len(report['pages'])} pages loaded ({report['mode']})")


if __name__ == "__main__":
    main()

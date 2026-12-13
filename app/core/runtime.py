"""Serverless filesystem staging.

Vercel runs the bundle read-only and only ``/tmp`` is writable. Chroma needs a
writable directory, so the prebuilt index is copied to ``/tmp`` once per
instance, and rebuilt from ``chunks.jsonl`` if the bundle has no index at all
(for a deploy made straight from Git, where ``Data/chroma`` is not committed).
"""

from __future__ import annotations

import os
import shutil

from app.core.config import ROOT, get_settings


def is_serverless() -> bool:
    return bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))


def prepare_filesystem() -> dict[str, str]:
    """Stage writable state. Never raises: startup failures surface via /api/health."""
    report: dict[str, str] = {}
    if not is_serverless():
        return report

    settings = get_settings()
    target = settings.chroma_path
    bundled = ROOT / "Data" / "chroma"

    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        report["chroma"] = f"unwritable: {exc}"
        return report

    if (target / "chroma.sqlite3").exists():
        report["chroma"] = "ready"
        return report

    if bundled.resolve() != target.resolve() and (bundled / "chroma.sqlite3").exists():
        try:
            shutil.copytree(bundled, target, dirs_exist_ok=True)
            report["chroma"] = "copied"
        except Exception as exc:  # noqa: BLE001 - fall back to a rebuild
            report["chroma"] = f"copy failed: {exc}"

    if not (target / "chroma.sqlite3").exists():
        try:
            from app.ingest.indexer import build_index

            payload = build_index(force=True)
            report["chroma"] = f"rebuilt:{payload.get('indexed')}"
        except Exception as exc:  # noqa: BLE001 - reported through health
            report["chroma"] = f"build failed: {exc}"

    return report

"""Corpus manifest: the single allow-list of pages the app may ever read."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import yaml

from app.core.config import get_settings


@dataclass(frozen=True)
class SourcePage:
    id: str
    title: str
    url: str
    doc_type: str
    scheme: str | None = None
    category: str | None = None
    aliases: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Manifest:
    corpus_version: str
    amc: str
    pages: tuple[SourcePage, ...]

    def by_id(self, source_id: str) -> SourcePage | None:
        return next((p for p in self.pages if p.id == source_id), None)

    def scheme_pages(self) -> tuple[SourcePage, ...]:
        return tuple(p for p in self.pages if p.doc_type == "scheme")

    def alias_map(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for page in self.pages:
            for alias in page.aliases:
                mapping[_norm_alias(alias)] = page.id
        return mapping


def _norm_alias(alias: str) -> str:
    return " ".join(alias.lower().replace("&", "and").split())


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower() or "https", parts.netloc.lower(), path, "", ""))


def load_manifest(path: Path | None = None) -> Manifest:
    settings = get_settings()
    path = path or settings.sources_path
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    pages = tuple(
        SourcePage(
            id=str(item["id"]),
            title=str(item["title"]),
            url=str(item["url"]),
            doc_type=str(item.get("doc_type", "scheme")),
            scheme=item.get("scheme"),
            category=item.get("category"),
            aliases=tuple(item.get("aliases") or ()),
        )
        for item in raw["pages"]
    )

    ids = [p.id for p in pages]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate source ids in manifest")
    urls = [normalize_url(p.url) for p in pages]
    if len(urls) != len(set(urls)):
        raise ValueError("duplicate source urls in manifest")
    for page in pages:
        if not page.url.startswith("https://groww.in/mutual-funds/"):
            raise ValueError(f"source outside the allowed groww mutual-funds scope: {page.url}")

    return Manifest(
        corpus_version=str(raw["corpus_version"]),
        amc=str(raw["amc"]),
        pages=pages,
    )


def is_allowed(url: str, manifest: Manifest | None = None) -> bool:
    manifest = manifest or load_manifest()
    candidate = normalize_url(url)
    return any(normalize_url(page.url) == candidate for page in manifest.pages)


def resolve_scheme(query: str, manifest: Manifest | None = None) -> tuple[str | None, str]:
    """Return (source_id, matched_alias) for a query mentioning a scheme."""
    manifest = manifest or load_manifest()
    lowered = " ".join(query.lower().replace("&", "and").split())

    # Longest alias first so "hdfc elss tax saver fund" beats "hdfc elss".
    aliases = sorted(manifest.alias_map().items(), key=lambda kv: len(kv[0]), reverse=True)
    for alias, source_id in aliases:
        if alias and alias in lowered:
            return source_id, alias
    return None, ""


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the corpus manifest.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    manifest = load_manifest()
    print(f"corpus_version: {manifest.corpus_version}")
    print(f"amc: {manifest.amc}")
    print(f"pages: {len(manifest.pages)} ({len(manifest.scheme_pages())} schemes)")
    for page in manifest.pages:
        print(f"  - {page.id:24s} {page.doc_type:7s} {page.scheme or '-':32s} {page.url}")
    print(f"aliases: {len(manifest.alias_map())}")
    if args.check:
        probe = "https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth"
        assert not is_allowed(probe), "allow-list should reject unknown pages"
        assert resolve_scheme("exit load on hdfc equity fund")[0] == "hdfc_flexi_cap_direct"
        print("allow-list + alias checks: OK")


if __name__ == "__main__":
    main()

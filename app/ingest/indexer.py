"""Stage 3 — Embedding + index build (ChromaDB, all-MiniLM-L6-v2 via ONNX)."""

from __future__ import annotations

import argparse
import json
from typing import Any

from app.core.chroma_compat import ensure_chroma_importable

ensure_chroma_importable()

import chromadb
from chromadb.utils import embedding_functions

from app.core.config import get_settings
from app.core.utils import iso_now, read_json, read_jsonl, write_json
from app.ingest.manifest import load_manifest


def get_embedding_function():
    """Chroma's ONNX port of sentence-transformers/all-MiniLM-L6-v2 (384-d)."""
    import os
    from pathlib import Path

    model_cls = embedding_functions.ONNXMiniLM_L6_V2
    # Serverless bundles are read-only, so the model cache must live in /tmp.
    if os.environ.get("VERCEL"):
        cache = Path(os.environ.get("CHROMA_MODEL_DIR", "/tmp/chroma-models"))
        model_cls.DOWNLOAD_PATH = cache / model_cls.MODEL_NAME
    return model_cls(preferred_providers=["CPUExecutionProvider"])


def get_client() -> chromadb.PersistentClient:
    settings = get_settings()
    settings.chroma_path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(settings.chroma_path))


def get_collection(create: bool = True):
    settings = get_settings()
    client = get_client()
    return client.get_or_create_collection(
        name=settings.collection_name,
        embedding_function=get_embedding_function(),
        metadata={"hnsw:space": "cosine"},
    )


def build_index(force: bool = False) -> dict[str, Any]:
    settings = get_settings()
    manifest = load_manifest()
    chunks = read_jsonl(settings.index_dir / "chunks.jsonl")
    if not chunks:
        raise SystemExit("no chunks found; run `python -m app.ingest.chunker` first")

    client = get_client()
    if force:
        try:
            client.delete_collection(settings.collection_name)
        except Exception:  # noqa: BLE001 - collection may not exist yet
            pass

    collection = client.get_or_create_collection(
        name=settings.collection_name,
        embedding_function=get_embedding_function(),
        metadata={"hnsw:space": "cosine"},
    )

    existing = collection.get(include=["metadatas"])
    existing_hashes = {
        cid: (meta or {}).get("content_hash") for cid, meta in zip(existing["ids"], existing["metadatas"])
    }

    to_upsert: list[dict[str, Any]] = []
    unchanged = 0
    for chunk in chunks:
        if not force and existing_hashes.get(chunk["chunk_id"]) == chunk["content_hash"]:
            unchanged += 1
            continue
        to_upsert.append(chunk)

    if to_upsert:
        collection.upsert(
            ids=[c["chunk_id"] for c in to_upsert],
            documents=[c["document"] for c in to_upsert],
            metadatas=[
                {
                    "source_id": c["source_id"],
                    "url": c["url"],
                    "title": c["title"],
                    "scheme": c["scheme"] or "",
                    "category": c["category"] or "",
                    "doc_type": c["doc_type"],
                    "section": c["section"],
                    "fact_type": c["fact_type"] or "",
                    "fetched_at": c["fetched_at"],
                    "content_hash": c["content_hash"],
                    "token_count": int(c["token_count"]),
                    "corpus_version": c["corpus_version"],
                    "is_fact_atom": bool(c["is_fact_atom"]),
                }
                for c in to_upsert
            ],
        )

    valid_ids = {c["chunk_id"] for c in chunks}
    stale = [cid for cid in existing["ids"] if cid not in valid_ids]
    if stale:
        collection.delete(ids=stale)

    count = collection.count()
    manifest_payload = {
        "embedding_model": settings.embedding_model,
        "embedding_dim": 384,
        "collection": settings.collection_name,
        "corpus_version": manifest.corpus_version,
        "chunks": len(chunks),
        "indexed": count,
        "upserted": len(to_upsert),
        "unchanged": unchanged,
        "pruned": len(stale),
        "built_at": iso_now(),
    }
    try:
        write_json(settings.index_dir / "index_manifest.json", manifest_payload)
    except OSError:
        # Read-only bundle (serverless cold-start rebuild): the payload is still returned.
        pass
    return manifest_payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed chunks into ChromaDB.")
    parser.add_argument("--force", action="store_true", help="drop and rebuild the collection")
    args = parser.parse_args()
    payload = build_index(force=args.force)
    print(json.dumps(payload, indent=2))
    if payload["indexed"] != payload["chunks"]:
        raise SystemExit("index count mismatch")


if __name__ == "__main__":
    main()

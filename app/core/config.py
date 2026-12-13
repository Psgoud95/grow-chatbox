"""Application settings. One place for every tunable named in architecture.md §14."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Groww MF FAQ"
    debug: bool = False
    offline: bool = False

    # Comma-separated browser origins allowed to call the API. Same-origin
    # deployments (FastAPI serving web/dist) need no entry here.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # LLM
    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_timeout_s: float = 30.0
    allow_extractive_fallback: bool = True

    # Embeddings / index
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chroma_dir: str = "Data/chroma"
    collection_name: str = "groww_hdfc_faq"

    # Corpus
    corpus_dir: str = "Data"
    sources_file: str = "config/sources.yaml"
    guardrails_file: str = "config/guardrails.yaml"
    chunk_target_tokens: int = 200
    chunk_max_tokens: int = 240
    chunk_overlap_tokens: int = 30
    chunk_min_tokens: int = 40

    # Retrieval
    top_k_dense: int = 12
    top_k_lexical: int = 12
    top_k_final: int = 4
    min_similarity: float = 0.42
    rrf_k: int = 60
    mmr_lambda: float = 0.7

    # Answer rules
    max_answer_sentences: int = 3
    max_message_chars: int = 500
    context_token_budget: int = 1600
    max_output_tokens: int = 220

    # Sessions
    session_ttl_minutes: int = 30
    rate_limit_requests: int = 20
    rate_limit_window_seconds: int = 300

    # Fetching
    fetch_user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36 MF-FAQ-Demo/1.0"
    )
    fetch_timeout_s: float = 30.0

    # ---- derived paths -------------------------------------------------
    @property
    def root(self) -> Path:
        return ROOT

    @property
    def data_dir(self) -> Path:
        return ROOT / self.corpus_dir

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def eval_dir(self) -> Path:
        return self.data_dir / "eval"

    @property
    def chroma_path(self) -> Path:
        return ROOT / self.chroma_dir

    @property
    def sources_path(self) -> Path:
        return ROOT / self.sources_file

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def guardrails_path(self) -> Path:
        return ROOT / self.guardrails_file

    @property
    def web_dist(self) -> Path:
        return ROOT / "web" / "dist"

    def ensure_dirs(self) -> None:
        for p in (self.raw_dir, self.processed_dir, self.index_dir, self.eval_dir, self.chroma_path):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()

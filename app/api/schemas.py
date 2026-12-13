"""Typed request/response contracts."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    session_id: str | None = None
    stream: bool = True


class Citation(BaseModel):
    title: str
    url: str
    section: str | None = None
    fetched_at: str | None = None
    source_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    citation: Citation | None = None
    last_updated: str | None = None
    confidence: float = 0.0
    mode: str = "extractive"
    verdict: str = "answered"
    session_id: str
    meta: dict | None = None


class ErrorBody(BaseModel):
    code: str
    message: str
    retry_after: int | None = None

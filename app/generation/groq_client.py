"""Groq chat client (OpenAI-compatible). Optional: the app degrades to a grounded
extractive composer when no key is configured."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import UpstreamError
from app.core.logging import get_logger

logger = get_logger(__name__)
THINK = re.compile(r"<\|[^|>]*\|>", re.S)


class GroqClient:
    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def available(self) -> bool:
        return bool(self.settings.groq_api_key.strip())

    def complete_json(self, messages: list[dict[str, str]], max_tokens: int | None = None) -> dict[str, Any]:
        if not self.available:
            raise UpstreamError("GROQ_API_KEY is not configured")

        settings = self.settings
        payload = {
            "model": settings.groq_model,
            "messages": messages,
            "temperature": 0.1,
            "top_p": 0.9,
            "max_tokens": max_tokens or settings.max_output_tokens,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        headers = {
            "Authorization": f"Bearer {settings.groq_api_key}",
            "Content-Type": "application/json",
        }

        last_error: Exception | None = None
        for attempt in range(2):
            try:
                with httpx.Client(timeout=settings.groq_timeout_s) as client:
                    response = client.post(
                        f"{settings.groq_base_url.rstrip('/')}/chat/completions",
                        headers=headers,
                        json=payload,
                    )
                if response.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(0.8)
                    continue
                if response.status_code >= 400:
                    raise UpstreamError(f"Groq returned {response.status_code}: {response.text[:200]}")
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                return _parse_json(content)
            except UpstreamError:
                raise
            except Exception as exc:  # noqa: BLE001 - retried or wrapped
                last_error = exc
                if attempt == 0:
                    time.sleep(0.8)
                    continue
        raise UpstreamError(f"Groq request failed: {last_error}")


def _parse_json(content: str) -> dict[str, Any]:
    content = THINK.sub("", content).strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.M).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.S)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass
    raise UpstreamError("model did not return valid JSON")

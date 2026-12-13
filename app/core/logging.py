"""JSON-lines logging with trace ids and PII-safe helpers."""

from __future__ import annotations

import json
import logging
import sys
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterator

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="-")
_LOG_PATH: Path | None = None


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
            "level": record.levelname,
            "logger": record.name,
            "trace_id": trace_id_var.get(),
            "msg": record.getMessage(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(extra)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO", log_file: Path | None = None) -> None:
    global _LOG_PATH
    root = logging.getLogger()
    root.setLevel(level.upper())
    for handler in list(root.handlers):
        root.removeHandler(handler)

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(JsonFormatter())
    root.addHandler(stream)

    if log_file is not None:
        # A read-only bundle (serverless) keeps the stdout handler only.
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
        except OSError as exc:
            root.warning("file logging disabled: %s", exc)
        else:
            file_handler.setFormatter(JsonFormatter())
            root.addHandler(file_handler)
            _LOG_PATH = log_file

    logging.getLogger("httpx").setLevel("WARNING")
    logging.getLogger("chromadb").setLevel("WARNING")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def log_event(logger: logging.Logger, msg: str, **fields: Any) -> None:
    logger.info(msg, extra={"extra_fields": fields})


@contextmanager
def timed(stage: str, sink: dict[str, float]) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        sink[stage] = round((time.perf_counter() - start) * 1000, 2)


def safe_preview(text: str, limit: int = 80) -> str:
    """Questions are not logged verbatim; this is for debug output only."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"

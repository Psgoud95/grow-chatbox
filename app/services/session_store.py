"""In-memory sessions + rate limiting. No chat content is persisted."""

from __future__ import annotations

import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from threading import Lock


@dataclass
class SessionState:
    session_id: str
    last_scheme: str | None = None
    last_fact_types: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    requests: deque[float] = field(default_factory=deque)


class SessionStore:
    def __init__(self, ttl_minutes: int = 30, max_sessions: int = 2000) -> None:
        self.ttl = ttl_minutes * 60
        self.max_sessions = max_sessions
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()

    def get(self, session_id: str | None) -> SessionState:
        with self._lock:
            self._evict()
            if session_id and session_id in self._sessions:
                state = self._sessions[session_id]
                state.last_seen = time.time()
                return state
            new_id = session_id or str(uuid.uuid4())
            state = SessionState(session_id=new_id)
            self._sessions[new_id] = state
            return state

    def reset(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def check_rate_limit(self, state: SessionState, limit: int, window_seconds: int) -> bool:
        now = time.time()
        with self._lock:
            while state.requests and now - state.requests[0] > window_seconds:
                state.requests.popleft()
            if len(state.requests) >= limit:
                return False
            state.requests.append(now)
            return True

    def _evict(self) -> None:
        if len(self._sessions) <= self.max_sessions:
            return
        now = time.time()
        stale = [sid for sid, s in self._sessions.items() if now - s.last_seen > self.ttl]
        for sid in stale:
            self._sessions.pop(sid, None)

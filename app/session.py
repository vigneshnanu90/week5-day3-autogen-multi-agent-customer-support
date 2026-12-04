"""Conversation state. In-memory for the demo; back it with Redis/Postgres in production
(same interface). Sessions are bound to the authenticated customer."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol


@dataclass
class PendingAction:
    """A staged write (cancel, reschedule, redeem ...) waiting for the customer's explicit confirmation."""

    pending_action_id: str
    kind: str
    params: dict[str, Any]
    summary: str
    agent_id: str
    created_at: datetime
    expires_at: datetime


@dataclass
class Turn:
    role: str  # "customer" | "assistant"
    text: str
    agent: str | None = None


@dataclass
class SessionState:
    session_id: str
    customer_id: str
    history: list[Turn] = field(default_factory=list)
    unresolved_turns: int = 0
    escalated: bool = False
    handoff_ticket_id: str | None = None
    pending_actions: dict[str, PendingAction] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def recent_transcript(self, turns: int) -> str:
        """Customer-visible text only (never tool output) for agent context."""
        lines = [f"{t.role}: {t.text}" for t in self.history[-turns:]]
        return "\n".join(lines) if lines else "(no earlier messages)"

    def stage(self, kind: str, params: dict[str, Any], summary: str, agent_id: str, ttl_minutes: int = 15) -> PendingAction:
        now = datetime.now()
        pa = PendingAction(
            pending_action_id=f"PA-{uuid.uuid4().hex[:10].upper()}", kind=kind, params=params, summary=summary,
            agent_id=agent_id, created_at=now, expires_at=now + timedelta(minutes=ttl_minutes),
        )
        self.pending_actions[pa.pending_action_id] = pa
        return pa

    def pop_pending(self, pending_action_id: str) -> PendingAction | None:
        pa = self.pending_actions.pop(pending_action_id, None)
        if pa and pa.expires_at < datetime.now():
            return None
        return pa


class SessionStore(Protocol):
    async def get_or_create(self, session_id: str | None, customer_id: str) -> SessionState: ...


class InMemorySessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}

    async def get_or_create(self, session_id: str | None, customer_id: str) -> SessionState:
        s = self._sessions.get(session_id or "")
        # A session id belonging to another customer is never reused (no cross-account state).
        if s is None or s.customer_id != customer_id:
            s = SessionState(session_id=f"S-{uuid.uuid4().hex}", customer_id=customer_id)
            self._sessions[s.session_id] = s
        return s

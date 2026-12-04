"""Contracts between the orchestrator, sub-agents and the composer."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.api import ActionType


class ToolFact(BaseModel):
    """One tool output recorded in the per-turn fact ledger (provenance for grounding)."""

    fact_id: str
    tool: str
    agent: str
    args: dict[str, Any]
    ok: bool
    data: Any
    source: str
    fetched_at: datetime


class AgentSuggestedAction(BaseModel):
    """LLM-facing suggestion (strict-schema friendly). Converted to api.SuggestedAction after validation."""

    label: str
    action: ActionType
    order_id: str | None
    sku: str | None
    text: str | None


class SubAgentResult(BaseModel):
    """Structured output of every sub-agent."""

    draft: str = Field(
        description="Customer-facing answer for your part only. Plain prose, at most 4 sentences. Only facts returned by your tools."
    )
    resolved: bool = Field(description="True if the customer's request in your domain is fully answered or done.")
    needs_handoff: bool = Field(description="True if a human must take over (threat, legal, safety, fraud, or you cannot help).")
    handoff_reason: str | None = Field(description="Short internal reason when needs_handoff is true, else null.")
    outcome_positive: bool = Field(description="True if the outcome is good news for the customer (approved, on time, valid).")
    suggested_actions: list[AgentSuggestedAction] = Field(description="0-3 helpful next-step buttons.")


class SubAgentRun(BaseModel):
    """Orchestrator-side record of one sub-agent execution."""

    agent_id: str
    label: str
    result: SubAgentResult | None
    error: str | None = None
    fact_ids: list[str] = Field(default_factory=list)


class ComposedReply(BaseModel):
    """Structured output of the composer (manager in merge mode)."""

    reply: str = Field(description="One cohesive, concise, polite customer reply. No JSON, no internal names.")

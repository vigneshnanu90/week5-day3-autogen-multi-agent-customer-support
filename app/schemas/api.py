"""Payload contract between the FastAPI service and the Next.js frontend."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AvatarMood(str, Enum):
    NEUTRAL = "neutral"
    HAPPY = "happy"
    EMPATHETIC = "empathetic"
    APOLOGETIC = "apologetic"
    THINKING = "thinking"
    CONCERNED = "concerned"


class ActionType(str, Enum):
    """Allow-listed buttons the frontend knows how to render/handle."""

    CONFIRM = "confirm"  # executes a server-side pending action (payload.pending_action_id)
    DECLINE = "decline"  # discards a pending action
    TRACK_ORDER = "track_order"
    VIEW_ORDER = "view_order"
    START_RETURN = "start_return"
    DOWNLOAD_INVOICE = "download_invoice"
    VIEW_PRODUCT = "view_product"
    APPLY_COUPON = "apply_coupon"
    RESET_PASSWORD = "reset_password"
    TALK_TO_HUMAN = "talk_to_human"
    QUICK_REPLY = "quick_reply"  # sends payload.text as the next customer message


class SuggestedAction(BaseModel):
    label: str = Field(max_length=60)
    action: ActionType
    payload: dict[str, Any] = Field(default_factory=dict)


class ActiveAgent(BaseModel):
    id: str
    label: str


class HandoffInfo(BaseModel):
    ticket_id: str
    queue: str
    eta_minutes: int


class ChatRequest(BaseModel):
    session_id: str | None = Field(default=None, description="Omit on the first turn; echo back afterwards.")
    message: str = Field(default="", max_length=4000)
    action: SuggestedAction | None = Field(
        default=None, description="Set when the customer clicks a suggested action instead of typing."
    )


class ChatResponse(BaseModel):
    reply: str
    active_agent: ActiveAgent
    contributing_agents: list[str] = Field(default_factory=list)
    avatar_mood: AvatarMood
    suggested_actions: list[SuggestedAction] = Field(default_factory=list)
    escalated: bool = False
    handoff: HandoffInfo | None = None
    session_id: str
    turn_id: str

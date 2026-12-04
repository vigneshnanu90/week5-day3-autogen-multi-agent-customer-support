from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class HandoffReason(str, Enum):
    THREAT = "threat"
    LEGAL = "legal"
    CHARGEBACK = "chargeback"
    SAFETY = "safety"
    REPEAT_UNRESOLVED = "repeat_unresolved"
    VIP_HIGH_VALUE = "vip_high_value"
    CHURN_RISK = "churn_risk"
    CUSTOMER_REQUESTED = "customer_requested"
    FRAUD = "fraud"
    AGENT_UNABLE = "agent_unable"
    GROUNDING_FAILURE = "grounding_failure"
    SYSTEM_ERROR = "system_error"


class Priority(str, Enum):
    P1 = "P1"  # immediate (threat, safety, legal)
    P2 = "P2"  # same hour (VIP, chargeback, repeat)
    P3 = "P3"  # standard


REASON_PRIORITY: dict[HandoffReason, Priority] = {
    HandoffReason.THREAT: Priority.P1,
    HandoffReason.SAFETY: Priority.P1,
    HandoffReason.LEGAL: Priority.P1,
    HandoffReason.CHARGEBACK: Priority.P2,
    HandoffReason.VIP_HIGH_VALUE: Priority.P2,
    HandoffReason.REPEAT_UNRESOLVED: Priority.P2,
    HandoffReason.FRAUD: Priority.P2,
    HandoffReason.CHURN_RISK: Priority.P3,
    HandoffReason.CUSTOMER_REQUESTED: Priority.P3,
    HandoffReason.AGENT_UNABLE: Priority.P3,
    HandoffReason.GROUNDING_FAILURE: Priority.P3,
    HandoffReason.SYSTEM_ERROR: Priority.P3,
}

PRIORITY_ETA_MINUTES: dict[Priority, int] = {Priority.P1: 5, Priority.P2: 15, Priority.P3: 60}


class HandoffTicket(BaseModel):
    ticket_id: str
    customer_id: str
    reason: HandoffReason
    priority: Priority
    queue: str
    summary: str
    eta_minutes: int
    created_at: datetime

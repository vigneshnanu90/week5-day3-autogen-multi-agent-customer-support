"""Deterministic human-handoff triggers. These run before and after triage and never depend on
an LLM agreeing, so a jailbroken or mistaken model cannot suppress an escalation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.handoff import HandoffReason
from app.schemas.triage import EscalationSignal, TriageDecision

_RULES: list[tuple[HandoffReason, re.Pattern[str]]] = [
    (HandoffReason.THREAT, re.compile(
        r"\b(i('| wi)ll|gonna|going to) (kill|hurt|beat|attack|shoot|stab|find you)\b|\b(bomb|burn down|blow up)\b|"
        r"\bkill (you|him|her|them|your)\b|\byou('ll| will) (regret|pay for) (this|it)\b.{0,30}\b(hurt|harm|come)", re.I)),
    (HandoffReason.SAFETY, re.compile(
        r"\b(caught|catch(es|ing)?) (on )?fire\b|\b(smok(e|ing)|explod(ed|ing)|exploded|sparks?)\b|"
        r"\belectric(al)? shock\b|\b(injur(y|ed|ies)|burn(ed|t|s) (my|me|his|her)|hospital|bleeding|chok(e|ed|ing))\b|"
        r"\boverheat(ed|ing|s)?\b.{0,40}\b(burn|hurt|fire|smoke)", re.I)),
    (HandoffReason.LEGAL, re.compile(
        r"\b(lawyer|attorney|legal (action|notice)|sue|suing|lawsuit|consumer (forum|court|commission)|"
        r"(see|take) you (to|in) court|court case|police complaint|file a case)\b|\bFIR\b", re.I)),
    (HandoffReason.CHARGEBACK, re.compile(
        r"\bcharge ?back\b|\b(raise|raised|file|filed|open|opened) (a )?dispute\b.{0,40}\b(bank|card)\b|"
        r"\b(bank|card issuer)\b.{0,30}\bdispute\b", re.I)),
    (HandoffReason.CUSTOMER_REQUESTED, re.compile(
        r"\b(talk|speak|chat|connect me)\b.{0,20}\b(human|real person|a person|live agent|executive|representative|manager|supervisor)\b|"
        r"\b(human|live) (agent|support)\b", re.I)),
]

_REPEAT_CUES = re.compile(r"\b(again|still|third time|3rd time|second time|multiple times|nobody|no one|keeps? happening|already (told|complained|contacted))\b", re.I)

_SIGNAL_TO_REASON = {
    EscalationSignal.THREAT: HandoffReason.THREAT,
    EscalationSignal.LEGAL: HandoffReason.LEGAL,
    EscalationSignal.CHARGEBACK: HandoffReason.CHARGEBACK,
    EscalationSignal.SAFETY: HandoffReason.SAFETY,
    EscalationSignal.REPEAT_UNRESOLVED: HandoffReason.REPEAT_UNRESOLVED,
    EscalationSignal.CUSTOMER_REQUESTED_HUMAN: HandoffReason.CUSTOMER_REQUESTED,
}


@dataclass
class EscalationDecision:
    reason: HandoffReason
    detail: str


def has_repeat_cue(message: str) -> bool:
    return bool(_REPEAT_CUES.search(message))


def pre_triage(message: str, open_complaints: int, repeat_limit: int) -> EscalationDecision | None:
    """Keyword/state rules evaluated before any LLM call."""
    for reason, pat in _RULES:
        if pat.search(message):
            return EscalationDecision(reason, f"keyword rule: {reason.value}")
    if open_complaints >= repeat_limit - 1 and has_repeat_cue(message):
        return EscalationDecision(HandoffReason.REPEAT_UNRESOLVED, f"{open_complaints} open complaints + repeat cue")
    return None


def post_triage(
    triage: TriageDecision,
    *,
    is_vip: bool,
    max_claimed_order_value: float,
    high_value_threshold: float,
    unresolved_turns: int,
    repeat_limit: int,
) -> EscalationDecision | None:
    """Rules that need the manager's sentiment/intent reading."""
    if triage.sentiment.is_negative and unresolved_turns >= repeat_limit - 1:
        # this negative turn would be the Nth unresolved one in the session
        return EscalationDecision(HandoffReason.REPEAT_UNRESOLVED, f"{unresolved_turns + 1} unresolved turns this session")
    if triage.escalation_signal in _SIGNAL_TO_REASON:
        reason = _SIGNAL_TO_REASON[triage.escalation_signal]
        return EscalationDecision(reason, f"triage signal: {triage.escalation_signal.value}")
    high_value = max_claimed_order_value >= high_value_threshold
    if (is_vip or high_value) and triage.sentiment.is_negative and triage.severity >= 2:
        who = "VIP customer" if is_vip else "high-value order"
        return EscalationDecision(HandoffReason.VIP_HIGH_VALUE, f"{who} with severity {triage.severity}")
    return None

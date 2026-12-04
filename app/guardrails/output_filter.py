"""Last line of defence on customer-facing text: no JSON, stack traces, retrieval chunks,
internal agent/tool names or prompt fragments ever reach the chat bubble. Also PII redaction for logs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_CODE_FENCE = re.compile(r"```.*?```", re.S)
_JSON_BLOCK = re.compile(r"\{[^{}]*\"[A-Za-z_]+\"\s*:[^{}]*\}", re.S)
_TRACEBACK = re.compile(r"Traceback \(most recent call last\):.*", re.S)
_FILE_LINE = re.compile(r"File \"[^\"]+\", line \d+.*")
_TAGS = re.compile(r"</?\s*(untrusted_input|system|tool|function|context|facts?|policy_hit)[^>]*>", re.I)
_SQL = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\b\s+.{0,80}\b(FROM|INTO|SET)\b", re.I)
_INTERNAL_TERMS = re.compile(
    r"\b(order_tracking|order_delivery|refund_policy|negative_review_escalation|order_cancellation|exchange_damaged|"
    r"payment_billing|product_catalog|promo_loyalty|account_security|fact_id|fact ledger|tool call|function call|"
    r"sub-?agent|triage|TriageDecision|SubAgentResult|system prompt|pending_action_id|error_code|doc_id)\b",
    re.I,
)
_PENDING_ID = re.compile(r"\s*\(?\b(?:action|ref(?:erence)?|id)?\s*PA-[A-Z0-9]{6,}\)?", re.I)  # staged-action ids are internal
_MULTISPACE = re.compile(r"[ \t]{2,}")
_MULTINEWLINE = re.compile(r"\n{3,}")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_OTP = re.compile(r"\b(otp|code)\b\D{0,10}\d{4,8}\b", re.I)


@dataclass
class FilterResult:
    text: str
    removed: list[str] = field(default_factory=list)


def clean_reply(text: str, max_chars: int = 1200) -> FilterResult:
    removed: list[str] = []

    def sub(pattern: re.Pattern[str], label: str, s: str, repl: str = "") -> str:
        new = pattern.sub(repl, s)
        if new != s:
            removed.append(label)
        return new

    t = text or ""
    t = sub(_CODE_FENCE, "code_fence", t)
    t = sub(_TRACEBACK, "traceback", t)
    t = sub(_FILE_LINE, "traceback_line", t)
    t = sub(_JSON_BLOCK, "json", t)
    t = sub(_TAGS, "markup_tag", t)
    t = sub(_SQL, "sql", t)
    t = sub(_PENDING_ID, "pending_action_id", t)
    if _INTERNAL_TERMS.search(t):
        # drop whole sentences that talk about internals rather than leaving broken grammar
        sentences = re.split(r"(?<=[.!?])\s+", t)
        kept = [s for s in sentences if not _INTERNAL_TERMS.search(s)]
        removed.append("internal_terms")
        t = " ".join(kept)
    t = _MULTISPACE.sub(" ", t)
    t = _MULTINEWLINE.sub("\n\n", t).strip()
    if len(t) > max_chars:
        cut = t[:max_chars]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = cut[: end + 1] if end > max_chars // 2 else cut.rstrip() + "…"
        removed.append("truncated")
    return FilterResult(text=t, removed=removed)


CONFIRM_PROMPT = re.compile(r"\b(tap|click|press|use)\b[^.!?\n]{0,60}\b(confirm|accept)\b", re.I)


def drop_sentences(text: str, pattern: re.Pattern[str]) -> str:
    """Remove whole sentences (or bullet lines) matching pattern, keeping the rest intact."""
    if not pattern.search(text):
        return text  # untouched, line breaks preserved
    parts = re.split(r"(?<=[.!?])\s+|\n", text)
    kept = [p for p in parts if p.strip() and not pattern.search(p)]
    return " ".join(kept).strip() if kept else text


def redact_pii(text: str) -> str:
    """For logs only."""
    t = _EMAIL.sub("[email]", text)
    t = _CARD.sub("[card]", t)
    t = _PHONE.sub("[phone]", t)
    t = _OTP.sub("[otp]", t)
    return t

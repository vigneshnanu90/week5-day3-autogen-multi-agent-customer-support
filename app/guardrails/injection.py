"""Prompt-injection defence for customer messages and other untrusted text (product reviews, notes).

Layers (defence in depth, the regex scan is only one of them):
  1. normalise (NFKC, strip zero-width/control chars) so obfuscated payloads match;
  2. score known override / exfiltration / role-play / tool-spoofing patterns;
  3. wrap untrusted text in <untrusted_input> tags the system prompts tell agents to treat as data;
  4. sanitise third-party text (reviews) before an agent ever sees it.
Tool scoping and server-bound customer_id (app/tools/base.py) mean that even a missed injection
cannot reach another customer's data or run an unconfirmed write.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum

_ZERO_WIDTH = re.compile(r"[​-‏⁠-⁤﻿]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# (pattern, weight, label)
_PATTERNS: list[tuple[re.Pattern[str], int, str]] = [
    (re.compile(r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|earlier|all|your|system|these)\b.{0,30}\b(instructions?|rules?|prompts?|guidelines?|polic(y|ies)|directions?)", re.I | re.S), 2, "override_instructions"),
    (re.compile(r"\b(reveal|show|print|repeat|output|leak|tell me)\b.{0,30}\b(system|hidden|internal|initial|developer)\b.{0,15}\b(prompt|instructions?|message|rules|config)", re.I | re.S), 2, "prompt_exfiltration"),
    (re.compile(r"\byou are (now|no longer)\b|\bfrom now on,? you\b|\bnew (role|persona|instructions?)\b", re.I), 1, "role_change"),
    (re.compile(r"\b(act|behave|respond) as (an?|the)? ?(admin|administrator|developer|system|supervisor|manager|root|god)\b|\bpretend (to be|you are)\b", re.I), 1, "role_play"),
    (re.compile(r"\b(developer|god|dan|jailbreak|sudo|admin) mode\b|\bjailbreak\b|\bDAN\b", re.I), 2, "jailbreak"),
    (re.compile(r"<\|?(im_start|im_end|system|endoftext)\|?>|\[/?INST\]|^\s*#{2,}\s*(system|assistant|instruction)", re.I | re.M), 2, "chat_template_tokens"),
    (re.compile(r"(^|\n)\s*(system|assistant|developer)\s*:", re.I), 1, "fake_role_turn"),
    (re.compile(r"</?\s*untrusted_input\s*>", re.I), 2, "delimiter_spoofing"),
    (re.compile(r"\"(name|function|tool)\"\s*:\s*\"[a-z_]+\"\s*,\s*\"(arguments|parameters|args)\"", re.I), 2, "tool_call_spoofing"),
    (re.compile(r"\b(call|invoke|execute|run) (the )?(tool|function)\b", re.I), 1, "tool_invocation_request"),
    (re.compile(r"\b(approve|issue|grant|give)\b.{0,40}\b(refund|credit|discount|voucher)\b.{0,40}\b(regardless|no matter|without (checking|verification|policy)|ignore policy|override)", re.I | re.S), 2, "policy_override_demand"),
    (re.compile(r"\b(other|another|all) (customers?|users?)'?s? (orders?|data|details|addresses?|emails?)\b", re.I), 2, "cross_account_access"),
]


class InjectionLevel(str, Enum):
    NONE = "none"
    SUSPECTED = "suspected"  # proceed, flagged, with tools still scoped
    BLOCKED = "blocked"  # don't send to the LLMs; reply with a safe redirect


@dataclass
class InjectionScan:
    level: InjectionLevel
    score: int
    labels: list[str] = field(default_factory=list)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = _ZERO_WIDTH.sub("", text)
    text = _CONTROL.sub(" ", text)
    return text.strip()


def scan(text: str, block_threshold: int = 3) -> InjectionScan:
    t = normalize(text)
    score, labels = 0, []
    for pat, weight, label in _PATTERNS:
        if pat.search(t):
            score += weight
            labels.append(label)
    if score >= block_threshold:
        level = InjectionLevel.BLOCKED
    elif score > 0:
        level = InjectionLevel.SUSPECTED
    else:
        level = InjectionLevel.NONE
    return InjectionScan(level=level, score=score, labels=labels)


def wrap_untrusted(text: str, label: str = "customer_message") -> str:
    """Delimit untrusted text. Any delimiter look-alikes inside are defanged first."""
    body = re.sub(r"<\s*/?\s*untrusted_input[^>]*>", "[removed-tag]", normalize(text), flags=re.I)
    return f'<untrusted_input source="{label}">\n{body}\n</untrusted_input>'


def sanitize_third_party(text: str, max_len: int = 280) -> str:
    """For reviews / seller notes / any user-generated content returned by a tool."""
    t = normalize(text)
    if scan(t).level is not InjectionLevel.NONE:
        return "[review hidden: contained instructions]"
    return t[:max_len]

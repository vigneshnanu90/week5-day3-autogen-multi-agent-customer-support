"""Anti-hallucination check: every transactional token in the outgoing reply must be traceable
to a tool result recorded in this turn's fact ledger (or to text the customer typed themselves).

Checked token types: order/reference IDs, AWB numbers, currency amounts and calendar dates.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable

from app.schemas.agents import ToolFact

ID_RE = re.compile(r"\b(?:ORD|HND|TKT|RPL|RFD|PCK|PAY|INV|RDM|PA|SLOT|ADDR|IT)-[A-Z0-9-]{2,}\b", re.I)
AWB_RE = re.compile(r"\b[A-Z]{2,4}\d{8,12}[A-Z]{0,2}\b")
MONEY_RE = re.compile(r"(?:₹|\bINR\b|\bRs\.?)\s?(\d[\d,]*(?:\.\d{1,2})?)", re.I)
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DATE_DM_RE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MON}\.?\b", re.I)
DATE_MD_RE = re.compile(rf"\b{_MON}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?![:.]\d)", re.I)  # not the time in "Dec 10:00"
DATE_ISO_RE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_NUM_IN_DATA = re.compile(r"-?\d+(?:\.\d+)?")


def _month(s: str) -> int:
    return _MONTHS.index(s[:3].lower()) + 1


def _money(s: str) -> float:
    return round(float(s.replace(",", "")), 2)


@dataclass
class GroundingCorpus:
    ids: set[str] = field(default_factory=set)
    numbers: set[float] = field(default_factory=set)
    month_days: set[tuple[int, int]] = field(default_factory=set)


@dataclass
class GroundingReport:
    ok: bool
    unsupported: list[str]


def _walk(value: Any, corpus: GroundingCorpus) -> None:
    if isinstance(value, dict):
        for v in value.values():
            _walk(v, corpus)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _walk(v, corpus)
    elif isinstance(value, bool) or value is None:
        return
    elif isinstance(value, (int, float)):
        corpus.numbers.add(round(float(value), 2))
    elif isinstance(value, (date, datetime)):
        corpus.month_days.add((value.month, value.day))
    elif isinstance(value, str):
        _add_text(value, corpus)


def _add_text(text: str, corpus: GroundingCorpus) -> None:
    for m in ID_RE.finditer(text):
        corpus.ids.add(m.group(0).upper())
    for m in AWB_RE.finditer(text):
        corpus.ids.add(m.group(0).upper())
    for m in DATE_ISO_RE.finditer(text):
        corpus.month_days.add((int(m.group(2)), int(m.group(3))))
    for m in MONEY_RE.finditer(text):
        corpus.numbers.add(_money(m.group(1)))
    for m in _NUM_IN_DATA.finditer(text):
        try:
            corpus.numbers.add(round(float(m.group(0)), 2))
        except ValueError:
            pass
    for m in DATE_DM_RE.finditer(text):
        corpus.month_days.add((_month(m.group(2)), int(m.group(1))))
    for m in DATE_MD_RE.finditer(text):
        corpus.month_days.add((_month(m.group(1)), int(m.group(2))))


def build_corpus(facts: Iterable[ToolFact], trusted_texts: Iterable[str] = (), today: date | None = None) -> GroundingCorpus:
    corpus = GroundingCorpus()
    for f in facts:
        if f.ok:
            # round-trip through JSON so pydantic/datetime values become comparable primitives
            _walk(json.loads(json.dumps(f.data, default=str)), corpus)
            _walk(f.data, corpus)
            _walk(f.args, corpus)  # e.g. an order id that was looked up successfully
    for t in trusted_texts:
        _add_text(t, corpus)
    if today:
        corpus.month_days.add((today.month, today.day))
    return corpus


def check_reply(reply: str, corpus: GroundingCorpus) -> GroundingReport:
    bad: list[str] = []
    for m in ID_RE.finditer(reply):
        if m.group(0).upper() not in corpus.ids:
            bad.append(m.group(0))
    for m in AWB_RE.finditer(reply):
        if m.group(0).upper() not in corpus.ids:
            bad.append(m.group(0))
    for m in MONEY_RE.finditer(reply):
        if _money(m.group(1)) not in corpus.numbers:
            bad.append(m.group(0))
    for m in DATE_DM_RE.finditer(reply):
        if (_month(m.group(2)), int(m.group(1))) not in corpus.month_days:
            bad.append(m.group(0))
    for m in DATE_MD_RE.finditer(reply):
        if (_month(m.group(1)), int(m.group(2))) not in corpus.month_days:
            bad.append(m.group(0))
    for m in DATE_ISO_RE.finditer(reply):
        if (int(m.group(2)), int(m.group(3))) not in corpus.month_days:
            bad.append(m.group(0))
    seen: set[str] = set()
    unique = [b for b in bad if not (b in seen or seen.add(b))]
    return GroundingReport(ok=not unique, unsupported=unique)

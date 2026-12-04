"""In-memory BM25 retrieval over policy markdown sections.

Drop-in stand-in for a vector store (pgvector, Chroma, Pinecone ...): same search() contract,
returns cited chunks (doc_id + section) so answers stay traceable.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from app.schemas.tools import PolicyHit

POLICY_DIR = Path(__file__).resolve().parent.parent / "policies"
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset("a an the and or of to in on for is are be can by with after before only within if it its this that".split())

# Which docs each agent domain should prefer (used as a soft filter).
DOMAIN_DOCS: dict[str, tuple[str, ...]] = {
    "returns": ("returns", "refunds"),
    "refunds": ("refunds", "returns"),
    "exchanges": ("exchanges", "returns"),
    "cancellation": ("cancellation", "refunds"),
    "delivery": ("delivery",),
    "payments": ("payments", "refunds"),
    "promos": ("promos",),
    "goodwill": ("goodwill",),
    "security": ("security",),
}


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class BM25PolicyStore:
    def __init__(self, policy_dir: Path = POLICY_DIR, k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.chunks: list[tuple[str, str, str]] = []  # (doc_id, section, text)
        for path in sorted(policy_dir.glob("*.md")):
            self._load(path.stem, path.read_text(encoding="utf-8"))
        self._tf = [Counter(_tokens(f"{s} {t}")) for _, s, t in self.chunks]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = sum(self._len) / max(len(self._len), 1)
        df: Counter[str] = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(self.chunks)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def _load(self, doc_id: str, md: str) -> None:
        section, buf = None, []
        for line in md.splitlines():
            if line.startswith("## "):
                if section and buf:
                    self.chunks.append((doc_id, section, " ".join(buf).strip()))
                section, buf = line[3:].strip(), []
            elif section and line.strip() and not line.startswith("# "):
                buf.append(line.strip())
        if section and buf:
            self.chunks.append((doc_id, section, " ".join(buf).strip()))

    def search(self, query: str, domain: str | None = None, k: int = 3) -> list[PolicyHit]:
        q = _tokens(query)
        preferred = DOMAIN_DOCS.get(domain or "", ())
        scored: list[tuple[float, int]] = []
        for i, tf in enumerate(self._tf):
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self._idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self._len[i] / self._avg))
            if preferred and self.chunks[i][0] in preferred:
                s *= 1.5
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        return [PolicyHit(doc_id=self.chunks[i][0], section=self.chunks[i][1], text=self.chunks[i][2], score=round(s, 3))
                for s, i in scored[:k]]

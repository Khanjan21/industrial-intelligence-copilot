"""Hybrid retrieval: BM25 (exact terms, IDs, part numbers) + dense vectors
(meaning), fused with Reciprocal Rank Fusion. Small corpora -> brute force numpy."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

import numpy as np
from rank_bm25 import BM25Okapi

from .. import config as cfg
from .. import llm

STOP = set("""a an the and or of to in on for with at by from is are was were be been this that these those it its
as into than then there their which what when where how why who whom do does did should can could would will
please machine""".split())
_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _stem(t: str) -> str:
    if len(t) > 5 and not any(c.isdigit() for c in t):
        for suf in ("ing", "ed", "es", "s"):
            if t.endswith(suf) and len(t) - len(suf) >= 4:
                return t[: -len(suf)]
    return t


def tokenize(text: str) -> list[str]:
    toks = []
    for t in _TOKEN.findall(text.lower()):
        if t in STOP:
            continue
        toks.append(_stem(t))
        if "-" in t:  # "pkg-204" also matches "pkg" / "204"; "re-greased" matches "greased"
            toks.extend(_stem(p) for p in t.split("-") if p and p not in STOP)
    return toks


@dataclass
class Hit:
    id: str
    text: str
    meta: dict
    score: float          # fused RRF score (ranking)
    similarity: float     # cosine similarity 0..1 (for display / thresholds)
    bm25: float


class HybridIndex:
    def __init__(self, name: str):
        self.name = name
        base = cfg.INDEX_DIR / name
        self.records = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
        self.vectors = np.load(base.with_suffix(".npy"))
        self.bm25 = BM25Okapi([tokenize(r["search_text"]) for r in self.records])

    def search(self, query: str, k: int = 8, where: Callable[[dict], bool] | None = None,
               candidates: int = 50, qvec: np.ndarray | None = None) -> list[Hit]:
        mask = np.array([where(r["meta"]) if where else True for r in self.records])
        if not mask.any():
            return []
        self.degraded = False
        if qvec is None:
            try:
                qvec = llm.embed_query(query)
            except llm.OllamaError:
                self.degraded = True  # Ollama down -> keyword-only retrieval
        sims = self.vectors @ qvec if qvec is not None else np.zeros(len(self.records), dtype=np.float32)
        bm = self.bm25.get_scores(tokenize(query))
        sims_m = np.where(mask, sims, -np.inf)
        bm_m = np.where(mask, bm, -np.inf)
        dense_rank = np.argsort(-sims_m)[:candidates] if not self.degraded else []
        sparse_rank = [i for i in np.argsort(-bm_m)[:candidates] if bm_m[i] > 0]
        fused: dict[int, float] = {}
        for rank, i in enumerate(dense_rank):
            if mask[i]:
                fused[i] = fused.get(i, 0) + 1 / (60 + rank)
        for rank, i in enumerate(sparse_rank):
            fused[i] = fused.get(i, 0) + 1 / (60 + rank)
        top = sorted(fused, key=fused.get, reverse=True)[:k]
        return [Hit(self.records[i]["id"], self.records[i]["text"], self.records[i]["meta"], fused[i],
                    float(sims[i]), float(bm[i])) for i in top]


@lru_cache(maxsize=None)
def get_index(name: str) -> HybridIndex:
    return HybridIndex(name)

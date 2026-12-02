"""Cross-encoder reranker (local, CPU, ONNX via fastembed).

Hybrid search retrieves ~20 candidates fast; the reranker then reads each candidate *together
with the question* and re-orders them. That is more accurate than comparing two separate vectors.
The model is downloaded once into data/models and then runs offline. If it is missing, search
falls back to the hybrid order.
"""
from __future__ import annotations

import os
import time
from functools import lru_cache

from .. import config as cfg
from .hybrid import Hit

MODEL = os.getenv("COPILOT_RERANKER", "Xenova/ms-marco-MiniLM-L-12-v2")
CACHE = cfg.DATA_DIR / "models"
LAST: dict = {}


@lru_cache(maxsize=4)
def _model(name: str):
    from fastembed.rerank.cross_encoder import TextCrossEncoder
    try:   # offline first: use the copy downloaded into data/models
        return TextCrossEncoder(model_name=name, cache_dir=str(CACHE), local_files_only=True)
    except Exception:  # noqa: BLE001 - first run: download once (needs internet)
        return TextCrossEncoder(model_name=name, cache_dir=str(CACHE))


def available(name: str = MODEL) -> bool:
    try:
        _model(name)
        return True
    except Exception:  # noqa: BLE001 - not downloaded / no internet: fall back silently
        return False


def rerank(query: str, hits: list[Hit], top_k: int, name: str = MODEL, fuse: bool = False) -> list[Hit]:
    """Re-order candidates with the cross-encoder. fuse=True blends the reranker order with the hybrid
    search order (reciprocal rank fusion), which is more robust than trusting either one alone."""
    if len(hits) <= 1:
        return hits[:top_k]
    t0 = time.time()
    try:
        model = _model(name)
    except Exception:  # noqa: BLE001
        LAST.update(used=False)
        return hits[:top_k]
    docs = [f"{h.meta.get('section', '')}. {h.text}" for h in hits]
    scores = list(model.rerank(query, docs))
    order = sorted(range(len(hits)), key=lambda i: scores[i], reverse=True)
    if fuse:
        rr_rank = {i: r for r, i in enumerate(order)}
        order = sorted(range(len(hits)), key=lambda i: 1 / (60 + i) + 1 / (60 + rr_rank[i]), reverse=True)
    for i in order:
        hits[i].meta = {**hits[i].meta, "rerank_score": round(float(scores[i]), 3)}
    LAST.update(used=True, model=name, candidates=len(hits), seconds=round(time.time() - t0, 2))
    return [hits[i] for i in order[:top_k]]

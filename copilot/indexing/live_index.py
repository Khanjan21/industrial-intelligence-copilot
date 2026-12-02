"""Add or remove items in the search indexes without a full rebuild (used by imports and uploads)."""
from __future__ import annotations

import json
from typing import Callable

import numpy as np

from .. import config as cfg
from .. import llm
from ..retrieval.hybrid import get_index


def _load(name: str) -> tuple[list[dict], np.ndarray]:
    base = cfg.INDEX_DIR / name
    return json.loads(base.with_suffix(".json").read_text(encoding="utf-8")), np.load(base.with_suffix(".npy"))


def _store(name: str, records: list[dict], vecs: np.ndarray):
    base = cfg.INDEX_DIR / name
    np.save(base.with_suffix(".npy"), vecs.astype(np.float32))
    base.with_suffix(".json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    get_index.cache_clear()             # the chatbots pick up the new index on their next question


def upsert(name: str, records: list[dict], texts: list[str]) -> int:
    """Embed and add records; a record with an existing id replaces the old one."""
    if not records:
        return 0
    new_vecs = llm.embed(texts)
    old, vecs = _load(name)
    ids = {r["id"] for r in records}
    keep = [i for i, r in enumerate(old) if r["id"] not in ids]
    _store(name, [old[i] for i in keep] + records,
           np.vstack([vecs[keep], new_vecs]) if keep else new_vecs)
    return len(records)


def remove(name: str, predicate: Callable[[dict], bool]) -> int:
    old, vecs = _load(name)
    keep = [i for i, r in enumerate(old) if not predicate(r)]
    _store(name, [old[i] for i in keep], vecs[keep])
    return len(old) - len(keep)

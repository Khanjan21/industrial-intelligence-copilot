"""Thin client for the local Ollama server (no internet required)."""
from __future__ import annotations

import json

import numpy as np
import requests

from . import config as cfg


class OllamaError(RuntimeError):
    pass


def _post(path: str, payload: dict, timeout: int = cfg.LLM_TIMEOUT_S) -> dict:
    try:
        r = requests.post(f"{cfg.OLLAMA_URL}{path}", json=payload, timeout=timeout)
    except requests.ConnectionError as e:
        raise OllamaError(f"Ollama is not reachable at {cfg.OLLAMA_URL}. Is it running?") from e
    if r.status_code != 200:
        raise OllamaError(f"Ollama {path} failed ({r.status_code}): {r.text[:300]}")
    return r.json()


def is_available() -> tuple[bool, list[str]]:
    try:
        r = requests.get(f"{cfg.OLLAMA_URL}/api/tags", timeout=3)
        return True, [m["name"] for m in r.json().get("models", [])]
    except requests.RequestException:
        return False, []


def embed(texts: list[str], prefix: str = cfg.EMBED_DOC_PREFIX, batch: int = 32) -> np.ndarray:
    """Return L2-normalised embeddings, shape (n, dim)."""
    out = []
    for i in range(0, len(texts), batch):
        chunk = [prefix + t for t in texts[i:i + batch]]
        # CPU-only embeddings: the 4 GB GPU stays dedicated to the LLM (no model swapping)
        res = _post("/api/embed", {"model": cfg.EMBED_MODEL, "input": chunk, "keep_alive": "30m",
                                   "options": {"num_gpu": 0}})
        out.extend(res["embeddings"])
    arr = np.asarray(out, dtype=np.float32)
    arr /= np.linalg.norm(arr, axis=1, keepdims=True) + 1e-12
    return arr


def embed_query(text: str) -> np.ndarray:
    return embed([text], prefix=cfg.EMBED_QUERY_PREFIX)[0]


def chat(messages: list[dict], json_mode: bool = False, temperature: float = 0.1,
         max_tokens: int = 1024, schema: dict | None = None) -> str:
    """Non-streaming chat. Thinking is disabled for speed on small GPUs."""
    payload = {
        "model": cfg.LLM_MODEL, "messages": messages, "stream": False, "think": False,
        "keep_alive": "15m",
        "options": {"temperature": temperature, "num_ctx": cfg.LLM_NUM_CTX, "num_predict": max_tokens},
    }
    if schema:
        payload["format"] = schema
    elif json_mode:
        payload["format"] = "json"
    res = _post("/api/chat", payload)
    LAST_STATS.clear()
    LAST_STATS.update(
        prompt_tokens=res.get("prompt_eval_count", 0), output_tokens=res.get("eval_count", 0),
        prompt_s=round(res.get("prompt_eval_duration", 0) / 1e9, 1), output_s=round(res.get("eval_duration", 0) / 1e9, 1),
        load_s=round(res.get("load_duration", 0) / 1e9, 1), total_s=round(res.get("total_duration", 0) / 1e9, 1))
    return res["message"]["content"]


LAST_STATS: dict = {}  # timing of the most recent chat call (shown in the UI for transparency)


def chat_json(messages: list[dict], schema: dict | None = None, **kw) -> dict:
    raw = chat(messages, json_mode=True, schema=schema, **kw)
    if not raw.strip():  # small models occasionally return nothing; retry once, slightly warmer
        raw = chat(messages, json_mode=True, schema=schema, **{**kw, "temperature": 0.3})
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            return json.loads(raw[start:end + 1])
        raise OllamaError(f"Model did not return valid JSON: {raw[:200]}")

"""Saved chat history for both assistants, kept for 30 days on this computer.

Conversations are stored in data/chat_history.db as JSON (tables as JSON, files as base64), so the
history can be inspected and nothing executable is ever loaded back. Conversations not updated for
RETENTION_DAYS are deleted automatically.
"""
from __future__ import annotations

import base64
import dataclasses
import io
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from enum import Enum

import numpy as np
import pandas as pd

from . import config as cfg

HISTORY_DB = cfg.DATA_DIR / "chat_history.db"
RETENTION_DAYS = 30


@contextmanager
def _con():
    """Open, commit and always close (an unclosed connection keeps the file locked on Windows)."""
    c = sqlite3.connect(HISTORY_DB)
    try:
        c.execute("""CREATE TABLE IF NOT EXISTS conversations (
                       id TEXT PRIMARY KEY, assistant TEXT, title TEXT, created TEXT, updated TEXT,
                       messages_json TEXT, state_json TEXT)""")
        yield c
        c.commit()
    finally:
        c.close()


# ----------------------------------------------------------------------------- JSON encoding of rich answers
def _registry() -> dict:
    from .chat.agent import Answer, Step
    from .chat.tools import ToolResult
    from .evidence import Fact, Source
    from .medicines import MedResult
    return {c.__name__: c for c in (Answer, Step, ToolResult, Fact, MedResult, Source)}


def encode(o):
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return {"__dc__": type(o).__name__,
                "f": {f.name: encode(getattr(o, f.name)) for f in dataclasses.fields(o)}}
    if isinstance(o, pd.DataFrame):
        return {"__df__": o.to_json(orient="split", date_format="iso", default_handler=str)}
    if isinstance(o, (bytes, bytearray)):
        return {"__b64__": base64.b64encode(bytes(o)).decode()}
    if isinstance(o, Enum):
        return {"__enum__": type(o).__name__, "v": o.value}
    if isinstance(o, (datetime, date, pd.Timestamp)):
        return o.isoformat()
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, dict):
        return {str(k): encode(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [encode(v) for v in o]
    return o


def decode(o, reg=None):
    reg = reg or _registry()
    if isinstance(o, list):
        return [decode(v, reg) for v in o]
    if not isinstance(o, dict):
        return o
    if "__df__" in o:
        return pd.read_json(io.StringIO(o["__df__"]), orient="split")
    if "__b64__" in o:
        return base64.b64decode(o["__b64__"])
    if "__enum__" in o:
        return reg[o["__enum__"]](o["v"])
    if "__dc__" in o:
        cls = reg.get(o["__dc__"])
        fields = {k: decode(v, reg) for k, v in o["f"].items()}
        if cls is None:
            return fields
        known = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in fields.items() if k in known})
    return {k: decode(v, reg) for k, v in o.items()}


# ----------------------------------------------------------------------------- public API
def new_id() -> str:
    return uuid.uuid4().hex[:12]


def purge() -> int:
    """Delete conversations not updated in the last RETENTION_DAYS days."""
    cutoff = (datetime.now() - timedelta(days=RETENTION_DAYS)).isoformat(timespec="seconds")
    with _con() as c:
        return c.execute("DELETE FROM conversations WHERE updated < ?", (cutoff,)).rowcount


def save(conv_id: str, assistant: str, messages: list[dict], state: dict | None = None):
    if not messages:
        return
    first_q = next((m["content"] for m in messages if m["role"] == "user"), "Conversation")
    title = first_q if len(first_q) <= 70 else first_q[:67] + "..."
    now = datetime.now().isoformat(timespec="seconds")
    with _con() as c:
        c.execute("""INSERT INTO conversations (id, assistant, title, created, updated, messages_json, state_json)
                     VALUES (?,?,?,?,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET title=excluded.title, updated=excluded.updated,
                       messages_json=excluded.messages_json, state_json=excluded.state_json""",
                  (conv_id, assistant, title, now, now, json.dumps(encode(messages)), json.dumps(state or {})))


def list_conversations(assistant: str) -> list[dict]:
    purge()
    with _con() as c:
        c.row_factory = sqlite3.Row
        rows = c.execute("""SELECT id, title, created, updated,
                                   (LENGTH(messages_json) - LENGTH(REPLACE(messages_json, '"role": "user"', '')))
                                   / LENGTH('"role": "user"') AS questions
                            FROM conversations WHERE assistant=? ORDER BY updated DESC""", (assistant,)).fetchall()
    return [dict(r) for r in rows]


def load(conv_id: str) -> tuple[list[dict], dict]:
    with _con() as c:
        r = c.execute("SELECT messages_json, state_json FROM conversations WHERE id=?", (conv_id,)).fetchone()
    if not r:
        return [], {}
    return decode(json.loads(r[0])), json.loads(r[1] or "{}")


def delete(conv_id: str):
    with _con() as c:
        c.execute("DELETE FROM conversations WHERE id=?", (conv_id,))

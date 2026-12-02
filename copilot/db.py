"""Read-only SQLite access. All factual data shown by the copilot comes through here."""
from __future__ import annotations

import sqlite3
from datetime import date

from . import config as cfg


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{cfg.DB_PATH}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


_CON: sqlite3.Connection | None = None


def con() -> sqlite3.Connection:
    global _CON
    if _CON is None:
        _CON = connect()
    return _CON


def rows(sql: str, params: tuple | list = ()) -> list[dict]:
    return [dict(r) for r in con().execute(sql, params).fetchall()]


def one(sql: str, params: tuple | list = ()) -> dict | None:
    r = con().execute(sql, params).fetchone()
    return dict(r) if r else None


def scalar(sql: str, params: tuple | list = ()):
    r = con().execute(sql, params).fetchone()
    return r[0] if r else None


_TODAY: date | None = None


def today() -> date:
    """'Today' for the copilot = the dataset's reference date (data is a snapshot), so relative answers such as
    '18 days ago' or 'yesterday' stay correct no matter when the demo runs. Falls back to the system date."""
    global _TODAY
    if _TODAY is None:
        try:
            v = scalar("SELECT value FROM meta WHERE key='reference_date'")
            _TODAY = date.fromisoformat(v) if v else date.today()
        except sqlite3.Error:
            _TODAY = date.today()
    return _TODAY


def days_since(iso: str | None) -> int | None:
    return (today() - date.fromisoformat(iso)).days if iso else None

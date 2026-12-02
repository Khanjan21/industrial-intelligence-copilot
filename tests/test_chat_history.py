"""Saved chat history: full round trip of rich answers, 30-day retention, delete, per-assistant lists."""
import json
import sqlite3
from datetime import datetime, timedelta

import pytest

from copilot import chat_history as H
from copilot import medicines as M
from copilot.chat.agent import answer
from copilot.chat.tools import ChatState
from copilot.evidence import Source


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "HISTORY_DB", tmp_path / "history.db")


def _plant_conversation():
    st, msgs = ChatState(), []
    for q in ["When was Sachet Packing Machine 4 last maintained?", "Show its sensor readings"]:
        msgs += [{"role": "user", "content": q}, {"role": "assistant", "content": answer(q, st, use_llm=False)}]
    return st, msgs


def test_round_trip_keeps_text_tables_charts_and_state():
    st, msgs = _plant_conversation()
    H.save("c1", "plant", msgs, {"machine_id": st.machine_id})
    back, state = H.load("c1")
    orig, loaded = msgs[1]["content"].steps[0].result, back[1]["content"].steps[0].result
    assert loaded.text == orig.text and loaded.kind == Source.RECORD
    assert [n for n, _ in loaded.tables] == [n for n, _ in orig.tables]
    assert loaded.tables[0][1].shape == orig.tables[0][1].shape
    assert back[3]["content"].steps[0].result.chart is not None
    assert state == {"machine_id": "PKG-204"}


def test_report_files_survive_round_trip():
    from copilot.chat.tools import ToolResult
    from copilot.chat.agent import Answer, Step
    a = Answer("q", [Step("generate_report", {}, ToolResult("ok", downloads=[("PDF", b"%PDF-1.4 data", "r.pdf", "application/pdf")]), 0.1)])
    H.save("c2", "plant", [{"role": "user", "content": "q"}, {"role": "assistant", "content": a}])
    back, _ = H.load("c2")
    assert back[1]["content"].steps[0].result.downloads[0][1] == b"%PDF-1.4 data"


def test_medicines_history_is_separate():
    m = M.answer("How many packs did we produce yesterday and what was the target?", use_llm=False)
    H.save("m1", "medicines", [{"role": "user", "content": "q"}, {"role": "assistant", "content": m}])
    _, msgs = _plant_conversation()
    H.save("p1", "plant", msgs)
    assert [c["id"] for c in H.list_conversations("medicines")] == ["m1"]
    assert [c["id"] for c in H.list_conversations("plant")] == ["p1"]
    assert H.list_conversations("plant")[0]["questions"] == 2
    assert type(H.load("m1")[0][1]["content"]).__name__ == "MedResult"


def test_conversations_older_than_30_days_are_deleted():
    H.save("old", "plant", [{"role": "user", "content": "old question"}])
    H.save("new", "plant", [{"role": "user", "content": "new question"}])
    with sqlite3.connect(H.HISTORY_DB) as c:
        c.execute("UPDATE conversations SET updated=? WHERE id='old'",
                  ((datetime.now() - timedelta(days=31)).isoformat(timespec="seconds"),))
    assert [c["id"] for c in H.list_conversations("plant")] == ["new"]


def test_delete_and_stored_as_plain_json():
    H.save("d1", "plant", [{"role": "user", "content": "hello"}])
    with sqlite3.connect(H.HISTORY_DB) as c:
        raw = c.execute("SELECT messages_json FROM conversations WHERE id='d1'").fetchone()[0]
    assert json.loads(raw)[0]["content"] == "hello"
    H.delete("d1")
    assert H.load("d1") == ([], {})

"""Trust: the chatbot always answers through a tool (records/documents), never from the model's own knowledge."""
import pandas as pd
import pytest

from copilot import db
from copilot.chat import agent
from copilot.chat.tools import TOOLS, ChatState
from copilot.evidence import Source


def ask(q, machine=None, use_llm=False):
    return agent.answer(q, ChatState(machine_id=machine), use_llm=use_llm)


# ---- deterministic routing (no LLM)
@pytest.mark.parametrize("q,tool", [
    ("Show me INC-062", "record_details"),
    ("generate the report", "generate_report"),
    ("When was Sachet Packing Machine 4 last maintained?", "last_maintenance"),
    ("What maintenance is overdue?", "maintenance_schedule"),
    ("Which parts were replaced on the tablet press?", "parts_replaced"),
    ("complaints for sachet machine 2", "quality_complaints"),
    ("How should a bearing be inspected?", "ask_documents"),
    ("Sachet Packing Machine 4 is overheating", "investigate_problem"),
])
def test_keyword_routing(q, tool):
    assert ask(q).steps[0].tool == tool


def test_unrelated_question_gets_fixed_scope_message():
    a = ask("What is the capital of France?")
    assert a.steps[0].tool == "none" and a.steps[0].result.text == agent.OUT_OF_SCOPE


def test_tables_come_straight_from_sqlite():
    r = ask("When was Sachet Packing Machine 4 last maintained?").steps[0].result
    last = db.one("SELECT * FROM maintenance_records WHERE machine_id='PKG-204' ORDER BY date DESC, mr_id DESC LIMIT 1")
    acts = db.rows("SELECT activity, result FROM maintenance_activities WHERE mr_id=? ORDER BY activity_id", (last["mr_id"],))
    table = dict(r.tables)["Activities performed"]
    assert table.to_dict("records") == [{"Activity": a["activity"], "Result": a["result"]} for a in acts]
    assert last["date"] in r.text and last["mr_id"] in r.sources


def test_users_words_decide_the_machine_and_question_text():
    args = agent._sanitise("ask_documents", {"machine": "BLS-101", "question": "paraphrased"},
                           "How do I inspect Sachet Packing Machine 4?", ["PKG-204"], ChatState())
    assert args == {"machine": "PKG-204", "question": "How do I inspect Sachet Packing Machine 4?"}


def test_follow_up_uses_conversation_machine():
    st = ChatState()
    agent.answer("When was Tablet Press 1 last maintained?", st, use_llm=False)
    a = agent.answer("show its sensor readings", st, use_llm=False)
    assert a.steps[0].args["machine"] == "TPR-601"


def test_plant_wide_question_is_not_narrowed_to_previous_machine():
    args = agent._sanitise("maintenance_schedule", {"machine": "PKG-204"}, "anything overdue in the plant?", [],
                           ChatState(machine_id="PKG-204"))
    assert "machine" not in args and args["only_overdue"] is True


def test_missing_machine_asks_for_clarification():
    a = agent.answer("show the sensor readings", ChatState(), use_llm=False)
    assert "Which machine" in a.steps[0].result.text


def test_unknown_record_is_not_invented():
    r = ask("Show me INC-9999").steps[0].result
    assert r.kind == Source.MISSING and "No incident" in r.text


def test_report_requires_an_investigation_first():
    r = ask("generate the report").steps[0].result
    assert r.kind == Source.MISSING and not r.downloads


def test_every_tool_is_registered_with_a_description():
    for name, (fn, desc, params) in TOOLS.items():
        assert callable(fn) and len(desc) > 20, name


# ---- LLM routing (needs Ollama)
@pytest.mark.llm
@pytest.mark.parametrize("q,tool", [
    ("When was Sachet Packing Machine 4 last serviced?", "last_maintenance"),
    ("Anything overdue in the plant?", "maintenance_schedule"),
    ("Any breakdowns on sachet machine 2 recently?", "incident_list"),
    ("What quality complaints are linked to packing machine 4?", "quality_complaints"),
    ("How should I inspect a bearing?", "ask_documents"),
    ("Tell me a joke", "conversation"),
    ("Hello", "conversation"),
])
def test_llm_routing(q, tool):
    assert agent.answer(q, ChatState(), use_llm=True).steps[0].tool == tool


@pytest.mark.llm
def test_investigation_then_report_end_to_end():
    st = ChatState()
    a = agent.answer("Sachet Packing Machine 4 is overheating, vibrating and some packs have incorrect sealing. "
                     "Please investigate.", st)
    assert a.steps[0].tool == "investigate_problem" and st.investigation is not None
    areas = dict(a.steps[0].result.tables)["Potential investigation areas (ranked by evidence)"]
    assert isinstance(areas, pd.DataFrame) and len(areas) >= 3
    r = agent.answer("generate the report", st).steps[0].result
    assert {d[0] for d in r.downloads} == {"Word (.docx)", "PDF", "Markdown"}
    from copilot.services import report as R
    (R.REPORTS_DIR / f"{r.sources[0]}.json").unlink(missing_ok=True)   # don't leave test drafts behind


@pytest.mark.parametrize("q", ["When was PKG-999 last maintained?", "When was sachet packing machine 7 last maintained?",
                               "show the sensor readings of TPR-605"])
def test_unknown_machine_is_never_swapped_for_another(q):
    a = agent.answer(q, ChatState(machine_id="PKG-204"), use_llm=False)
    r = a.steps[0].result
    assert a.steps[0].tool == "none" and "There is no machine" in r.text and r.kind == Source.MISSING


def test_follow_up_question_uses_the_problem_described_earlier():
    st = ChatState(machine_id="PKG-204", last_problem="PKG-204 is overheating and vibrating")
    a = agent.answer("Has this machine experienced the same issue previously?", st, use_llm=False)
    assert a.steps[0].tool == "similar_incidents" and "I found" in a.steps[0].result.text


def test_root_cause_question_states_it_is_not_established():
    from copilot.chat.tools import similar_incidents
    r = similar_incidents(ChatState(), "What is the root cause of the overheating on PKG-204?", "PKG-204")
    assert "root cause of the current problem is not established" in r.text


def test_plant_overview_ranks_breakdowns_from_sql():
    from copilot.chat.tools import plant_overview
    r = plant_overview(ChatState(), "Which machine has the most breakdowns?")
    top = db.one("""SELECT m.machine_name, COUNT(*) n FROM incidents i JOIN machines m USING(machine_id)
                    WHERE reported_date >= ? GROUP BY i.machine_id ORDER BY n DESC LIMIT 1""",
                 ((db.today() - __import__("datetime").timedelta(days=365)).isoformat(),))
    assert top["machine_name"] in r.text.splitlines()[0] and f"{top['n']} incidents" in r.text


def test_plant_wide_questions_route_to_overview():
    for q in ["Which machine needs attention today?", "What is the current vibration of all machines?"]:
        assert agent.answer(q, ChatState(machine_id="PKG-204"), use_llm=False).steps[0].tool == "plant_overview"


def test_greeting_gets_a_natural_reply_not_a_refusal():
    a = agent.answer("Hello", ChatState(), use_llm=False)
    assert a.steps[0].tool == "conversation" and a.steps[0].result.text != agent.OUT_OF_SCOPE


@pytest.mark.parametrize("fake_reply", ["PKG-204 was serviced 18 days ago, all fine!", "See INC-062 for details.",
                                        "The user asked a joke. I need to decline.", "hello"])
def test_conversation_reply_can_never_state_facts(monkeypatch, fake_reply):
    from copilot import llm
    from copilot.chat import tools
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"reply": fake_reply})
    r = tools.converse(ChatState(), "hello")
    assert r.text == tools._SMALL_TALK_FALLBACK and not any(ch.isdigit() for ch in r.text)


def test_off_topic_fallback_is_a_polite_decline(monkeypatch):
    from copilot import llm
    from copilot.chat import tools
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"reply": "Paris is the capital, founded in 250 BC."})
    r = tools.converse(ChatState(), "What is the capital of France?")
    assert r.text.startswith("Sorry, I can only help with") and "Paris" not in r.text

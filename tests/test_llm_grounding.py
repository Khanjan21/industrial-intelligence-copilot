"""Trust: end-to-end behaviour with the real local LLM (skipped if Ollama is not running)."""
import pytest

from conftest import SCENARIO, numbers
from copilot.evidence import Source
from copilot.services import doc_qa
from copilot.services import investigation as I

pytestmark = pytest.mark.llm


@pytest.mark.parametrize("question", ["What is the procedure to upgrade the PLC firmware?",
                                      "What torque should be applied to the jaw mounting bolts?"])
def test_out_of_scope_questions_are_refused(question):
    r = doc_qa.ask(question, "PKG-204")
    assert not r.found and r.answer is None


def test_in_scope_answer_is_fully_grounded():
    r = doc_qa.ask("How should PKG-204 be inspected for bearing problems?")
    assert r.found and r.sources
    src = " ".join(s.hit.text for s in r.sources)
    body = doc_qa._ID.sub(" ", doc_qa._CIT.sub(" ", r.answer))
    for n in numbers(body):
        assert doc_qa._in_text(n, src), f"number {n} in answer is not in the cited sources"
    for line in r.answer.splitlines():
        assert doc_qa._CIT.search(line) or line.strip(" *").endswith(":"), f"uncited line: {line}"


def test_history_question_is_answered_from_records():
    r = doc_qa.ask("When was the heater and thermocouple calibration last performed?", "PKG-204")
    cal = [f for f in r.record_facts if "calibration" in f.label.lower()]
    assert cal and cal[0].source == Source.RECORD and "Overdue" in cal[0].value


def test_investigation_summary_is_verified():
    inv = I.run(SCENARIO)
    assert inv.summary
    assert not I.CAUSAL.search(inv.summary) or any(w in inv.summary.lower() for w in ("previous", "historical", "past"))
    pack = I.evidence_pack(inv)
    for rid in I._IDS.findall(inv.summary):
        assert rid in pack, f"summary cites {rid} which is not in the evidence"


def test_operating_question_returns_whole_procedure():
    r = doc_qa.ask("can you tell me how to operate Blister Packing Machine 1?", "BLS-101")
    sections = {s.hit.meta["section"] for s in r.sources}
    assert r.found and len({s for s in sections if s.startswith("5. Operation > ")}) >= 4   # start-up ... stopping

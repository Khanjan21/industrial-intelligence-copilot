"""The installation serves one customer company (B2B: one deployment per customer)."""
import io

from pypdf import PdfReader

from conftest import SCENARIO
from copilot import config as cfg
from copilot import db
from copilot.chat import agent
from copilot.chat.tools import ChatState
from copilot.services import investigation as I
from copilot.services import machine_service as ms
from copilot.services import report as R


def test_single_company_owns_all_plants_and_machines():
    assert db.rows("SELECT company_name FROM companies") == [{"company_name": cfg.COMPANY_NAME}]
    assert db.scalar("SELECT COUNT(*) FROM plants WHERE company_id <> (SELECT company_id FROM companies)") == 0
    assert db.scalar("""SELECT COUNT(*) FROM machines m JOIN production_lines USING(line_id)
                        JOIN plants p USING(plant_id) WHERE p.company_id IS NULL""") == 0


def test_documents_are_company_controlled_copies():
    path = cfg.ROOT / db.scalar("SELECT file_path FROM documents WHERE doc_id='SOP-MNT-004'")
    text = PdfReader(str(path)).pages[0].extract_text()
    assert f"CONTROLLED COPY · {cfg.COMPANY_NAME}" in text and f"Head QA, {cfg.COMPANY_NAME}" in text


def test_company_in_machine_facts_chat_and_report():
    loc = next(f for f in ms.machine_facts("PKG-204") if f.label == "Location")
    assert cfg.COMPANY_NAME in loc.value
    assert cfg.COMPANY_NAME in agent.answer("Which machines do we have?", ChatState(), use_llm=False).steps[0].result.text
    assert cfg.COMPANY_NAME in agent.OUT_OF_SCOPE
    rep = R.build(I.run(SCENARIO, use_llm=False))
    assert rep.company == cfg.COMPANY_NAME and cfg.COMPANY_NAME in rep.sections[0].text
    assert cfg.COMPANY_NAME in R.to_markdown(rep).splitlines()[0]
    assert cfg.COMPANY_NAME in PdfReader(io.BytesIO(R.to_pdf(rep))).pages[0].extract_text()

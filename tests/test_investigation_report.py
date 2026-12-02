"""Trust: the investigation overview and report keep provenance, limitations and human control."""
import io
import re

import pytest

from conftest import SCENARIO, assert_refs_exist
from copilot.evidence import Source
from copilot.services import investigation as I
from copilot.services import report as R


@pytest.fixture(scope="module")
def inv():
    return I.run(SCENARIO, use_llm=False)


def test_investigation_requires_a_machine():
    assert I.run("the machine is overheating", use_llm=False).error


def test_areas_are_evidence_backed_suggestions(inv):
    assert inv.areas
    for a in inv.areas:
        assert a.evidence, f"area without evidence: {a.title}"
        assert_refs_exist(a.evidence)
    assert inv.areas[0].component == "Main drive bearing"


def test_root_cause_is_never_declared(inv):
    lim = inv.limitations[0]
    assert lim.source == Source.MISSING and "Not established" in lim.value
    assert "do not establish the cause" in I.template_summary(inv)


def test_report_has_14_sections_and_every_line_is_tagged(inv):
    rep = R.build(inv)
    assert [s.title for s in rep.sections] == R.SECTION_TITLES
    tag = re.compile(r"^\s*(- )?\*\*\[(Record|User input|Historical|Document|Computed|AI summary|Suggestion|Missing)")
    for s in rep.sections:
        for line in s.text.splitlines():
            if line.strip() and not line.strip().startswith(("- _", "- Procedures:", "    - Procedures:")):
                assert tag.match(line), f"untagged line in section {s.number}: {line[:80]}"


def test_edits_are_tracked_and_revertible(inv):
    rep = R.build(inv)
    original = rep.sections[12].text
    R.update_section(rep, 13, original + "\nReviewer note.", "tester")
    assert rep.sections[12].edited and rep.edit_log[-1]["user"] == "tester"
    R.update_section(rep, 13, original, "tester")
    assert not rep.sections[12].edited and rep.edit_log[-1]["action"] == "reverted"


def test_report_cannot_be_approved_without_signoff(inv):
    rep = R.build(inv)
    with pytest.raises(ValueError):
        R.set_status(rep, "Approved")
    rep.signoff = {"Prepared by": "A", "Maintenance review": "B", "QA review": "C"}
    R.set_status(rep, "Approved", "C")
    assert rep.status == "Approved"


def test_exports_are_valid_documents(inv):
    from docx import Document
    from pypdf import PdfReader
    rep = R.build(inv)
    assert len(Document(io.BytesIO(R.to_docx(rep))).paragraphs) > 50
    pdf = PdfReader(io.BytesIO(R.to_pdf(rep)))
    assert len(pdf.pages) >= 3 and "requires human review" in pdf.pages[0].extract_text()
    assert R.DISCLAIMER in R.to_markdown(rep)

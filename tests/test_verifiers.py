"""Trust: the post-generation verifiers remove unsupported LLM output (pure unit tests, no LLM needed)."""
from copilot.retrieval.hybrid import Hit
from copilot.services import doc_qa
from copilot.services import investigation as I


def _sources():
    text = ("Measure bearing housing temperature with an IR thermometer. Normal: below 60 C. Stop above 70 C. "
            "Apply LOTO as per SOP-MNT-006.")
    meta = dict(doc_id="MAN-FFS-200", title="FFS manual", section="10.1 Main drive bearing", pages="p.5")
    return {"S1": doc_qa.Source_("S1", Hit("MAN-FFS-200#c021", text, meta, 0.1, 0.8, 3.0))}


def test_supported_cited_line_is_kept():
    out, removed, used = doc_qa._verify("- Stop above 70 C [S1]", _sources())
    assert "70 C" in out and not removed and used == {"S1"}


def test_line_without_citation_is_removed():
    out, removed, _ = doc_qa._verify("- Replace the bearing every 6 months", _sources())
    assert out == "" and removed


def test_citation_to_unknown_source_is_removed():
    out, removed, _ = doc_qa._verify("- Stop above 70 C [S7]", _sources())
    assert out == "" and removed


def test_invented_number_is_removed_even_when_cited():
    out, removed, _ = doc_qa._verify("- Stop above 85 C [S1]", _sources())
    assert out == "" and "85" in removed[0]


def test_partial_number_match_does_not_pass():  # '6' must not match inside '60'
    out, removed, _ = doc_qa._verify("- Torque bolts to 6 Nm [S1]", _sources())
    assert out == "" and removed


def test_document_ids_are_not_treated_as_values():
    out, removed, _ = doc_qa._verify("- Apply LOTO as per SOP-MNT-006 [S1]", _sources())
    assert "SOP-MNT-006" in out and not removed


PACK = "[MR-01909] Last maintenance: 2026-11-13 (18 days ago)\n[INC-062] Similar incident: thermocouple drift"


def test_summary_keeps_supported_sentences():
    text, removed = I._verify_summary("Last maintenance was 18 days ago [MR-01909].", PACK)
    assert "18 days" in text and not removed


def test_summary_removes_unknown_ids_and_numbers():
    text, removed = I._verify_summary("Vibration reached 9.4 mm/s [INC-999].", PACK)
    assert text == "" and removed


def test_summary_removes_causal_claims_about_current_issue():
    text, removed = I._verify_summary("The root cause is thermocouple drift [INC-062].", PACK)
    assert text == "" and "cause" in removed[0]


def test_summary_allows_historical_causes():
    text, removed = I._verify_summary("Previous incidents involved thermocouple drift [INC-062].", PACK)
    assert text and not removed


def test_bold_heading_lines_are_kept_but_numbered_ones_are_not():
    out, removed, _ = doc_qa._verify("**Start-up:**\n- Stop above 70 C [S1]\nTorque 25 Nm:", _sources())
    assert "**Start-up:**" in out and "70 C" in out and removed == ["Torque 25 Nm:  (no valid citation)"]


def test_closing_note_matches_the_question():
    assert doc_qa.safety_note("how do I operate the blister machine?") == doc_qa.OPERATION_NOTE
    assert doc_qa.safety_note("how do I start up the tablet press?") == doc_qa.OPERATION_NOTE
    assert doc_qa.safety_note("how do I inspect the bearing?") == doc_qa.SAFETY_NOTE
    assert doc_qa.safety_note("how to replace the heater while running?") == doc_qa.SAFETY_NOTE

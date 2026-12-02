"""Trust: similar incidents, complaints and cross-domain findings are explainable and traceable."""
from conftest import SCENARIO, assert_refs_exist
from copilot import db
from copilot.evidence import Source
from copilot.services import complaint_service as csvc
from copilot.services import cross_domain as cd
from copilot.services import incident_service as isvc


def test_no_similar_incidents_gives_honest_message():
    res, _ = isvc.find_similar("the coffee machine has run out of beans", "CMP-01", scope="machine")
    assert res == []
    assert "No sufficiently similar historical incidents" in isvc.no_match_message("this machine")


def test_similar_incidents_are_explained_and_real():
    res, q = isvc.find_similar(SCENARIO, "PKG-204", k=10)
    assert q == ["overheating", "vibration", "incorrect sealing"]
    assert res, "expected similar incidents for the PKG-204 scenario"
    for r in res:
        assert r.relevance >= isvc.MIN_RELEVANCE and r.reasons
        assert db.one("SELECT 1 FROM incidents WHERE incident_id=?", (r.incident["incident_id"],))
        assert set(r.symptom_overlap) <= set(q)
    # different failure types are represented, not five copies of one
    assert len({r.incident["failure_component"] for r in res}) >= 4


def test_scenario_incidents_exist_as_described():
    assert "inconsistent machine temperature" in isvc.get_incident("INC-062")["title"]
    assert "bearing" in isvc.get_incident("INC-087")["title"].lower()
    assert "lubrication" in isvc.get_incident("INC-104")["title"].lower()


def test_complaint_recurrence_rule_matches_sql():
    pat = csvc.patterns("PKG-204")
    rec = [f for f in pat["facts"] if f.label == "Recurring defect: Incorrect sealing"]
    assert rec, "SOP-QA-010 recurrence rule should trigger for PKG-204 sealing complaints"
    n = db.scalar("""SELECT COUNT(*) FROM quality_complaints WHERE associated_machine_id='PKG-204'
                     AND defect_category='Incorrect sealing' AND received_date >= ?""",
                   ((db.today() - __import__("datetime").timedelta(days=180)).isoformat(),))
    assert f"{n} complaints" in rec[0].value
    assert rec[0].note and "not evidence of causation" in rec[0].note


def test_complaint_links_distinguish_documented_from_cooccurrence():
    f = cd.incident_complaint_links("PKG-204")["facts"][0]
    assert "documented link" in f.value and f.note == cd.PATTERN_NOTE


def test_cross_domain_findings_are_traceable_patterns():
    ins = cd.machine_insights("PKG-204", ["vibration"])
    facts = [f for fs in ins["sections"].values() for f in fs]
    assert_refs_exist(facts)
    for f in facts:
        if f.source == Source.COMPUTED and "incident" in f.value:
            assert f.note or f.label.startswith(("Repeat", "Documented")), f"pattern without caveat: {f.label}"


def test_cross_domain_without_sensor_data_reports_missing():
    ins = cd.machine_insights("CTN-301", [])
    assert ins["sections"]["Condition monitoring ↔ incidents"][0].source == Source.MISSING


# ---- reranker
def test_reranker_runs_offline_and_improves_ranking():
    from copilot.retrieval import rerank as R
    from copilot.services import doc_qa
    assert R.available()
    hits = doc_qa.retrieve("How do I replace a bearing?", None)
    assert hits[0].meta["doc_id"] == "SOP-MNT-004" and hits[0].meta["section"].startswith("6. Procedure > 6.4")
    assert R.LAST.get("used") is True


def test_search_falls_back_to_hybrid_order_if_reranker_missing(monkeypatch):
    from copilot.retrieval import rerank as R
    from copilot.retrieval.hybrid import get_index
    hits = get_index("docs").search("bearing replacement", k=5)

    def broken(_name):
        raise RuntimeError("model not downloaded")
    monkeypatch.setattr(R, "_model", broken)
    assert [h.id for h in R.rerank("bearing replacement", list(hits), 3)] == [h.id for h in hits[:3]]


def test_identical_manual_sections_are_deduplicated():
    from copilot.retrieval.hybrid import get_index
    from copilot.services import doc_qa
    hits = get_index("docs").search("What are the vibration zones and limits?", k=15)
    out = doc_qa.dedupe_manual_sections(hits)
    manual_sections = [h.meta["section"] for h in out if h.meta["doc_type"] == "Equipment Manual"]
    assert len(manual_sections) == len(set(manual_sections)) and len(out) < len(hits)

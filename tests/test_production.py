"""Trust: production numbers are computed by SQL from shift records and parsed deterministically."""
import re
from datetime import timedelta

import pytest

from copilot import db
from copilot.chat import agent
from copilot.chat.tools import ChatState, production_report
from copilot.services import production as P

TODAY = db.today()
YEST = TODAY - timedelta(days=1)


def _sql_good(day, machine=None, unit=None):
    sql, p = "SELECT SUM(units_good) FROM production_runs WHERE prod_date=?", [day.isoformat()]
    if machine:
        sql, p = sql + " AND machine_id=?", p + [machine]
    if unit:
        sql, p = sql + " AND unit=?", p + [unit]
    return db.scalar(sql, p) or 0


@pytest.mark.parametrize("q,label_start,metric,group", [
    ("how many medicines were produced yesterday?", "yesterday", "good", "none"),
    ("production on 20 nov", None, "good", "none"),
    ("what was the OEE of the tablet press last month?", "last month", "oee", "none"),
    ("which machine had the most downtime last month?", "last month", "downtime", "machine"),
    ("reject rate by shift in November", "November", "reject_rate", "shift"),
    ("compare the output of all machines last week", "last week", "good", "machine"),
    ("daily output of Sachet Packing Machine 4 for the last 14 days", "the last 14 days", "good", "day"),
])
def test_question_parsing(q, label_start, metric, group):
    s = P.parse(q)
    assert s.metric == metric and s.group_by == group
    if label_start:
        assert s.label.startswith(label_start)


def test_compare_this_week_uses_same_weekdays_last_week():
    s = P.parse("how much did we produce this week compared to last week?")
    assert s.label.startswith("this week") and s.compare
    ps, pe, what = P.previous_period(s, "this week compared to last week")
    assert (s.start - ps).days == 7 and what == "the same days last week"


def test_yesterday_totals_match_sql_per_unit():
    r = production_report(ChatState(), "how many medicine packs did we produce yesterday?")
    day = db.scalar("SELECT MAX(prod_date) FROM production_runs")
    assert day == YEST.isoformat()
    for unit in ("sachets", "blister strips", "tablets", "capsules", "cartons"):
        assert f"{_sql_good(YEST, unit=unit):,} {unit}" in r.text
    packs = _sql_good(YEST, unit="sachets") + _sql_good(YEST, unit="blister strips")
    assert f"{packs:,} medicine packs" in r.text


def test_target_check_is_correct():
    got = _sql_good(YEST, unit="sachets")
    r = production_report(ChatState(), "did we pack more than 70000 sachets yesterday?")
    assert ("✅ **Yes**" in r.text) == (got >= 70000) and f"{got:,} sachets" in r.text


def test_machine_comparison_lists_each_machine():
    r = production_report(ChatState(), "compare production of sachet machine 1 and packing machine 4 last week")
    assert "Sachet Packing Machine 1 (PKG-201)" in r.text and "Sachet Packing Machine 4 (PKG-204)" in r.text
    assert r.plot and r.plot["kind"] == "bar"


def test_no_data_for_today_is_said_honestly():
    r = production_report(ChatState(), "how much did we produce today?")
    assert "no complete data" in r.text


def test_scenario_visible_in_production_data():
    rows = db.rows("""SELECT prod_date, 100.0 * SUM(units_rejected) / SUM(units_produced) rr FROM production_runs
                      WHERE machine_id='PKG-204' AND prod_date >= ? GROUP BY 1""", ((TODAY - timedelta(days=5)).isoformat(),))
    assert rows and all(r["rr"] >= 2.5 for r in rows)


def test_production_question_routes_without_llm():
    assert agent.answer("How many medicine packs did we produce yesterday?", ChatState(), use_llm=False).steps[0].tool \
        == "production_report"


def test_doc_answer_has_plain_citations():
    from copilot.chat.tools import doc_display_name, section_display
    meta = {"doc_type": "Equipment Manual", "doc_id": "MAN-BLS-100", "title": "x", "section": "5. Operation > 5.2 Starting the machine"}
    assert doc_display_name(meta) == "Manual for Blister Packing Machine 1"
    assert section_display(meta) == "Section 5.2 Starting the machine"
    meta2 = {"doc_type": "Equipment Manual", "doc_id": "MAN-FFS-200", "title": "x", "section": "5B. Overheating - Guidance"}
    assert doc_display_name(meta2) == "Manual for Sachet Packing Machines 1, 2 and 4"


@pytest.mark.llm
def test_operating_answer_is_plain_and_complete():
    a = agent.answer("can you tell me how to operate Blister Packing Machine 1?", ChatState())
    text = a.steps[0].result.text
    assert a.steps[0].tool == "ask_documents" and "**Sources**" in text and "Manual for Blister Packing Machine 1" in text
    assert not re.search(r"MAN-BLS-100 \d", text)            # no cryptic "MAN-BLS-100 5.2" codes in the answer
    assert "Operate the machine only if you are trained" in text


@pytest.mark.parametrize("q,day", [
    ("What was the temperature of Sachet Packing Machine 4 on 20 November?", "2026-11-20"),
    ("production of packing machine 4 on 25 nov", "2026-11-25"),
    ("vibration of machine 2 on 2026-11-18", "2026-11-18"),
])
def test_specific_day_is_not_confused_with_machine_numbers(q, day):
    start, end, _ = P.parse_period(q)
    assert start.isoformat() == end.isoformat() == day


def test_sensor_question_for_a_date_returns_that_days_stored_reading():
    from copilot.chat.tools import sensor_readings
    r = sensor_readings(ChatState(), "PKG-204", question="temperature of Sachet Packing Machine 4 on 20 November")
    row = db.one("SELECT * FROM condition_readings WHERE machine_id='PKG-204' AND reading_date='2026-11-20'")
    assert "20 Nov 2026" in r.text and f"maximum {row['max_temp_c']} C" in r.text
    assert f"{row['vibration_mm_s']} mm/s" in r.text


def test_sensor_question_outside_stored_history_says_so():
    from copilot.chat.tools import sensor_readings
    r = sensor_readings(ChatState(), "TPR-601", question="vibration of the tablet press on 5 March 2023")
    assert "no sensor readings" in r.text and "stored from" in r.text


@pytest.mark.parametrize("q,day", [("production on date 01-12-2026", "2026-12-01"), ("output on 25/11/2026", "2026-11-25"),
                                   ("rejects on 20.11.2026", "2026-11-20")])
def test_day_first_numeric_dates(q, day):
    start, end, _ = P.parse_period(q)
    assert start.isoformat() == end.isoformat() == day

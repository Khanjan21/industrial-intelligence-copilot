"""Medicines Inquiry: separate database, numbers consistent with the plant, read-only custom SQL."""
import sqlite3

import pytest

from copilot import db
from copilot import medicines as M


def test_separate_database_with_expected_tables():
    assert M.MED_DB.name == "medicines.db" and M.MED_DB.exists()
    tables = {r["name"] for r in M.rows("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"medicines", "daily_production", "monthly_plan", "batches", "meta"} <= tables
    assert M.today() == db.today()                       # same "data as of" date as the plant copilot


def test_yesterday_matches_plant_production_records():
    y = (M.today() - __import__("datetime").timedelta(days=1)).isoformat()
    med = M.rows("SELECT SUM(good_packs) g FROM daily_production WHERE prod_date=?", (y,))[0]["g"]
    plant = db.scalar("""SELECT SUM(units_good) FROM production_runs WHERE prod_date=?
                         AND unit IN ('sachets','blister strips')""", (y,))
    assert med == plant


def test_production_vs_target_numbers_match_sql():
    r = M.production_vs_target("How many packs did we produce yesterday and what was the target?")
    y = (M.today() - __import__("datetime").timedelta(days=1)).isoformat()
    t = M.rows("SELECT SUM(target_packs) t, SUM(good_packs) g FROM daily_production WHERE prod_date=?", (y,))[0]
    assert f"**{t['g']:,} good packs** against a target of **{t['t']:,}**" in r.text
    assert ("✅" in r.text or "❌" in r.text)


@pytest.mark.parametrize("q,expected", [
    ("tell me about ORS kids", ["PRD-ORS-4"]), ("paracetamol 500 tablets", ["PRD-PAR-500"]),
    ("amoxyl", ["PRD-AMX-250"]), ("ORS 21 g", ["PRD-ORS-21"]), ("blood pressure", [])])
def test_medicine_name_resolution(q, expected):
    assert M.find_medicines(q) == expected


def test_catalogue_and_filters():
    assert "10 medicines" in M.catalogue("what medicines do we produce").text
    rx = M.catalogue("which medicines need a prescription?")
    assert "3 of our 10 medicines" in rx.text and "Amoxyl" in rx.text


def test_batch_lookup_rejected_and_counts():
    r = M.batch_lookup("Which batches were rejected?")
    n = M.rows("SELECT COUNT(*) n FROM batches WHERE qc_status='Rejected'")[0]["n"]
    assert f"I found **{n:,} batch(es)**" in r.text and "Rejected:" in r.text
    r2 = M.batch_lookup("How many batches of each medicine did we make last month?")
    assert r2.tables[0][0] == "Batches per medicine"


@pytest.mark.parametrize("sql", ["DELETE FROM batches", "SELECT 1; DROP TABLE batches", "PRAGMA table_info(batches)",
                                 "UPDATE batches SET yield_pct=0", "ATTACH DATABASE 'x.db' AS x"])
def test_custom_sql_is_read_only(sql):
    with pytest.raises((ValueError, sqlite3.Error)):
        M.run_readonly(sql)


def test_unrelated_question_is_refused_without_llm():
    r = M.answer("tell me a joke", use_llm=False)
    assert r.tool == "none" and r.text == M.OUT_OF_SCOPE


@pytest.mark.llm
@pytest.mark.parametrize("q,tool", [
    ("What all types of medicines do we produce?", "catalogue"),
    ("Did we meet yesterday's target?", "production_vs_target"),
    ("What was the total good packs per month in 2026?", "production_vs_target"),
    ("Which batches expire in the next 6 months?", "batch_lookup"),
    ("What is the average yield per medicine in 2026?", "custom_query"),
    ("Who is the prime minister of India?", "none"),
])
def test_medicine_routing(q, tool):
    assert M.answer(q).tool == tool


def test_medicines_db_keeps_only_last_30_days():
    from datetime import timedelta
    assert M.data_from() == M.today() - timedelta(days=30)
    assert M.rows("SELECT MIN(prod_date) d FROM daily_production")[0]["d"] >= M.data_from().isoformat()
    assert M.rows("SELECT MIN(manufacturing_date) d FROM batches")[0]["d"] >= M.data_from().isoformat()
    r = M.production_vs_target("How much did we produce in March 2026?")
    assert "last 30 days" in r.text and "Plant Copilot" in r.text


def test_day_first_date_and_explained_answer():
    r = M.answer("Which medicines did we produced on date 01-12-2026", use_llm=False)
    assert r.tool == "production_vs_target" and "Tue 01 Dec 2026" in r.text
    n = M.rows("SELECT COUNT(DISTINCT medicine_id) n FROM daily_production WHERE prod_date='2026-12-01'")[0]["n"]
    assert f"**{n} medicines were produced:**" in r.text


def test_batch_answers_explain_in_words():
    r = M.batch_lookup("Which batches expire first?")
    first = M.rows("SELECT batch_no, expiry_date FROM batches ORDER BY expiry_date, batch_no LIMIT 1")[0]
    assert f"The first to expire is batch **{first['batch_no']}**" in r.text and "QC status:" in r.text
    none = M.batch_lookup("Which batches expire in the next 6 months?")
    assert "No batches expire before" in none.text and "shelf life" in none.text

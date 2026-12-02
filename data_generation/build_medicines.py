"""Build the separate Medicines Inquiry database (data/medicines.db).

A medicine-centric view for planning / production / QA questions: catalogue, daily
production against target, monthly plan and batch records. Derived from the plant's
production and batch records so both chatbots report the same numbers.

Usage:  python -m data_generation.build_medicines     (run after build_dataset)
"""
from __future__ import annotations

import random
import sqlite3
from collections import defaultdict
from datetime import date, timedelta

from .config import COMPANY_NAME, DATA_DIR, DB_PATH, SEED

MED_DB = DATA_DIR / "medicines.db"
WINDOW_DAYS = 30          # the Medicines Inquiry keeps a rolling window of recent data

# product_code -> catalogue details (fictitious brand names)
CATALOGUE = {
    "PRD-ORS-21": ("XYZ Hydra ORS", "Oral Rehydration Salts", "21 g", "Oral powder", "Sachet", "1 sachet of 21 g",
                   "Electrolyte replenisher", "OTC", "Store below 30 C, dry place", 24),
    "PRD-ORS-4": ("XYZ Hydra ORS Kids", "Oral Rehydration Salts (Paediatric)", "4.2 g", "Oral powder", "Sachet",
                  "1 sachet of 4.2 g", "Electrolyte replenisher", "OTC", "Store below 30 C, dry place", 24),
    "PRD-PAR-SP": ("XYZ Paracool Granules", "Paracetamol", "500 mg", "Oral granules", "Sachet", "1 sachet",
                   "Analgesic / antipyretic", "OTC", "Store below 25 C", 36),
    "PRD-ELC-SP": ("XYZ Energize", "Electrolyte energy powder", "50 g", "Oral powder", "Sachet", "1 sachet of 50 g",
                   "Electrolyte / energy supplement", "OTC", "Store below 30 C, dry place", 18),
    "PRD-VTC-SP": ("XYZ C-Fizz", "Vitamin C (Ascorbic acid)", "1000 mg", "Effervescent powder", "Sachet", "1 sachet",
                   "Vitamin supplement", "OTC", "Store below 25 C, protect from moisture", 24),
    "PRD-PAR-500": ("XYZ Paracool 500", "Paracetamol", "500 mg", "Tablet", "Blister", "1 strip of 10 tablets",
                    "Analgesic / antipyretic", "OTC", "Store below 25 C", 36),
    "PRD-CET-10": ("XYZ Cetrizen", "Cetirizine", "10 mg", "Tablet", "Blister", "1 strip of 10 tablets",
                   "Antihistamine (anti-allergy)", "OTC", "Store below 25 C", 36),
    "PRD-AML-5": ("XYZ Amlopress 5", "Amlodipine", "5 mg", "Tablet", "Blister", "1 strip of 10 tablets",
                  "Antihypertensive (blood pressure)", "Rx", "Store below 25 C, protect from light", 36),
    "PRD-AMX-250": ("XYZ Amoxyl 250", "Amoxicillin", "250 mg", "Capsule", "Blister", "1 strip of 10 capsules",
                    "Antibiotic", "Rx", "Store below 25 C", 24),
    "PRD-OMP-20": ("XYZ Omegard 20", "Omeprazole", "20 mg", "Gastro-resistant capsule", "Blister (Alu-Alu)",
                   "1 strip of 10 capsules", "Antacid / proton pump inhibitor", "Rx", "Store below 25 C, protect from moisture", 24),
}

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE medicines (
    medicine_id TEXT PRIMARY KEY, brand_name TEXT, generic_name TEXT, strength TEXT, dosage_form TEXT,
    pack_type TEXT, pack_description TEXT, therapeutic_category TEXT, prescription_type TEXT,
    storage TEXT, shelf_life_months INTEGER, packing_line TEXT);
CREATE TABLE daily_production (
    prod_date TEXT, medicine_id TEXT REFERENCES medicines(medicine_id), packing_machine TEXT,
    target_packs INTEGER, produced_packs INTEGER, rejected_packs INTEGER, good_packs INTEGER,
    achievement_pct REAL, downtime_hours REAL, PRIMARY KEY (prod_date, medicine_id, packing_machine));
CREATE TABLE monthly_plan (
    month TEXT, medicine_id TEXT REFERENCES medicines(medicine_id), target_packs INTEGER, actual_good_packs INTEGER,
    achievement_pct REAL, PRIMARY KEY (month, medicine_id));
CREATE TABLE batches (
    batch_no TEXT PRIMARY KEY, medicine_id TEXT REFERENCES medicines(medicine_id), packing_machine TEXT,
    manufacturing_date TEXT, expiry_date TEXT, batch_size_packs INTEGER, packs_rejected INTEGER,
    packs_released INTEGER, yield_pct REAL, qc_status TEXT, release_date TEXT);
CREATE INDEX ix_dp_date ON daily_production(prod_date);
CREATE INDEX ix_b_med ON batches(medicine_id, manufacturing_date);
"""


def build():
    rng = random.Random(SEED + 7)
    src = sqlite3.connect(DB_PATH)
    src.row_factory = sqlite3.Row
    ref = src.execute("SELECT value FROM meta WHERE key='reference_date'").fetchone()[0]
    data_from = (date.fromisoformat(ref) - timedelta(days=WINDOW_DAYS)).isoformat()
    lines = {r["machine_id"]: r["line_name"] for r in src.execute(
        "SELECT m.machine_id, l.line_name FROM machines m JOIN production_lines l USING(line_id)")}
    if MED_DB.exists():
        MED_DB.unlink()
    con = sqlite3.connect(MED_DB)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO meta VALUES (?,?)", [("reference_date", ref), ("company", COMPANY_NAME),
                                                      ("data_from", data_from), ("window_days", str(WINDOW_DAYS)),
                                                      ("unit", "packs: 1 sachet or 1 blister strip")])
    line_of = {}
    for r in src.execute("SELECT DISTINCT product_code, packing_machine_id FROM batches"):
        line_of.setdefault(r["product_code"], set()).add(lines[r["packing_machine_id"]])
    con.executemany("INSERT INTO medicines VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(pc, *c, ", ".join(sorted(line_of.get(pc, [])))) for pc, c in CATALOGUE.items()])

    # daily production per medicine (primary packing machines only: sachets and blister strips = packs)
    rows = src.execute("""SELECT prod_date, product_code, machine_id, SUM(units_produced) produced,
                                 SUM(units_rejected) rejected, SUM(units_good) good, SUM(downtime_minutes) down,
                                 SUM(planned_minutes * ideal_rate_per_min) ideal
                          FROM production_runs WHERE unit IN ('sachets', 'blister strips') AND prod_date >= ?
                          GROUP BY prod_date, product_code, machine_id""", (data_from,)).fetchall()
    daily, monthly = [], defaultdict(lambda: [0, 0])
    for r in rows:
        target = int(round(r["ideal"] * rng.uniform(0.86, 0.9) / 100) * 100)     # plan = ~88% of ideal capacity
        daily.append((r["prod_date"], r["product_code"], r["machine_id"], target, r["produced"], r["rejected"],
                      r["good"], round(100 * r["good"] / target, 1), round(r["down"] / 60, 1)))
        key = (r["prod_date"][:7], r["product_code"])
        monthly[key][0] += target
        monthly[key][1] += r["good"]
    con.executemany("INSERT INTO daily_production VALUES (?,?,?,?,?,?,?,?,?)", daily)
    con.executemany("INSERT INTO monthly_plan VALUES (?,?,?,?,?)",
                    [(m, pc, t, a, round(100 * a / t, 1)) for (m, pc), (t, a) in sorted(monthly.items())])

    # batches (from plant batch records) with expiry, yield and QC release
    shelf = {pc: c[-1] for pc, c in CATALOGUE.items()}
    out = []
    for b in src.execute("""SELECT batch_no, product_code, packing_machine_id, packing_date, quantity_packed,
                                   quantity_rejected, status FROM batches WHERE product_code IN (%s)
                            AND packing_date >= ?""" % ",".join("?" * len(CATALOGUE)), list(CATALOGUE) + [data_from]):
        mfg = date.fromisoformat(b["packing_date"])
        y, mth = divmod(mfg.month - 1 + shelf[b["product_code"]], 12)
        expiry = date(mfg.year + y, mth + 1, 1) - timedelta(days=1)                # end of month, like real labels
        released = b["quantity_packed"] - b["quantity_rejected"]
        status = {"Released": "Released", "Rejected": "Rejected", "Under QA Review": "Under QC review"}[b["status"]]
        rel_date = (mfg + timedelta(days=rng.randint(3, 9))).isoformat() if status == "Released" else None
        out.append((b["batch_no"], b["product_code"], b["packing_machine_id"], mfg.isoformat(), expiry.isoformat(),
                    b["quantity_packed"], b["quantity_rejected"], released if status == "Released" else 0,
                    round(100 * released / b["quantity_packed"], 2), status, rel_date))
    con.executemany("INSERT INTO batches VALUES (?,?,?,?,?,?,?,?,?,?,?)", out)
    con.commit()
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("medicines", "daily_production", "monthly_plan", "batches")}
    con.close()
    src.close()
    print(f"Medicines database: {MED_DB}  (last {WINDOW_DAYS} days: {data_from} to {ref})")
    for t, n in counts.items():
        print(f"  {t:<18}{n:>7,}")


if __name__ == "__main__":
    build()

"""SQLite schema + writer + CSV export."""
from __future__ import annotations

import csv
import sqlite3
from datetime import date
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE companies (
    company_id TEXT PRIMARY KEY, company_name TEXT NOT NULL, industry TEXT, headquarters TEXT);

CREATE TABLE plants (
    plant_id TEXT PRIMARY KEY, company_id TEXT REFERENCES companies(company_id), plant_name TEXT NOT NULL,
    location TEXT);

CREATE TABLE production_lines (
    line_id TEXT PRIMARY KEY, plant_id TEXT REFERENCES plants(plant_id), line_name TEXT, area TEXT);

CREATE TABLE machine_types (
    type_code TEXT PRIMARY KEY, type_name TEXT, category TEXT, manufacturer TEXT, model TEXT, manual_doc_id TEXT);

CREATE TABLE machines (
    machine_id TEXT PRIMARY KEY, machine_name TEXT, type_code TEXT REFERENCES machine_types(type_code),
    machine_type TEXT, manufacturer TEXT, model TEXT, serial_no TEXT,
    line_id TEXT REFERENCES production_lines(line_id), install_date TEXT, criticality TEXT,
    status TEXT, pm_frequency_days INTEGER, manual_doc_id TEXT, notes TEXT);

CREATE TABLE technicians (
    technician_id TEXT PRIMARY KEY, name TEXT, role TEXT, shift TEXT, specialization TEXT);

CREATE TABLE parts (
    part_no TEXT PRIMARY KEY, description TEXT, category TEXT, applicable_machine_types TEXT,
    unit_cost_inr REAL, typical_life_hours INTEGER);

CREATE TABLE documents (
    doc_id TEXT PRIMARY KEY, title TEXT, doc_type TEXT, applicable_machine_types TEXT, version TEXT,
    effective_date TEXT, owner_department TEXT, status TEXT, file_path TEXT, page_count INTEGER);

CREATE TABLE incidents (
    incident_id TEXT PRIMARY KEY, machine_id TEXT REFERENCES machines(machine_id), reported_date TEXT,
    shift TEXT, reported_by TEXT, title TEXT, description TEXT, symptoms TEXT, failure_component TEXT,
    severity TEXT, downtime_hours REAL, technician_observations TEXT, root_cause TEXT, cause_category TEXT,
    root_cause_status TEXT, failure_code TEXT, corrective_action_summary TEXT, status TEXT, closed_date TEXT,
    related_doc_ids TEXT);

CREATE TABLE corrective_actions (
    ca_id TEXT PRIMARY KEY, incident_id TEXT REFERENCES incidents(incident_id),
    machine_id TEXT REFERENCES machines(machine_id), action_type TEXT, description TEXT,
    owner_id TEXT REFERENCES technicians(technician_id), raised_date TEXT, target_date TEXT,
    completion_date TEXT, status TEXT, effectiveness TEXT, recurrence_within_90d TEXT, verification_notes TEXT);

CREATE TABLE maintenance_records (
    mr_id TEXT PRIMARY KEY, work_order_no TEXT, machine_id TEXT REFERENCES machines(machine_id),
    date TEXT, maintenance_type TEXT, technician_id TEXT REFERENCES technicians(technician_id),
    duration_hours REAL, summary TEXT, observations TEXT, status TEXT, next_due_date TEXT,
    linked_incident_id TEXT REFERENCES incidents(incident_id));

CREATE TABLE maintenance_activities (
    activity_id INTEGER PRIMARY KEY, mr_id TEXT REFERENCES maintenance_records(mr_id), activity TEXT, result TEXT);

CREATE TABLE parts_replaced (
    id INTEGER PRIMARY KEY AUTOINCREMENT, mr_id TEXT REFERENCES maintenance_records(mr_id),
    part_no TEXT REFERENCES parts(part_no), quantity INTEGER, reason TEXT);

CREATE TABLE maintenance_schedule (
    schedule_id TEXT PRIMARY KEY, machine_id TEXT REFERENCES machines(machine_id), task TEXT,
    frequency_days INTEGER, last_done_date TEXT, next_due_date TEXT, status TEXT, procedure_doc_id TEXT);

CREATE TABLE condition_readings (
    machine_id TEXT REFERENCES machines(machine_id), reading_date TEXT, avg_temp_c REAL, max_temp_c REAL,
    vibration_mm_s REAL, sealing_temp_c REAL, speed_per_min INTEGER, alarm_count INTEGER,
    PRIMARY KEY (machine_id, reading_date));

CREATE TABLE products (
    product_code TEXT PRIMARY KEY, product_name TEXT, dosage_form TEXT, pack_type TEXT);

CREATE TABLE batches (
    batch_no TEXT PRIMARY KEY, product_code TEXT REFERENCES products(product_code), packing_date TEXT,
    packing_machine_id TEXT REFERENCES machines(machine_id), line_id TEXT, quantity_packed INTEGER,
    quantity_rejected INTEGER, status TEXT);

CREATE TABLE batch_equipment (
    batch_no TEXT REFERENCES batches(batch_no), stage TEXT, machine_id TEXT REFERENCES machines(machine_id),
    stage_date TEXT, PRIMARY KEY (batch_no, stage));

CREATE TABLE quality_complaints (
    complaint_id TEXT PRIMARY KEY, received_date TEXT, source TEXT, customer_location TEXT,
    product_code TEXT REFERENCES products(product_code), batch_no TEXT REFERENCES batches(batch_no),
    associated_machine_id TEXT REFERENCES machines(machine_id), defect_category TEXT, description TEXT,
    severity TEXT, quantity_affected INTEGER, assigned_to TEXT, investigation_status TEXT,
    investigation_finding TEXT, root_cause_category TEXT,
    linked_incident_id TEXT REFERENCES incidents(incident_id), capa_ref TEXT, closed_date TEXT);

CREATE TABLE production_runs (
    run_id INTEGER PRIMARY KEY, prod_date TEXT, shift TEXT, machine_id TEXT REFERENCES machines(machine_id),
    product_code TEXT REFERENCES products(product_code), batch_no TEXT, planned_minutes INTEGER,
    downtime_minutes INTEGER, run_minutes INTEGER, ideal_rate_per_min REAL, units_produced INTEGER,
    units_rejected INTEGER, units_good INTEGER, unit TEXT);

CREATE INDEX ix_prod_date ON production_runs(prod_date, machine_id);
CREATE INDEX ix_inc_machine ON incidents(machine_id, reported_date);
CREATE INDEX ix_mr_machine ON maintenance_records(machine_id, date);
CREATE INDEX ix_act_mr ON maintenance_activities(mr_id);
CREATE INDEX ix_parts_mr ON parts_replaced(mr_id);
CREATE INDEX ix_ca_inc ON corrective_actions(incident_id);
CREATE INDEX ix_qc_machine ON quality_complaints(associated_machine_id, received_date);
CREATE INDEX ix_qc_batch ON quality_complaints(batch_no);
CREATE INDEX ix_be_machine ON batch_equipment(machine_id);
CREATE INDEX ix_batch_machine ON batches(packing_machine_id, packing_date);
"""

TABLE_ORDER = ["meta", "companies", "plants", "production_lines", "machine_types", "machines", "technicians", "parts", "documents",
               "incidents", "corrective_actions", "maintenance_records", "maintenance_activities",
               "parts_replaced", "maintenance_schedule", "condition_readings", "products", "batches",
               "batch_equipment", "quality_complaints", "production_runs"]


def _clean(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if k.startswith("_"):
            continue
        out[k] = v.isoformat() if isinstance(v, date) else v
    return out


def write(db_path: Path, csv_dir: Path, tables: dict[str, list[dict]]):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    csv_dir.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    for name in TABLE_ORDER:
        rows = [_clean(r) for r in tables[name]]
        if not rows:
            continue
        cols = list(rows[0].keys())
        con.executemany(f"INSERT INTO {name} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [tuple(r.get(c) for c in cols) for r in rows])
        with open(csv_dir / f"{name}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    con.commit()
    bad = con.execute("PRAGMA foreign_key_check").fetchall()
    con.close()
    if bad:
        raise RuntimeError(f"Foreign key violations: {bad[:10]}")

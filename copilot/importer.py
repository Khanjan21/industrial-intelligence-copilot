"""Import new data from CSV into the local databases (validate -> preview -> save -> audit log).

Supported datasets are the numeric ones the chatbots answer from directly, so answers update
immediately: sensor readings and production shift records (plant), daily production vs target and
batches (medicines). Re-importing the same key (machine+date, batch number...) updates the row.
Every import is recorded in an import_log table (who, when, file, rows) as an audit trail.
"""
from __future__ import annotations

import io
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd

from . import config as cfg
from . import db

MED_DB = cfg.DATA_DIR / "medicines.db"


@dataclass
class Dataset:
    key: str
    label: str
    assistant: str          # "plant" or "medicines"
    db_path: object
    columns: dict           # column -> "date" | "int" | "float" | "text" | "shift" | "status"
    optional: tuple
    help: str
    example: list


DATASETS = {
    "sensor": Dataset("sensor", "Sensor readings (one row per machine per day)", "plant", cfg.DB_PATH,
                      {"reading_date": "date", "machine_id": "machine", "avg_temp_c": "float", "max_temp_c": "float",
                       "vibration_mm_s": "float"},
                      ("sealing_temp_c", "speed_per_min", "alarm_count"),
                      "Daily condition-monitoring readings. Same machine + date again = update.",
                      [{"reading_date": "03-12-2026", "machine_id": "PKG-204", "avg_temp_c": 57.5, "max_temp_c": 61.0,
                        "vibration_mm_s": 5.8, "sealing_temp_c": 163.0, "speed_per_min": 52, "alarm_count": 7}]),
    "production": Dataset("production", "Production shift records (one row per machine per shift)", "plant", cfg.DB_PATH,
                          {"prod_date": "date", "shift": "shift", "machine_id": "machine", "units_produced": "int",
                           "units_rejected": "int", "downtime_minutes": "int"},
                          ("product_code", "batch_no"),
                          "Output per shift (A, B or C). Same machine + date + shift again = update.",
                          [{"prod_date": "03-12-2026", "shift": "A", "machine_id": "PKG-204", "units_produced": 21000,
                            "units_rejected": 900, "downtime_minutes": 35, "product_code": "PRD-ORS-21", "batch_no": ""}]),
    "med_daily": Dataset("med_daily", "Daily production vs target (one row per medicine per day)", "medicines", MED_DB,
                         {"prod_date": "date", "medicine_id": "medicine", "packing_machine": "machine",
                          "target_packs": "int", "produced_packs": "int", "rejected_packs": "int"},
                         ("downtime_hours",),
                         "Packs produced against the plan. Same date + medicine + machine again = update.",
                         [{"prod_date": "03-12-2026", "medicine_id": "PRD-ORS-21", "packing_machine": "PKG-201",
                           "target_packs": 70000, "produced_packs": 66500, "rejected_packs": 600, "downtime_hours": 0.8}]),
    "med_batches": Dataset("med_batches", "Batches", "medicines", MED_DB,
                           {"batch_no": "text", "medicine_id": "medicine", "packing_machine": "machine",
                            "manufacturing_date": "date", "expiry_date": "date", "batch_size_packs": "int",
                            "packs_rejected": "int", "qc_status": "status"},
                           ("release_date",),
                           "Batch records. Same batch number again = update.",
                           [{"batch_no": "ORS21-26999", "medicine_id": "PRD-ORS-21", "packing_machine": "PKG-201",
                             "manufacturing_date": "03-12-2026", "expiry_date": "30-11-2028", "batch_size_packs": 60000,
                             "packs_rejected": 400, "qc_status": "Under QC review", "release_date": ""}]),
}
DATASETS["incidents"] = Dataset(
    "incidents", "Incidents / breakdowns", "plant", cfg.DB_PATH,
    {"machine_id": "machine", "reported_date": "date", "title": "text", "description": "text",
     "severity": "choice:High|Medium|Low", "status": "choice:Open|Under Investigation|Closed"},
    ("incident_id", "symptoms", "failure_component", "technician_observations", "root_cause", "root_cause_status",
     "downtime_hours", "corrective_action_summary", "shift", "reported_by"),
    "Leave incident_id empty to get the next number. Symptoms are recognised from the text if left empty. "
    "New incidents are added to the similar-incident search immediately.",
    [{"machine_id": "PKG-204", "reported_date": "03-12-2026", "title": "Drive end bearing running hot",
      "description": "Drive end bearing of the sachet machine is hot and noisy; vibration high during the morning shift.",
      "severity": "High", "status": "Open", "incident_id": "", "symptoms": "", "failure_component": "Main drive bearing",
      "technician_observations": "Bearing housing hot to touch; grinding noise.", "root_cause": "",
      "root_cause_status": "", "downtime_hours": 2.5, "corrective_action_summary": "", "shift": "A",
      "reported_by": "Line Supervisor"}])
DATASETS["complaints"] = Dataset(
    "complaints", "Quality complaints", "plant", cfg.DB_PATH,
    {"received_date": "date", "product_code": "product", "defect_category": "text", "description": "text",
     "severity": "choice:Critical|Major|Minor", "investigation_status": "choice:Open|Under Investigation|Closed"},
    ("complaint_id", "batch_no", "associated_machine_id", "source", "customer_location", "quantity_affected",
     "investigation_finding", "root_cause_category", "linked_incident_id"),
    "Leave complaint_id empty to get the next number. If you give a batch number, the machine that packed it is "
    "filled in automatically. New complaints are added to the complaint search immediately.",
    [{"received_date": "03-12-2026", "product_code": "PRD-ORS-21", "defect_category": "Incorrect sealing",
      "description": "Pharmacist reports several sachets with open side seals.", "severity": "Major",
      "investigation_status": "Open", "complaint_id": "", "batch_no": "", "associated_machine_id": "PKG-204",
      "source": "Pharmacist", "customer_location": "Hyderabad", "quantity_affected": 12, "investigation_finding": "",
      "root_cause_category": "", "linked_incident_id": ""}])
QC_STATUSES = ("Released", "Rejected", "Under QC review")
DOC_TYPES = ("Equipment Manual", "Standard Operating Procedure", "Work Instruction", "Other document")
DOC_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")


def datasets_for(assistant: str) -> list[Dataset]:
    return [d for d in DATASETS.values() if d.assistant == assistant]


def template_csv(key: str) -> bytes:
    d = DATASETS[key]
    return pd.DataFrame(d.example, columns=list(d.columns) + list(d.optional)).to_csv(index=False).encode()


def _parse_date(v) -> str | None:
    s = str(v).strip()
    for pat, order in ((r"(\d{4})-(\d{1,2})-(\d{1,2})", "ymd"), (r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", "dmy")):
        m = re.fullmatch(pat, s)
        if m:
            y, mo, d = (m[1], m[2], m[3]) if order == "ymd" else (m[3], m[2], m[1])
            try:
                return date(int(y), int(mo), int(d)).isoformat()
            except ValueError:
                return None
    return None


def validate(key: str, raw: bytes) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (valid rows ready to save, rejected rows with a 'problem' column)."""
    d = DATASETS[key]
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False)
    except Exception as e:  # noqa: BLE001
        return pd.DataFrame(), pd.DataFrame([{"problem": f"Could not read the CSV file: {e}"}])
    df.columns = [c.strip().lower() for c in df.columns]
    missing = [c for c in d.columns if c not in df.columns]
    if missing:
        return pd.DataFrame(), pd.DataFrame([{"problem": "Missing column(s): " + ", ".join(missing)}])
    machines = {m["machine_id"] for m in db.rows("SELECT machine_id FROM machines")}
    products = {p["product_code"] for p in db.rows("SELECT product_code FROM products")}
    batches = {b["batch_no"]: b["packing_machine_id"] for b in db.rows("SELECT batch_no, packing_machine_id FROM batches")}
    incidents = {i["incident_id"] for i in db.rows("SELECT incident_id FROM incidents")}
    medicines = set()
    if MED_DB.exists():
        mc = sqlite3.connect(MED_DB)
        medicines = {r[0] for r in mc.execute("SELECT medicine_id FROM medicines")}
        mc.close()
    good, bad = [], []
    for i, row in df.iterrows():
        rec, problems = {}, []
        for col, kind in {**d.columns, **{o: "opt" for o in d.optional}}.items():
            v = str(row.get(col, "")).strip()
            if kind == "opt":
                rec[col] = v or None
            elif kind == "date":
                rec[col] = _parse_date(v)
                if not rec[col]:
                    problems.append(f"{col}: '{v}' is not a date (use DD-MM-YYYY or YYYY-MM-DD)")
            elif kind in ("int", "float"):
                try:
                    num = float(v)
                    if num < 0:
                        raise ValueError
                    rec[col] = int(round(num)) if kind == "int" else round(num, 2)
                except ValueError:
                    problems.append(f"{col}: '{v}' must be a number of 0 or more")
            elif kind == "machine":
                rec[col] = v.upper()
                if rec[col] not in machines:
                    problems.append(f"{col}: machine '{v}' does not exist")
            elif kind == "medicine":
                rec[col] = v.upper()
                if rec[col] not in medicines:
                    problems.append(f"{col}: medicine '{v}' does not exist")
            elif kind == "shift":
                rec[col] = v.upper()
                if rec[col] not in ("A", "B", "C"):
                    problems.append(f"{col}: shift must be A, B or C")
            elif kind.startswith("choice:"):
                options = kind.split(":", 1)[1].split("|")
                rec[col] = next((o for o in options if o.lower() == v.lower()), None)
                if not rec[col]:
                    problems.append(f"{col}: must be one of {', '.join(options)}")
            elif kind == "product":
                rec[col] = v.upper()
                if rec[col] not in products:
                    problems.append(f"{col}: product '{v}' does not exist")
            elif kind == "status":
                match = next((s for s in QC_STATUSES if s.lower() == v.lower()), None)
                rec[col] = match
                if not match:
                    problems.append(f"{col}: must be one of {', '.join(QC_STATUSES)}")
            else:
                rec[col] = v
                if not v:
                    problems.append(f"{col}: is empty")
        for opt in ("sealing_temp_c", "speed_per_min", "alarm_count", "downtime_hours"):
            if rec.get(opt) not in (None, ""):
                try:
                    rec[opt] = float(rec[opt])
                except (TypeError, ValueError):
                    problems.append(f"{opt}: '{rec[opt]}' must be a number")
        if key == "production" and not problems and rec["units_rejected"] > rec["units_produced"]:
            problems.append("units_rejected cannot be more than units_produced")
        if key == "production" and not problems and rec["downtime_minutes"] > 480:
            problems.append("downtime_minutes cannot be more than one shift (480)")
        if key == "med_batches" and not problems and rec["expiry_date"] <= rec["manufacturing_date"]:
            problems.append("expiry_date must be after manufacturing_date")
        if key == "complaints":
            if rec.get("batch_no"):
                if rec["batch_no"] not in batches:
                    problems.append(f"batch_no: batch '{rec['batch_no']}' does not exist")
                elif not rec.get("associated_machine_id"):
                    rec["associated_machine_id"] = batches[rec["batch_no"]]   # machine that packed the batch
            if rec.get("associated_machine_id"):
                rec["associated_machine_id"] = rec["associated_machine_id"].upper()
                if rec["associated_machine_id"] not in machines:
                    problems.append(f"associated_machine_id: machine '{rec['associated_machine_id']}' does not exist")
            if rec.get("linked_incident_id") and rec["linked_incident_id"].upper() not in incidents:
                problems.append(f"linked_incident_id: incident '{rec['linked_incident_id']}' does not exist")
            if rec.get("quantity_affected"):
                try:
                    rec["quantity_affected"] = int(float(rec["quantity_affected"]))
                except ValueError:
                    problems.append("quantity_affected must be a number")
        if problems:
            bad.append({"row": i + 2, **{c: row.get(c, "") for c in d.columns}, "problem": "; ".join(problems)})
        else:
            good.append(rec)
    return pd.DataFrame(good), pd.DataFrame(bad)


def _opt(v):
    """Empty optional cell -> None (pandas gives NaN or '' for empty cells)."""
    if v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and not v.strip()):
        return None
    return v


def _log(con: sqlite3.Connection, dataset: str, filename: str, inserted: int, rejected: int, user: str):
    con.execute("""CREATE TABLE IF NOT EXISTS import_log (time TEXT, dataset TEXT, file TEXT, rows_saved INTEGER,
                   rows_rejected INTEGER, imported_by TEXT)""")
    con.execute("INSERT INTO import_log VALUES (?,?,?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), dataset, filename, inserted, rejected, user))


def save(key: str, valid: pd.DataFrame, filename: str, rejected: int = 0, user: str = "user") -> str:
    d = DATASETS[key]
    if valid.empty:
        return "Nothing to import."
    con = sqlite3.connect(d.db_path)
    ids: list[str] = []
    try:
        if key == "sensor":
            con.executemany("""INSERT OR REPLACE INTO condition_readings (machine_id, reading_date, avg_temp_c, max_temp_c,
                               vibration_mm_s, sealing_temp_c, speed_per_min, alarm_count) VALUES (?,?,?,?,?,?,?,?)""",
                            [(r.machine_id, r.reading_date, r.avg_temp_c, r.max_temp_c, r.vibration_mm_s,
                              _opt(r.sealing_temp_c), _opt(r.speed_per_min), int(_opt(r.alarm_count) or 0))
                             for r in valid.itertuples()])
            newest = valid["reading_date"].max()
        elif key == "production":
            for r in valid.itertuples():
                ref = con.execute("""SELECT ideal_rate_per_min, unit, product_code FROM production_runs WHERE machine_id=?
                                     ORDER BY prod_date DESC LIMIT 1""", (r.machine_id,)).fetchone()
                if not ref:
                    raise ValueError(f"No earlier production records for {r.machine_id} (rate and unit unknown).")
                con.execute("DELETE FROM production_runs WHERE prod_date=? AND shift=? AND machine_id=?",
                            (r.prod_date, r.shift, r.machine_id))
                con.execute("""INSERT INTO production_runs (prod_date, shift, machine_id, product_code, batch_no,
                               planned_minutes, downtime_minutes, run_minutes, ideal_rate_per_min, units_produced,
                               units_rejected, units_good, unit) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (r.prod_date, r.shift, r.machine_id, _opt(r.product_code) or ref[2], _opt(r.batch_no), 450,
                             r.downtime_minutes, max(0, 450 - r.downtime_minutes), ref[0], r.units_produced,
                             r.units_rejected, r.units_produced - r.units_rejected, ref[1]))
            newest = valid["prod_date"].max()
        elif key == "med_daily":
            con.executemany("""INSERT OR REPLACE INTO daily_production (prod_date, medicine_id, packing_machine,
                               target_packs, produced_packs, rejected_packs, good_packs, achievement_pct, downtime_hours)
                               VALUES (?,?,?,?,?,?,?,?,?)""",
                            [(r.prod_date, r.medicine_id, r.packing_machine, r.target_packs, r.produced_packs,
                              r.rejected_packs, r.produced_packs - r.rejected_packs,
                              round(100 * (r.produced_packs - r.rejected_packs) / r.target_packs, 1) if r.target_packs else None,
                              _opt(r.downtime_hours) or 0) for r in valid.itertuples()])
            newest = valid["prod_date"].max()
        elif key == "incidents":
            ids = _save_incidents(con, valid)
            newest = None
        elif key == "complaints":
            ids = _save_complaints(con, valid)
            newest = None
        else:  # med_batches
            con.executemany("""INSERT OR REPLACE INTO batches (batch_no, medicine_id, packing_machine, manufacturing_date,
                               expiry_date, batch_size_packs, packs_rejected, packs_released, yield_pct, qc_status,
                               release_date) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                            [(r.batch_no, r.medicine_id, r.packing_machine, r.manufacturing_date, r.expiry_date,
                              r.batch_size_packs, r.packs_rejected,
                              r.batch_size_packs - r.packs_rejected if r.qc_status == "Released" else 0,
                              round(100 * (r.batch_size_packs - r.packs_rejected) / r.batch_size_packs, 2),
                              r.qc_status, _parse_date(r.release_date) if _opt(r.release_date) else None)
                             for r in valid.itertuples()])
            newest = None
        moved = ""
        if newest:      # newer data moves "data as of" forward (reading date + 1: production is complete for that day)
            cur = con.execute("SELECT value FROM meta WHERE key='reference_date'").fetchone()[0]
            nxt = (date.fromisoformat(newest) + pd.Timedelta(days=1)).isoformat() if key != "sensor" else newest
            if nxt > cur:
                con.execute("UPDATE meta SET value=? WHERE key='reference_date'", (nxt,))
                moved = f" 'Data as of' moved to {nxt}."
        _log(con, key, filename, len(valid), rejected, user)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    db._TODAY = None                    # refresh "today" for the chatbots
    extra = ""
    if key in ("incidents", "complaints"):
        n = _reindex(key, ids, d.db_path)
        extra = f" {n} added to the {key} search, ids: {', '.join(ids[:10])}{'...' if len(ids) > 10 else ''}."
    return f"Imported {len(valid)} row(s) into {d.label.split(' (')[0].lower()}.{moved}{extra}"


def _next_id(con: sqlite3.Connection, table: str, col: str, prefix: str, width: int = 3) -> int:
    nums = [int(r[0].split("-")[1]) for r in con.execute(f"SELECT {col} FROM {table} WHERE {col} LIKE ?", (f"{prefix}-%",))
            if r[0].split("-")[1].isdigit()]
    return max(nums, default=0) + 1


def _save_incidents(con: sqlite3.Connection, valid: pd.DataFrame) -> list[str]:
    from .services import symptoms as sym
    nxt, ids = _next_id(con, "incidents", "incident_id", "INC"), []
    for r in valid.itertuples():
        iid = (_opt(r.incident_id) or "").upper() or f"INC-{nxt:03d}"
        if not _opt(r.incident_id):
            nxt += 1
        symptoms = _opt(r.symptoms) or ", ".join(sym.extract(f"{r.title} {r.description}")) or None
        rcs = _opt(r.root_cause_status) or ("Pending investigation" if r.status != "Closed"
                                            else "Confirmed" if _opt(r.root_cause) else "Not determined")
        con.execute("""INSERT OR REPLACE INTO incidents (incident_id, machine_id, reported_date, shift, reported_by, title,
                       description, symptoms, failure_component, severity, downtime_hours, technician_observations,
                       root_cause, cause_category, root_cause_status, failure_code, corrective_action_summary, status,
                       closed_date, related_doc_ids) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (iid, r.machine_id, r.reported_date, _opt(r.shift), _opt(r.reported_by), r.title, r.description,
                     symptoms, _opt(r.failure_component) or "Not classified", r.severity,
                     float(_opt(r.downtime_hours) or 0), _opt(r.technician_observations), _opt(r.root_cause), None, rcs,
                     None, _opt(r.corrective_action_summary), r.status, None, None))
        ids.append(iid)
    return ids


def _save_complaints(con: sqlite3.Connection, valid: pd.DataFrame) -> list[str]:
    nxt, ids = _next_id(con, "quality_complaints", "complaint_id", "QC"), []
    for r in valid.itertuples():
        cid = (_opt(r.complaint_id) or "").upper() or f"QC-{nxt:03d}"
        if not _opt(r.complaint_id):
            nxt += 1
        con.execute("""INSERT OR REPLACE INTO quality_complaints (complaint_id, received_date, source, customer_location,
                       product_code, batch_no, associated_machine_id, defect_category, description, severity,
                       quantity_affected, assigned_to, investigation_status, investigation_finding, root_cause_category,
                       linked_incident_id, capa_ref, closed_date) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (cid, r.received_date, _opt(r.source), _opt(r.customer_location), r.product_code, _opt(r.batch_no),
                     _opt(r.associated_machine_id), r.defect_category, r.description, r.severity,
                     _opt(r.quantity_affected), None, r.investigation_status,
                     _opt(r.investigation_finding) or ("Investigation in progress." if r.investigation_status != "Closed"
                                                       else None),
                     _opt(r.root_cause_category) or ("Pending" if r.investigation_status != "Closed" else "Not confirmed"),
                     (_opt(r.linked_incident_id) or "").upper() or None, None, None))
        ids.append(cid)
    return ids


def _reindex(key: str, ids: list[str], db_path) -> int:
    """Add the imported incidents / complaints to the search index (embeddings run locally)."""
    from .indexing import build_index as B
    from .indexing import live_index
    sql, entry, name, col = ((B.INCIDENT_SQL, B.incident_entry, "incidents", "i.incident_id") if key == "incidents"
                             else (B.COMPLAINT_SQL, B.complaint_entry, "complaints", "c.complaint_id"))
    con = sqlite3.connect(db_path)
    try:
        entries = [entry(r) for r in con.execute(f"{sql} WHERE {col} IN ({','.join('?' * len(ids))})", ids)]
    finally:
        con.close()
    return live_index.upsert(name, [e[0] for e in entries], [e[1] for e in entries])


# ----------------------------------------------------------------------------- documents (PDF / Word / text)
def ingest_document(data: bytes, filename: str, title: str, doc_type: str, machine_type: str = "ALL",
                    version: str = "1.0", user: str = "user", doc_id: str | None = None) -> str:
    """Save an uploaded document, split it into sections, embed them and add them to the document search."""
    from pathlib import Path

    from .indexing import live_index
    from .indexing.doc_ingest import doc_entries
    ext = Path(filename).suffix.lower()
    if ext not in DOC_EXTENSIONS:
        raise ValueError(f"Unsupported file type '{ext}'. Upload a PDF, Word (.docx), .txt or .md file.")
    if doc_type not in DOC_TYPES:
        raise ValueError(f"Document type must be one of: {', '.join(DOC_TYPES)}")
    con = sqlite3.connect(cfg.DB_PATH)
    try:
        doc_id = (doc_id or "").strip().upper() or f"UPL-{_next_id(con, 'documents', 'doc_id', 'UPL'):03d}"
        rel = f"data/documents/uploaded/{doc_id}{ext}"
        path = cfg.ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        try:
            records, texts = doc_entries(doc_id, title.strip() or Path(filename).stem, doc_type, rel, version,
                                         machine_type)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        live_index.remove("docs", lambda r: r["meta"]["doc_id"] == doc_id)      # re-upload replaces old sections
        live_index.upsert("docs", records, texts)
        pages = max([int(re.sub(r"\D", "", r["meta"]["pages"].split("-")[-1]) or 0) for r in records] or [0]) or None
        con.execute("""INSERT OR REPLACE INTO documents (doc_id, title, doc_type, applicable_machine_types, version,
                       effective_date, owner_department, status, file_path, page_count) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (doc_id, records[0]["meta"]["title"], doc_type, machine_type, version, db.today().isoformat(),
                     f"Uploaded by {user}", "Effective (uploaded)", rel, pages))
        _log(con, "document", filename, len(records), 0, user)
        con.commit()
    finally:
        con.close()
    sections = sorted({r["meta"]["section"] for r in records}, key=lambda s: [r["meta"]["section"] for r in records].index(s))
    return (f"Document **{doc_id}** saved and split into **{len(records)} searchable section(s)**: "
            + ", ".join(sections[:6]) + ("..." if len(sections) > 6 else "") +
            ". You can ask about it in the chat now.")


def uploaded_documents() -> pd.DataFrame:
    con = sqlite3.connect(cfg.DB_PATH)
    try:
        return pd.read_sql("""SELECT doc_id, title, doc_type, applicable_machine_types AS machines, version,
                              effective_date AS uploaded, page_count AS pages FROM documents
                              WHERE doc_id LIKE 'UPL-%' ORDER BY doc_id""", con)
    finally:
        con.close()


def delete_document(doc_id: str, user: str = "user") -> str:
    from .indexing import live_index
    if not doc_id.startswith("UPL-"):
        raise ValueError("Only uploaded documents can be deleted here.")
    con = sqlite3.connect(cfg.DB_PATH)
    try:
        row = con.execute("SELECT file_path FROM documents WHERE doc_id=?", (doc_id,)).fetchone()
        n = live_index.remove("docs", lambda r: r["meta"]["doc_id"] == doc_id)
        con.execute("DELETE FROM documents WHERE doc_id=?", (doc_id,))
        _log(con, "document deleted", doc_id, n, 0, user)
        con.commit()
    finally:
        con.close()
    if row:
        (cfg.ROOT / row[0]).unlink(missing_ok=True)
    return f"Deleted {doc_id} and its {n} search section(s)."


def import_log(assistant: str) -> pd.DataFrame:
    path = cfg.DB_PATH if assistant == "plant" else MED_DB
    con = sqlite3.connect(path)
    try:
        return pd.read_sql("SELECT * FROM import_log ORDER BY time DESC LIMIT 20", con)
    except Exception:  # noqa: BLE001 - no imports yet
        return pd.DataFrame()
    finally:
        con.close()

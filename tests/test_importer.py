"""Import new data: validation, saving (on database copies), update-not-duplicate, audit log, 'data as of'."""
import shutil
import sqlite3

import pytest

from copilot import config as cfg
from copilot import db
from copilot import importer as I


@pytest.fixture
def copies(tmp_path, monkeypatch):
    plant, med = tmp_path / "copilot.db", tmp_path / "medicines.db"
    shutil.copy(cfg.DB_PATH, plant)
    shutil.copy(I.MED_DB, med)
    for d in I.DATASETS.values():
        monkeypatch.setattr(d, "db_path", plant if d.assistant == "plant" else med)
    yield plant, med
    db._TODAY = None


def csv(text: str) -> bytes:
    return text.strip().encode()


def test_templates_validate_cleanly():
    for key in I.DATASETS:
        good, bad = I.validate(key, I.template_csv(key))
        assert len(good) == 1 and bad.empty, (key, bad)


def test_bad_rows_are_rejected_with_reasons():
    good, bad = I.validate("sensor", csv("""
reading_date,machine_id,avg_temp_c,max_temp_c,vibration_mm_s
03-12-2026,PKG-204,57,61,5.8
31-02-2026,PKG-204,57,61,5.8
03-12-2026,PKG-999,57,61,5.8
03-12-2026,PKG-201,hot,61,-1
"""))
    assert len(good) == 1 and len(bad) == 3
    problems = " | ".join(bad["problem"])
    assert "not a date" in problems and "does not exist" in problems and "must be a number" in problems


def test_missing_column_is_reported():
    good, bad = I.validate("production", csv("prod_date,machine_id\n03-12-2026,PKG-204"))
    assert good.empty and "Missing column" in bad["problem"].iloc[0]


def test_sensor_import_saves_updates_and_moves_data_as_of(copies):
    plant, _ = copies
    good, _ = I.validate("sensor", csv("reading_date,machine_id,avg_temp_c,max_temp_c,vibration_mm_s\n"
                                        "03-12-2026,PKG-204,57,61,5.8"))
    msg = I.save("sensor", good, "test.csv", user="tester")
    assert "Imported 1 row" in msg and "2026-12-03" in msg
    good2, _ = I.validate("sensor", csv("reading_date,machine_id,avg_temp_c,max_temp_c,vibration_mm_s\n"
                                         "03-12-2026,PKG-204,58,62,6.1"))
    I.save("sensor", good2, "fix.csv")
    con = sqlite3.connect(plant)
    rows = con.execute("SELECT max_temp_c, vibration_mm_s FROM condition_readings "
                       "WHERE machine_id='PKG-204' AND reading_date='2026-12-03'").fetchall()
    log = con.execute("SELECT dataset, file, rows_saved, imported_by FROM import_log ORDER BY time").fetchall()
    assert rows == [(62.0, 6.1)]                                       # updated, not duplicated
    assert log[0] == ("sensor", "test.csv", 1, "tester") and len(log) == 2


def test_production_import_reuses_machine_rate_and_unit(copies):
    plant, _ = copies
    good, bad = I.validate("production", I.template_csv("production"))
    I.save("production", good, "p.csv")
    r = sqlite3.connect(plant).execute("""SELECT unit, units_good, run_minutes, ideal_rate_per_min FROM production_runs
                                           WHERE machine_id='PKG-204' AND prod_date='2026-12-03' AND shift='A'""").fetchone()
    assert r[0] == "sachets" and r[1] == 21000 - 900 and r[2] == 450 - 35 and r[3] > 0


def test_medicine_imports(copies):
    _, med = copies
    for key in ("med_daily", "med_batches"):
        good, bad = I.validate(key, I.template_csv(key))
        I.save(key, good, f"{key}.csv")
    con = sqlite3.connect(med)
    assert con.execute("SELECT good_packs, achievement_pct FROM daily_production WHERE prod_date='2026-12-03'").fetchone() \
        == (65900, round(100 * 65900 / 70000, 1))
    assert con.execute("SELECT qc_status, expiry_date FROM batches WHERE batch_no='ORS21-26999'").fetchone() \
        == ("Under QC review", "2028-11-30")


# ---- incidents, complaints and documents (search index updated live) ----
@pytest.fixture
def sandbox(tmp_path, monkeypatch, copies):
    """Copies of databases, search index and an empty project root so nothing real is touched."""
    from copilot.retrieval.hybrid import get_index
    plant, med = copies
    index = tmp_path / "index"
    shutil.copytree(cfg.INDEX_DIR, index)
    monkeypatch.setattr(cfg, "INDEX_DIR", index)
    monkeypatch.setattr(cfg, "DB_PATH", plant)
    monkeypatch.setattr(cfg, "ROOT", tmp_path)
    get_index.cache_clear()
    yield tmp_path
    get_index.cache_clear()


def test_incident_import_gets_next_id_symptoms_and_is_searchable(sandbox):
    from copilot.retrieval.hybrid import get_index
    good, bad = I.validate("incidents", I.template_csv("incidents"))
    assert bad.empty
    msg = I.save("incidents", good, "inc.csv")
    con = sqlite3.connect(cfg.DB_PATH)
    iid, sym, rcs = con.execute("SELECT incident_id, symptoms, root_cause_status FROM incidents "
                                "ORDER BY rowid DESC LIMIT 1").fetchone()
    assert iid in msg and "overheating" in sym and "vibration" in sym and rcs == "Pending investigation"
    assert any(r["id"] == iid for r in get_index("incidents").records)


def test_complaint_import_fills_machine_from_batch(sandbox):
    batch, machine = sqlite3.connect(cfg.DB_PATH).execute(
        "SELECT batch_no, packing_machine_id FROM batches WHERE packing_machine_id='PKG-201' LIMIT 1").fetchone()
    good, bad = I.validate("complaints", csv(
        "received_date,product_code,defect_category,description,severity,investigation_status,batch_no\n"
        f"03-12-2026,PRD-ORS-21,Package leakage,Powder leaking from sachets,Major,Open,{batch}"))
    assert bad.empty and good.iloc[0]["associated_machine_id"] == machine
    I.save("complaints", good, "qc.csv")
    from copilot.retrieval.hybrid import get_index
    assert get_index("complaints").records[-1]["meta"]["machine_id"] == machine


def test_complaint_with_unknown_batch_or_incident_is_rejected():
    good, bad = I.validate("complaints", csv(
        "received_date,product_code,defect_category,description,severity,investigation_status,batch_no,linked_incident_id\n"
        "03-12-2026,PRD-ORS-21,Leak,x,Major,Open,NOPE-1,INC-999"))
    assert good.empty and "does not exist" in bad.iloc[0]["problem"]


def _pdf_without_headings(path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=A4)
    c.drawString(72, 750, "Nitrogen purge procedure for the sachet filler hopper.")
    c.drawString(72, 730, "Open the nitrogen valve slowly and keep the purge flow at 12 litres per minute for 5 minutes.")
    c.showPage()
    c.drawString(72, 750, "After purging, close the valve and record the oxygen reading in the logbook.")
    c.save()


def test_pdf_upload_is_chunked_per_page_and_answerable(sandbox):
    from copilot.services import doc_qa
    pdf = sandbox / "purge.pdf"
    _pdf_without_headings(pdf)
    msg = I.ingest_document(pdf.read_bytes(), "purge.pdf", "Nitrogen purge procedure", "Work Instruction", "FFS")
    assert "UPL-001" in msg and "Page 1" in msg and "Page 2" in msg
    hits = doc_qa.retrieve("What nitrogen purge flow should be used?", "PKG-204")
    assert hits and hits[0].meta["doc_id"] == "UPL-001" and "12 litres per minute" in hits[0].text
    assert not I.uploaded_documents().empty
    I.delete_document("UPL-001")
    assert I.uploaded_documents().empty
    assert all(h.meta["doc_id"] != "UPL-001" for h in doc_qa.retrieve("nitrogen purge flow", "PKG-204"))


def test_word_and_text_uploads_use_headings(sandbox):
    from docx import Document
    d = Document()
    d.add_heading("Cleaning of the dosing auger", level=1)
    d.add_paragraph("Dismantle the auger and wash it with purified water at 60 C.")
    d.add_heading("Drying", level=1)
    d.add_paragraph("Dry with filtered compressed air before reassembly.")
    p = sandbox / "auger.docx"
    d.save(p)
    msg = I.ingest_document(p.read_bytes(), "auger.docx", "Auger cleaning", "Standard Operating Procedure")
    assert "Cleaning of the dosing auger" in msg and "Drying" in msg
    msg2 = I.ingest_document(b"# Label printer\nChange the ribbon every 5000 labels.", "printer.md", "Printer note",
                             "Other document")
    assert "Label printer" in msg2


def test_scanned_or_unsupported_files_are_rejected(sandbox):
    from reportlab.pdfgen import canvas
    blank = sandbox / "scan.pdf"
    c = canvas.Canvas(str(blank))
    c.rect(50, 50, 100, 100)
    c.save()
    with pytest.raises(ValueError, match="OCR"):
        I.ingest_document(blank.read_bytes(), "scan.pdf", "Scan", "Other document")
    with pytest.raises(ValueError, match="Unsupported"):
        I.ingest_document(b"x", "photo.jpg", "Photo", "Other document")

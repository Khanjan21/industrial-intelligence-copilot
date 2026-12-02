"""Build the complete synthetic dataset: SQLite DB, CSV exports and PDF documents.

Usage:
    python -m data_generation.build_dataset [--ref-date YYYY-MM-DD] [--skip-docs]
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import date, timedelta

from . import catalog as C
from . import scenario_pkg204 as S
from .config import CSV_DIR, DB_PATH, DOCS_DIR, REF_DATE, ROOT
from .db_writer import write
from .docs_manuals import manual_docs
from .docs_sops import sop_docs
from .pdf_builder import build_pdf
from .records import Generator


def generate_records(ref: date) -> Generator:
    g = Generator(ref)
    g.build_machines()
    g.build_incidents()
    S.add_incidents(g)
    g.assign_incident_ids()
    g.build_cas()
    g.build_deferrals()
    S.add_deferrals(g)
    g.build_pm()
    g.build_cm()
    S.add_last_pm(g)
    g.finalize_maintenance()
    g.build_schedule()
    g.build_readings()
    g.build_batches()
    S.adjust_batches(g)
    g.build_production()
    g.build_complaints()
    S.add_complaints(g)
    g.assign_complaint_ids()
    return g


def build_documents(g: Generator, skip_pdf: bool) -> list[dict]:
    ref = g.ref
    inc = {i["incident_id"]: i for i in g.incidents}
    # SOP revisions that resulted from scripted PKG-204 incidents must post-date them
    linked_rev = {"SOP-MNT-007": inc["INC-062"]["closed_date"], "SOP-MNT-003": inc["INC-104"]["closed_date"]}
    rows = []
    folders = {"Equipment Manual": "manuals", "Standard Operating Procedure": "sops", "Work Instruction": "work_instructions"}
    all_docs = [(m, s) for m, s in manual_docs()] + sop_docs()
    for i, (meta, sections) in enumerate(all_docs):
        if meta["doc_id"] in linked_rev:
            eff = linked_rev[meta["doc_id"]] + timedelta(days=21)
        else:
            eff = ref - timedelta(days=meta.pop("_eff_days", 900 + i * 13))
        meta.pop("_eff_days", None)
        meta["effective_date"] = eff.isoformat()
        meta["review_date"] = (eff + timedelta(days=730)).isoformat()
        meta["company"] = C.COMPANY[1]
        rel = f"data/documents/{folders[meta['doc_type']]}/{meta['doc_id']}.pdf"
        pages = None
        if not skip_pdf:
            pages = build_pdf(ROOT / rel, meta, sections)
        types = ",".join(code for code, t in C.MACHINE_TYPES.items()
                         if t["manual"] == meta["doc_id"] or meta["doc_id"] in {x[2] for x in t["pm_tasks"]})
        rows.append(dict(doc_id=meta["doc_id"], title=meta["title"], doc_type=meta["doc_type"],
                         applicable_machine_types=types or "ALL", version=meta["version"],
                         effective_date=meta["effective_date"], owner_department=meta["owner"],
                         status="Effective", file_path=rel, page_count=pages))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref-date", type=date.fromisoformat, default=REF_DATE)
    ap.add_argument("--skip-docs", action="store_true", help="skip PDF rendering (faster)")
    args = ap.parse_args()

    print(f"Reference date: {args.ref_date}")
    g = generate_records(args.ref_date)
    docs = build_documents(g, args.skip_docs)

    tables = dict(
        meta=[dict(key="reference_date", value=args.ref_date.isoformat()),
              dict(key="generated_at", value=__import__("datetime").datetime.now().isoformat(timespec="seconds"))],
        companies=[dict(company_id=C.COMPANY[0], company_name=C.COMPANY[1], industry=C.COMPANY[2],
                        headquarters=C.COMPANY[3])],
        plants=[dict(plant_id=a, company_id=C.COMPANY[0], plant_name=b, location=c) for a, b, c in C.PLANTS],
        production_lines=[dict(line_id=a, plant_id=b, line_name=c, area=d) for a, b, c, d in C.LINES],
        machine_types=[dict(type_code=k, type_name=t["name"], category=t["category"], manufacturer=t["manufacturer"],
                            model=t["model"], manual_doc_id=t["manual"]) for k, t in C.MACHINE_TYPES.items()],
        machines=g.machine_rows(),
        technicians=[dict(technician_id=a, name=b, role=c, shift=d, specialization=e) for a, b, c, d, e in C.TECHNICIANS],
        parts=[dict(part_no=a, description=b, category=c, applicable_machine_types=d, unit_cost_inr=e,
                    typical_life_hours=f) for a, b, c, d, e, f in C.PARTS],
        documents=docs,
        incidents=g.incidents, corrective_actions=g.cas, maintenance_records=g.maint,
        maintenance_activities=g.activities, parts_replaced=g.parts_used, maintenance_schedule=g.schedule,
        condition_readings=g.readings,
        products=[dict(product_code=a, product_name=b, dosage_form=c, pack_type=d) for a, b, c, d in C.PRODUCTS],
        batches=g.batches, batch_equipment=g.batch_equipment, quality_complaints=g.complaints,
        production_runs=g.production,
    )
    write(DB_PATH, CSV_DIR, tables)

    con = sqlite3.connect(DB_PATH)
    print(f"\nDatabase: {DB_PATH}")
    for name in tables:
        print(f"  {name:<24}{con.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0]:>8,}")
    if not args.skip_docs:
        print(f"\nPDF documents: {len(docs)} in {DOCS_DIR}  ({sum(d['page_count'] for d in docs)} pages)")
    con.close()
    from .build_medicines import build as build_medicines   # separate Medicines Inquiry database
    print()
    build_medicines()


if __name__ == "__main__":
    main()

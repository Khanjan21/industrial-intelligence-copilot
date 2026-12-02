"""Build the local search indexes (documents, incidents, complaints).

Usage:  python -m copilot.indexing.build_index
Requires a running Ollama with the embedding model pulled.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import numpy as np

from .. import config as cfg
from .. import llm
from .doc_ingest import BOILERPLATE, doc_entries  # noqa: F401  (BOILERPLATE re-exported)


def _save(name: str, records: list[dict], embed_texts: list[str]):
    t0 = time.time()
    vecs = llm.embed(embed_texts)
    cfg.INDEX_DIR.mkdir(parents=True, exist_ok=True)
    np.save(cfg.INDEX_DIR / f"{name}.npy", vecs)
    (cfg.INDEX_DIR / f"{name}.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    print(f"  {name:<11} {len(records):>5} items  dim={vecs.shape[1]}  ({time.time() - t0:.0f}s)")


def build_docs(con: sqlite3.Connection):
    records, texts = [], []
    for row in con.execute(
            "SELECT doc_id, title, doc_type, file_path, version, applicable_machine_types FROM documents ORDER BY doc_id"):
        r, t = doc_entries(*row)          # PDF / Word / text, section-led embedding text
        records += r
        texts += t
    _save("docs", records, texts)


INCIDENT_SQL = """
    SELECT i.incident_id, i.machine_id, m.type_code, i.reported_date, i.title, i.description, i.symptoms,
           i.failure_component, i.technician_observations, i.root_cause, i.root_cause_status, i.status,
           i.severity, i.corrective_action_summary
    FROM incidents i JOIN machines m USING(machine_id)"""
COMPLAINT_SQL = """
    SELECT c.complaint_id, c.received_date, c.product_code, p.product_name, c.batch_no, c.associated_machine_id,
           m.type_code, c.defect_category, c.description, c.severity, c.investigation_status,
           c.investigation_finding, c.root_cause_category, c.linked_incident_id
    FROM quality_complaints c JOIN products p USING(product_code)
    LEFT JOIN machines m ON m.machine_id = c.associated_machine_id"""


def incident_entry(row) -> tuple[dict, str]:
    """One incident -> (index record, text to embed). Shared by the full build and live imports."""
    (iid, mid, tcode, d, title, desc, sym, comp, obs, rc, rcs, status, sev, ca) = row
    text = (f"{title}. {desc} Symptoms: {sym}. Component: {comp}. Observations: {obs} "
            f"Root cause: {rc or 'not determined'} ({rcs}).")
    return (dict(id=iid, text=text, search_text=f"{iid} {mid} {text}",
                 meta=dict(incident_id=iid, machine_id=mid, type_code=tcode, date=d, title=title, status=status,
                           severity=sev, root_cause=rc, root_cause_status=rcs, symptoms=sym, component=comp,
                           corrective_actions=ca)),
            f"{title}. {desc} Symptoms: {sym}. {obs}")


def complaint_entry(row) -> tuple[dict, str]:
    (cid, d, pc, pname, batch, mid, tcode, defect, desc, sev, st, finding, rcc, linc) = row
    text = f"{defect}: {desc} Product: {pname}, batch {batch}. Finding: {finding}"
    return (dict(id=cid, text=text, search_text=f"{cid} {mid or ''} {batch} {text}",
                 meta=dict(complaint_id=cid, date=d, product_code=pc, product_name=pname, batch_no=batch,
                           machine_id=mid, type_code=tcode, defect_category=defect, severity=sev, status=st,
                           root_cause_category=rcc, linked_incident_id=linc)),
            f"{defect}. {desc}")


def build_incidents(con: sqlite3.Connection):
    entries = [incident_entry(r) for r in con.execute(INCIDENT_SQL + " ORDER BY i.incident_id")]
    _save("incidents", [e[0] for e in entries], [e[1] for e in entries])


def build_complaints(con: sqlite3.Connection):
    entries = [complaint_entry(r) for r in con.execute(COMPLAINT_SQL + " ORDER BY c.complaint_id")]
    _save("complaints", [e[0] for e in entries], [e[1] for e in entries])


def main():
    ok, models = llm.is_available()
    if not ok:
        raise SystemExit(f"Ollama not reachable at {cfg.OLLAMA_URL}")
    if not any(m.startswith(cfg.EMBED_MODEL) for m in models):
        raise SystemExit(f"Embedding model '{cfg.EMBED_MODEL}' not pulled. Run: ollama pull {cfg.EMBED_MODEL}")
    con = sqlite3.connect(cfg.DB_PATH)
    print(f"Building indexes with {cfg.EMBED_MODEL} -> {cfg.INDEX_DIR}")
    build_docs(con)
    build_incidents(con)
    build_complaints(con)
    manifest = dict(embed_model=cfg.EMBED_MODEL, built_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                    db_mtime=Path(cfg.DB_PATH).stat().st_mtime)
    (cfg.INDEX_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print("Done.")


if __name__ == "__main__":
    main()

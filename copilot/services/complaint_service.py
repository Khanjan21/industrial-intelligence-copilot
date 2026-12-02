"""Quality Complaint Intelligence (module E).

Complaints are associated with equipment through batch genealogy. An association
is a lead for investigation - only a documented investigation finding
(linked_incident_id / root_cause_category = 'Equipment') establishes a link.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from .. import db
from ..evidence import Fact, Source
from ..retrieval.hybrid import get_index
from . import symptoms as sym

RECURRENCE_RULE = ("SOP-QA-010 §6.4", 3, 180)  # >=3 same defect, same equipment, within 6 months
SIM_LO, SIM_HI = 0.55, 0.85


@dataclass
class RelatedComplaint:
    complaint: dict
    relevance: float
    reasons: list[str]


def get_complaint(cid: str) -> dict | None:
    return db.one("""SELECT c.*, p.product_name FROM quality_complaints c JOIN products p USING(product_code)
                     WHERE complaint_id=?""", (cid,))


def for_machine(machine_id: str, since: str | None = None) -> list[dict]:
    sql = """SELECT c.*, p.product_name FROM quality_complaints c JOIN products p USING(product_code)
             WHERE associated_machine_id=?"""
    params: list = [machine_id]
    if since:
        sql += " AND received_date>=?"
        params.append(since)
    return db.rows(sql + " ORDER BY received_date DESC", params)


def find_related(problem: str, machine_id: str | None, k: int = 10, months: int = 36) -> tuple[list[RelatedComplaint], list[str]]:
    q_sym = sym.extract(problem)
    defects = sym.related_defects(q_sym)
    m = db.one("SELECT machine_id, type_code FROM machines WHERE machine_id=?", (machine_id,)) if machine_id else None
    since = (db.today() - timedelta(days=30 * months)).isoformat()

    def where(meta):
        if meta["date"] < since:
            return False
        return not m or meta["machine_id"] == m["machine_id"] or meta["type_code"] == m["type_code"]

    query = problem if not defects else f"{problem} {' '.join(defects)}"
    out: list[RelatedComplaint] = []
    for h in get_index("complaints").search(query, k=50, where=where):
        meta = h.meta
        same = m and meta["machine_id"] == m["machine_id"]
        cat_match = meta["defect_category"] in defects
        sem = max(0.0, min(1.0, (h.similarity - SIM_LO) / (SIM_HI - SIM_LO)))
        rel = 0.45 * sem + 0.35 * cat_match + 0.20 * (1.0 if same else 0.3)
        reasons = []
        if same:
            reasons.append(f"Batch processed on {meta['machine_id']}")
        elif m:
            reasons.append(f"Same machine type ({meta['machine_id']})")
        if cat_match:
            reasons.append(f"Defect '{meta['defect_category']}' relates to reported symptoms")
        if meta["linked_incident_id"]:
            reasons.append(f"Investigation linked it to {meta['linked_incident_id']}")
        if rel >= 0.45:
            out.append(RelatedComplaint(meta, round(rel, 3), reasons))
    out.sort(key=lambda r: (r.relevance, r.complaint["date"]), reverse=True)
    full = {c["complaint_id"]: c for c in db.rows(
        f"""SELECT c.*, p.product_name FROM quality_complaints c JOIN products p USING(product_code)
            WHERE complaint_id IN ({','.join('?' * len(out[:k]))})""", [r.complaint["complaint_id"] for r in out[:k]])} if out else {}
    for r in out[:k]:
        r.complaint = full[r.complaint["complaint_id"]]
    return out[:k], q_sym


def patterns(machine_id: str, months: int = 24) -> dict:
    since = (db.today() - timedelta(days=30 * months)).isoformat()
    rows = for_machine(machine_id, since)
    facts: list[Fact] = []
    if not rows:
        facts.append(Fact("Quality complaints", f"No complaints associated with {machine_id} in the last {months} months.",
                          Source.MISSING))
        return dict(rows=[], facts=facts, by_defect=[], by_quarter=[])
    by_defect = Counter(r["defect_category"] for r in rows)
    by_rc = Counter(r["root_cause_category"] for r in rows)
    linked = [r for r in rows if r["linked_incident_id"]]
    facts.append(Fact("Complaints associated via batch genealogy",
                      f"{len(rows)} in {months} months: " + ", ".join(f"{d} ({n})" for d, n in by_defect.most_common()),
                      Source.RECORD, [r["complaint_id"] for r in rows[:10]]))
    facts.append(Fact("Investigation outcomes",
                      ", ".join(f"{k} ({n})" for k, n in by_rc.most_common()) +
                      f". {len(linked)} complaint(s) have a documented link to an equipment incident.",
                      Source.RECORD, sorted({r["linked_incident_id"] for r in linked})))
    # SOP-QA-010 recurrence rule over a sliding 6-month window
    ref, min_n, window = RECURRENCE_RULE
    by_cat: dict[str, list[str]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["received_date"]):
        by_cat[r["defect_category"]].append(r["received_date"])
    for cat, dates in by_cat.items():
        best = 0
        for i, d in enumerate(dates):
            end = (date.fromisoformat(d) + timedelta(days=window)).isoformat()
            best = max(best, sum(1 for x in dates[i:] if x <= end))
        recent = [r for r in rows if r["defect_category"] == cat and r["received_date"] >= (db.today() - timedelta(days=window)).isoformat()]
        if len(recent) >= min_n:
            facts.append(Fact(f"Recurring defect: {cat}",
                              f"{len(recent)} complaints in the last 6 months - meets the {ref} threshold "
                              f"({min_n} within 6 months) for a formal investigation",
                              Source.COMPUTED, [r["complaint_id"] for r in recent] + [ref.split()[0]],
                              note="Pattern requiring investigation - not evidence of causation."))
        elif best >= min_n:
            facts.append(Fact(f"Past recurrence: {cat}", f"Up to {best} complaints within a 6-month window historically",
                              Source.COMPUTED, [ref.split()[0]]))
    open_ = [r for r in rows if r["investigation_status"] != "Closed"]
    if open_:
        facts.append(Fact("Open complaint investigations",
                          "; ".join(f"{r['complaint_id']} ({r['received_date']}, {r['defect_category']})" for r in open_),
                          Source.RECORD, [r["complaint_id"] for r in open_]))
    quarters = Counter(f"{r['received_date'][:4]}-Q{(int(r['received_date'][5:7]) - 1) // 3 + 1}" for r in rows)
    return dict(rows=rows, facts=facts, by_defect=by_defect.most_common(),
                by_quarter=sorted(quarters.items()))

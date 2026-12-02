"""Incident Intelligence (module C) + historical corrective actions (module H, basic).

Similar-incident ranking is transparent:
    relevance = 0.50 * semantic + 0.35 * symptom overlap + 0.15 * scope
and every hit carries human-readable reasons. Historical root causes are shown
as history - never as the cause of the current problem.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from .. import db
from ..evidence import Fact, Source
from ..retrieval.hybrid import get_index
from . import symptoms as sym

SCOPE_SCORE = {"same machine": 1.0, "sister machine": 0.6, "other equipment": 0.0}
SIM_LO, SIM_HI = 0.55, 0.85      # nomic-embed cosine range mapped to 0..1
MIN_RELEVANCE = 0.45             # below this a match is not shown as "similar"


@dataclass
class SimilarIncident:
    incident: dict
    relevance: float
    semantic: float
    symptom_overlap: list[str]
    scope: str
    reasons: list[str]
    actions: list[dict] = field(default_factory=list)


def _norm_sim(s: float) -> float:
    return max(0.0, min(1.0, (s - SIM_LO) / (SIM_HI - SIM_LO)))


def get_incident(iid: str) -> dict | None:
    return db.one("""SELECT i.*, m.machine_name, m.type_code, m.machine_type FROM incidents i
                     JOIN machines m USING(machine_id) WHERE incident_id=?""", (iid,))


def corrective_actions(incident_ids: list[str]) -> dict[str, list[dict]]:
    if not incident_ids:
        return {}
    ph = ",".join("?" * len(incident_ids))
    out: dict[str, list[dict]] = defaultdict(list)
    for a in db.rows(f"""SELECT ca.*, t.name AS owner_name FROM corrective_actions ca
                         LEFT JOIN technicians t ON t.technician_id = ca.owner_id
                         WHERE incident_id IN ({ph}) ORDER BY ca_id""", incident_ids):
        out[a["incident_id"]].append(a)
    return out


def find_similar(problem: str, machine_id: str | None = None, k: int = 8,
                 scope: str = "all", exclude_open: bool = False) -> tuple[list[SimilarIncident], list[str]]:
    """Return (similar incidents, symptoms extracted from the problem text)."""
    q_sym = sym.extract(problem)
    m = db.one("SELECT machine_id, type_code, model FROM machines WHERE machine_id=?", (machine_id,)) if machine_id else None

    def where(meta):
        if scope == "machine" and m:
            return meta["machine_id"] == m["machine_id"]
        if scope == "type" and m:
            return meta["type_code"] == m["type_code"]
        return True

    idx = get_index("incidents")
    hits = {h.id: h for h in idx.search(problem, k=60, where=where)}
    for s in q_sym:  # per-symptom recall so single-symptom incidents are not missed
        for h in idx.search(f"{s} {problem}", k=15, where=where):
            hits.setdefault(h.id, h)

    results: list[SimilarIncident] = []
    for h in hits.values():
        meta = h.meta
        if exclude_open and meta["status"] != "Closed":
            continue
        if m and meta["machine_id"] == m["machine_id"]:
            sc = "same machine"
        elif m and meta["type_code"] == m["type_code"]:
            sc = "sister machine"
        else:
            sc = "other equipment"
        overlap = sorted(set(q_sym) & sym.parse_incident_symptoms(meta["symptoms"]))
        sem = _norm_sim(h.similarity)
        sym_score = len(overlap) / len(q_sym) if q_sym else 0.0
        rel = 0.50 * sem + 0.35 * sym_score + 0.15 * SCOPE_SCORE[sc]
        if rel < MIN_RELEVANCE:
            continue
        reasons = []
        if sc == "same machine":
            reasons.append(f"Same machine ({meta['machine_id']})")
        elif sc == "sister machine":
            reasons.append(f"Sister machine of the same type ({meta['machine_id']})")
        if overlap:
            reasons.append("Shared symptoms: " + ", ".join(overlap))
        reasons.append(f"Description similarity {h.similarity:.2f}")
        results.append(SimilarIncident(incident=meta, relevance=round(rel, 3), semantic=round(h.similarity, 3),
                                       symptom_overlap=overlap, scope=sc, reasons=reasons))
    results.sort(key=lambda r: r.relevance, reverse=True)
    # diversity: at most 2 per failure component first, so different failure types are all represented
    picked, per_comp = [], Counter()
    for r in results:
        if per_comp[r.incident["component"]] < 2:
            picked.append(r)
            per_comp[r.incident["component"]] += 1
        if len(picked) == k:
            break
    for r in results:
        if len(picked) == k:
            break
        if r not in picked:
            picked.append(r)
    results = sorted(picked, key=lambda r: r.relevance, reverse=True)
    full = {r["incident_id"]: r for r in db.rows(
        f"SELECT * FROM incidents WHERE incident_id IN ({','.join('?' * len(results))})",
        [r.incident["incident_id"] for r in results])} if results else {}
    cas = corrective_actions(list(full))
    for r in results:
        r.incident = full[r.incident["incident_id"]]
        r.actions = cas.get(r.incident["incident_id"], [])
    return results, q_sym


def no_match_message(scope_label: str) -> str:
    return (f"No sufficiently similar historical incidents were found in the available records ({scope_label}). "
            "This does not mean the problem is new - it means the records do not contain a comparable case.")


def recurrence(machine_id: str, months: int = 24) -> list[Fact]:
    """Recurring failure patterns on a machine and on its sister machines (records only)."""
    m = db.one("SELECT machine_id, type_code FROM machines WHERE machine_id=?", (machine_id,))
    if not m:
        return []
    since = (db.today() - timedelta(days=30 * months)).isoformat()
    own = db.rows("""SELECT incident_id, reported_date, failure_component, failure_code, title FROM incidents
                     WHERE machine_id=? AND reported_date>=? ORDER BY reported_date""", (machine_id, since))
    facts: list[Fact] = []
    if not own:
        facts.append(Fact("Recurring issues", f"No incidents recorded in the last {months} months.", Source.MISSING))
        return facts
    by_comp: dict[str, list[dict]] = defaultdict(list)
    for i in own:
        by_comp[i["failure_component"]].append(i)
    for comp, items in sorted(by_comp.items(), key=lambda kv: -len(kv[1])):
        if len(items) < 2:
            continue
        gaps = [(db.days_since(a["reported_date"]) - db.days_since(b["reported_date"])) for a, b in zip(items, items[1:])]
        facts.append(Fact(
            f"Recurring: {comp}",
            f"{len(items)} incidents in {months} months (last {items[-1]['reported_date']}); "
            f"median gap {sorted(gaps)[len(gaps) // 2]} days",
            Source.COMPUTED, [i["incident_id"] for i in items]))
    sisters = db.rows("""SELECT i.machine_id, i.failure_component FROM incidents i JOIN machines m USING(machine_id)
                         WHERE m.type_code=? AND i.machine_id<>? AND i.reported_date>=?""",
                      (m["type_code"], machine_id, since))
    if sisters:
        cnt = Counter(s["failure_component"] for s in sisters)
        n_m = len({s["machine_id"] for s in sisters})
        top = ", ".join(f"{c} ({n})" for c, n in cnt.most_common(4))
        facts.append(Fact("Same issues on sister machines",
                          f"{len(sisters)} incidents on {n_m} machine(s) of the same type in {months} months. Most frequent: {top}",
                          Source.COMPUTED, ["incidents"]))
    return facts


def action_outcomes(actions: list[dict]) -> str:
    done = [a for a in actions if a["status"] == "Completed"]
    eff = Counter(a["effectiveness"] for a in done)
    parts = [f"{n} {k.lower()}" for k, n in eff.items()]
    return f"{len(done)}/{len(actions)} completed" + (f" ({', '.join(parts)})" if parts else "")

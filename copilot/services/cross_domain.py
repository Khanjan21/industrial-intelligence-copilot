"""Cross-Domain Intelligence (module F) + Corrective Action Intelligence (module H).

Connects maintenance execution, condition monitoring, incidents, quality complaints
and CAPA. Everything is computed from records; every finding lists its record ids and
is phrased as a pattern / potential relationship, never as established causation.
"""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta

from .. import db
from ..evidence import Fact, Source
from . import symptoms as sym

# Failure component -> PM task keywords that maintain it
COMPONENT_TASKS = {
    "Lubrication system": ("lubricat", "greas", "oil"),
    "Main drive bearing": ("bearing", "lubricat", "greas", "vibration"),
    "Temperature sensor": ("calibrat", "thermocouple", "temperature"),
    "Sealing heater": ("heater", "calibrat"),
    "Sealing jaws": ("jaw",),
    "Drive belt": ("belt",),
    "Pneumatic system": ("pneumatic", "frl"),
    "Filters": ("filter",),
    "Gearbox": ("gearbox", "oil"),
    "Film / foil feed": ("registration", "film"),
    "Shaft coupling": ("vibration", "alignment"),
    "Load cell": ("load cell", "calibrat"),
    "Nozzles": ("nozzle",),
    "Punches and dies": ("punch",),
}
QUALITY_COMPONENTS = {"Sealing heater", "Temperature sensor", "Sealing jaws", "Main drive bearing", "Lubrication system",
                      "Pneumatic system", "Film / foil feed", "Packaging material", "Changeover / setup", "Shaft coupling"}
PATTERN_NOTE = "Pattern in historical records - a potential relationship to investigate, not proof of causation."


def _iso(d: date) -> str:
    return d.isoformat()


def _machine(mid: str) -> dict | None:
    return db.one("SELECT machine_id, type_code, machine_type FROM machines WHERE machine_id=?", (mid,))


# ----------------------------------------------------------------------------- 1. maintenance gaps
def deferred_before_incidents(mid: str, months: int = 36, window: int = 45) -> dict:
    since = _iso(db.today() - timedelta(days=30 * months))
    incs = db.rows("""SELECT incident_id, reported_date, failure_component, title FROM incidents
                      WHERE machine_id=? AND reported_date>=? ORDER BY reported_date""", (mid, since))
    deferred = db.rows("""SELECT r.mr_id, r.date, a.activity, a.result FROM maintenance_activities a
                          JOIN maintenance_records r USING(mr_id)
                          WHERE r.machine_id=? AND a.result LIKE 'Not performed%' AND r.date>=?""",
                       (mid, _iso(date.fromisoformat(since) - timedelta(days=window))))
    rows, by_comp = [], defaultdict(lambda: [0, 0])
    for i in incs:
        keys = COMPONENT_TASKS.get(i["failure_component"])
        if not keys:
            continue
        d = date.fromisoformat(i["reported_date"])
        prior = [x for x in deferred if _iso(d - timedelta(days=window)) <= x["date"] < i["reported_date"]
                 and any(k in x["activity"].lower() for k in keys)]
        by_comp[i["failure_component"]][1] += 1
        if prior:
            by_comp[i["failure_component"]][0] += 1
            rows.append(dict(incident=i, deferred=prior))
    facts = []
    for comp, (hit, total) in sorted(by_comp.items(), key=lambda kv: -kv[1][0]):
        if hit:
            refs = [r["incident"]["incident_id"] for r in rows if r["incident"]["failure_component"] == comp]
            refs += sorted({x["mr_id"] for r in rows if r["incident"]["failure_component"] == comp for x in r["deferred"]})
            facts.append(Fact(f"Deferred PM before {comp.lower()} incidents",
                              f"In {hit} of {total} {comp.lower()} incident(s), a related PM task had been recorded as "
                              f"'Not performed' within the {window} days before the failure",
                              Source.COMPUTED, refs, note=PATTERN_NOTE))
    return dict(facts=facts, rows=rows)


# ----------------------------------------------------------------------------- 2. condition before incidents
def precursor_trends(mid: str) -> dict:
    """Did vibration / temperature rise in the 7 days before past incidents (vs the 30 days before that)?

    Thresholds follow the documents: vibration rise >25% (SOP-MNT-005 §6.2);
    temperature >= baseline + 10 C (OEM manual §8 alert zone)."""
    readings = {r["reading_date"]: r for r in db.rows(
        "SELECT reading_date, vibration_mm_s, max_temp_c FROM condition_readings WHERE machine_id=?", (mid,))}
    if not readings:
        return dict(facts=[], rows=[])
    manual = db.scalar("SELECT manual_doc_id FROM machines WHERE machine_id=?", (mid,))
    incs = db.rows("""SELECT incident_id, reported_date, symptoms, failure_component, title FROM incidents
                      WHERE machine_id=? AND reported_date>=? ORDER BY reported_date""", (mid, min(readings)))
    out, facts = [], []
    rules = [("vibration", "vibration_mm_s", {"vibration", "noise"}, "pct", 25.0, "rose >25% above baseline", "SOP-MNT-005"),
             ("temperature", "max_temp_c", {"overheating"}, "abs", 10.0, "reached baseline +10 C or more", f"{manual} §8")]
    for metric, field, symptom_keys, kind, limit, phrase, doc in rules:
        relevant = [i for i in incs if sym.parse_incident_symptoms(i["symptoms"]) & symptom_keys]
        rose = []
        for i in relevant:
            d = date.fromisoformat(i["reported_date"])
            pre = [readings[_iso(d - timedelta(days=k))][field] for k in range(1, 8) if _iso(d - timedelta(days=k)) in readings]
            base = [readings[_iso(d - timedelta(days=k))][field] for k in range(8, 38) if _iso(d - timedelta(days=k)) in readings]
            if len(pre) < 3 or len(base) < 10:
                continue
            b = statistics.median(base)
            change = 100 * (max(pre) - b) / b
            out.append(dict(incident_id=i["incident_id"], date=i["reported_date"], metric=metric,
                            baseline=round(b, 2), peak_before=round(max(pre), 2), change_pct=round(change, 1),
                            change_abs=round(max(pre) - b, 1), title=i["title"]))
            if (change if kind == "pct" else max(pre) - b) >= limit:
                rose.append(i["incident_id"])
        n = sum(1 for r in out if r["metric"] == metric)
        if n:
            facts.append(Fact(f"{metric.capitalize()} rise before past incidents",
                              f"Before {len(rose)} of {n} past {metric}-related incident(s) with sensor data, {metric} "
                              f"{phrase} in the preceding 7 days (threshold per {doc})",
                              Source.COMPUTED, rose + ["condition_readings", doc],
                              note="Useful as an early-warning reference for the current trend; " + PATTERN_NOTE.lower()))
    return dict(facts=facts, rows=out)


# ----------------------------------------------------------------------------- 3. incidents -> complaints
def incident_complaint_links(mid: str, months: int = 36) -> dict:
    since = _iso(db.today() - timedelta(days=30 * months))
    incs = [i for i in db.rows("""SELECT incident_id, reported_date, failure_component, title FROM incidents
                                  WHERE machine_id=? AND reported_date>=?""", (mid, since))
            if i["failure_component"] in QUALITY_COMPONENTS]
    rows = []
    for i in incs:
        d = date.fromisoformat(i["reported_date"])
        comps = db.rows("""SELECT DISTINCT c.complaint_id, c.received_date, c.defect_category, c.linked_incident_id, c.batch_no
                           FROM quality_complaints c JOIN batch_equipment be ON be.batch_no = c.batch_no
                           WHERE be.machine_id=? AND be.stage_date BETWEEN ? AND ?""",
                        (mid, _iso(d - timedelta(days=6)), _iso(d + timedelta(days=1))))
        if comps:
            rows.append(dict(incident=i, complaints=comps,
                             documented=[c for c in comps if c["linked_incident_id"] == i["incident_id"]]))
    facts = []
    if incs:
        n_doc = sum(1 for r in rows if r["documented"])
        refs = [r["incident"]["incident_id"] for r in rows][:12]
        facts.append(Fact("Equipment incidents followed by complaints",
                          f"{len(rows)} of {len(incs)} quality-relevant incident(s) on {mid} were followed by complaints on "
                          f"batches packed in the incident window (6 days before to 1 day after); "
                          f"{n_doc} of these have a documented link from the complaint investigation",
                          Source.COMPUTED, refs, note=PATTERN_NOTE))
    return dict(facts=facts, rows=rows)


# ----------------------------------------------------------------------------- 4. learned symptom -> defect associations
def symptom_defect_associations(type_code: str | None = None) -> list[dict]:
    """From documented complaint->incident links: which incident symptoms co-occurred with which defects."""
    sql = """SELECT i.symptoms, c.defect_category, c.complaint_id, i.incident_id FROM quality_complaints c
             JOIN incidents i ON i.incident_id = c.linked_incident_id JOIN machines m ON m.machine_id = i.machine_id"""
    params: tuple = ()
    if type_code:
        sql += " WHERE m.type_code = ?"
        params = (type_code,)
    pairs: dict[tuple, list[str]] = defaultdict(list)
    for r in db.rows(sql, params):
        for s in sym.parse_incident_symptoms(r["symptoms"]):
            pairs[(s, r["defect_category"])].append(r["complaint_id"])
    return sorted(({"symptom": s, "defect": d, "documented_links": len(c), "complaints": c[:8]}
                   for (s, d), c in pairs.items()), key=lambda x: -x["documented_links"])


def association_facts(symptoms: list[str], type_code: str | None) -> list[Fact]:
    assoc = [a for a in symptom_defect_associations(type_code) if a["symptom"] in symptoms]
    if not assoc:
        return []
    top = assoc[:6]
    return [Fact("Documented symptom-to-defect links",
                 "; ".join(f"'{a['symptom']}' incidents ↔ '{a['defect']}' complaints ({a['documented_links']})" for a in top),
                 Source.COMPUTED, sorted({c for a in top for c in a["complaints"][:3]}),
                 note="Counts of complaint investigations that documented a link to an incident with that symptom.")]


# ----------------------------------------------------------------------------- 5. repeat part replacement
def repeat_parts(mid: str, months: int = 24) -> list[Fact]:
    since = _iso(db.today() - timedelta(days=30 * months))
    rows = db.rows("""SELECT r.date, r.mr_id, pr.part_no, p.description, p.category, p.typical_life_hours
                      FROM parts_replaced pr JOIN maintenance_records r USING(mr_id) JOIN parts p USING(part_no)
                      WHERE r.machine_id=? AND r.date>=? AND p.category NOT IN ('Lubricant','Consumable')
                      ORDER BY r.date""", (mid, since))
    by_part: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_part[r["part_no"]].append(r)
    facts = []
    for part, items in sorted(by_part.items(), key=lambda kv: -len(kv[1])):
        if len(items) < 2:
            continue
        dates = [date.fromisoformat(x["date"]) for x in items]
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        life = f"; catalog typical life {items[0]['typical_life_hours']:,} running hours" if items[0]["typical_life_hours"] else ""
        facts.append(Fact(f"Repeat replacement: {items[0]['description']}",
                          f"{part} replaced {len(items)} times in {months} months (median {statistics.median(gaps):.0f} days "
                          f"apart, last {items[-1]['date']}){life}",
                          Source.COMPUTED, [x["mr_id"] for x in items]))
    return facts


# ----------------------------------------------------------------------------- module H: corrective actions
def action_history(incident_ids: list[str]) -> list[dict]:
    """Aggregate corrective/preventive actions used in the given (similar) incidents."""
    if not incident_ids:
        return []
    ph = ",".join("?" * len(incident_ids))
    acts = db.rows(f"""SELECT ca.*, i.machine_id, i.failure_component FROM corrective_actions ca
                       JOIN incidents i USING(incident_id) WHERE ca.incident_id IN ({ph})""", incident_ids)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for a in acts:
        groups[(a["action_type"], a["description"])].append(a)
    out = []
    for (atype, desc), items in groups.items():
        eff = Counter(a["effectiveness"] for a in items if a["status"] == "Completed")
        verified = eff["Effective"] + eff["Partially Effective"] + eff["Not Effective"]
        recurred = sum(1 for a in items if a["recurrence_within_90d"] == "Yes")
        out.append(dict(
            action_type=atype, action=desc, times_used=len(items),
            incidents=sorted({a["incident_id"] for a in items}), machines=sorted({a["machine_id"] for a in items}),
            effective=eff["Effective"], partially=eff["Partially Effective"], not_effective=eff["Not Effective"],
            not_verified=eff["Not Verified"], open=sum(1 for a in items if a["status"] != "Completed"),
            effective_rate=round(100 * eff["Effective"] / verified) if verified else None,
            recurrence=f"{recurred}/{len(items)}"))
    return sorted(out, key=lambda x: (x["action_type"] != "Corrective", -x["times_used"]))


def open_actions(mid: str) -> list[dict]:
    return db.rows("""SELECT ca.ca_id, ca.incident_id, ca.action_type, ca.description, ca.status, ca.target_date,
                             ca.effectiveness, ca.verification_notes, t.name AS owner
                      FROM corrective_actions ca LEFT JOIN technicians t ON t.technician_id = ca.owner_id
                      WHERE ca.machine_id=? AND (ca.status<>'Completed' OR ca.effectiveness='Not Verified')
                      ORDER BY ca.target_date DESC""", (mid,))


def open_action_facts(mid: str) -> list[Fact]:
    rows = open_actions(mid)
    facts = []
    pending = [r for r in rows if r["status"] != "Completed"]
    unverified = [r for r in rows if r["status"] == "Completed" and r["effectiveness"] == "Not Verified"]
    if pending:
        facts.append(Fact("Open / overdue actions", "; ".join(f"{r['ca_id']} ({r['incident_id']}): {r['description']} - {r['status']}"
                                                                for r in pending[:5]), Source.RECORD, [r["ca_id"] for r in pending]))
    if unverified:
        facts.append(Fact("Actions awaiting effectiveness check",
                          "; ".join(f"{r['ca_id']} ({r['incident_id']}): {r['description']}" for r in unverified[:5]),
                          Source.RECORD, [r["ca_id"] for r in unverified],
                          note="A recurrence now would indicate these actions may not have been effective."))
    return facts


# ----------------------------------------------------------------------------- all together
def machine_insights(mid: str, problem_symptoms: list[str] | None = None) -> dict:
    m = _machine(mid)
    if not m:
        return dict(facts=[Fact("Machine", f"Unknown machine {mid}", Source.MISSING)], sections={})
    gaps = deferred_before_incidents(mid)
    pre = precursor_trends(mid)
    links = incident_complaint_links(mid)
    sections = {
        "Maintenance execution ↔ incidents": gaps["facts"],
        "Condition monitoring ↔ incidents": pre["facts"],
        "Incidents ↔ quality complaints": links["facts"] + association_facts(problem_symptoms or [], m["type_code"]),
        "Parts": repeat_parts(mid),
        "Corrective actions": open_action_facts(mid),
    }
    for k, v in sections.items():
        if not v:
            sections[k] = [Fact(k, "No pattern found in the available records.", Source.MISSING)]
    return dict(sections=sections, gaps=gaps["rows"], precursors=pre["rows"], links=links["rows"])


def timeline(mid: str, months: int = 24) -> list[dict]:
    """Events from all domains on one time axis (for the cross-domain timeline chart)."""
    since = _iso(db.today() - timedelta(days=30 * months))
    ev = [dict(date=r["reported_date"], lane="Incidents", id=r["incident_id"], label=r["title"])
          for r in db.rows("SELECT * FROM incidents WHERE machine_id=? AND reported_date>=?", (mid, since))]
    ev += [dict(date=r["date"], lane="PM tasks not performed", id=r["mr_id"], label=r["activity"])
           for r in db.rows("""SELECT r.date, r.mr_id, a.activity FROM maintenance_activities a JOIN maintenance_records r USING(mr_id)
                               WHERE r.machine_id=? AND r.date>=? AND a.result LIKE 'Not performed%'""", (mid, since))]
    ev += [dict(date=r["date"], lane="Parts replaced", id=r["mr_id"], label=r["description"])
           for r in db.rows("""SELECT r.date, r.mr_id, p.description FROM parts_replaced pr JOIN maintenance_records r USING(mr_id)
                               JOIN parts p USING(part_no) WHERE r.machine_id=? AND r.date>=?
                               AND p.category NOT IN ('Lubricant','Consumable')""", (mid, since))]
    ev += [dict(date=r["received_date"], lane="Quality complaints", id=r["complaint_id"], label=r["defect_category"])
           for r in db.rows("SELECT * FROM quality_complaints WHERE associated_machine_id=? AND received_date>=?", (mid, since))]
    return ev

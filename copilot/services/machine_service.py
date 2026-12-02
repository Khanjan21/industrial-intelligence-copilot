"""Machine & Maintenance Intelligence (modules A + B).

Deterministic SQL only - no LLM. Every returned fact carries the record ids it
came from, and missing information is reported explicitly instead of guessed.
"""
from __future__ import annotations

import re
import statistics
from datetime import date, timedelta

from .. import db
from ..evidence import Fact, Source

# Condition-monitoring limits as documented in SOP-MNT-005 §6.2 and the OEM manuals §8
VIB_ZONES = [(2.8, "A (good)"), (4.5, "B (acceptable - trend)"), (7.1, "C (alert - plan maintenance)"),
             (float("inf"), "D (danger - stop machine)")]
VIB_REF = "SOP-MNT-005 §6.2"
SEAL_DEV_LIMIT = 5.0  # +/- C, OEM manual §8 (sealing temperature deviation)


# ----------------------------------------------------------------------------- lookup
def all_machines() -> list[dict]:
    return db.rows("""SELECT m.machine_id, m.machine_name, m.machine_type, m.type_code, m.criticality, m.status,
                             l.line_name, p.plant_name
                      FROM machines m JOIN production_lines l USING(line_id) JOIN plants p USING(plant_id)
                      ORDER BY m.machine_id""")


TYPE_ALIASES = {  # words people use for each machine type
    "FFS": ("sachet", "packing machine", "packaging machine", "ffs", "form fill seal", "pouch"),
    "BLS": ("blister",),
    "CTN": ("carton", "cartoner", "cartoning"),
    "TPR": ("tablet press", "compression machine", "press"),
    "CPF": ("capsule",),
    "CMP": ("compressor", "air compressor"),
}


def resolve_machine_ids(text: str) -> list[str]:
    """Find machines mentioned in free text, by id ('pkg 204', 'PKG204') or by everyday name
    ('Sachet Packing Machine 4', 'sachet machine 2', 'the tablet press', 'compressor').
    A name that fits several machines without a number (e.g. 'sachet machine') resolves to none."""
    machines = all_machines()
    norm = re.sub(r"[\s_]+", "-", text.upper())
    found: list[tuple[int, str]] = []                      # (position in text, machine id)
    for m in machines:
        hit = re.search(rf"(?<![A-Z0-9]){re.escape(m['machine_id']).replace(chr(92) + '-', '-?')}(?![0-9])", norm)
        if hit:
            found.append((hit.start(), m["machine_id"]))
    low = " " + re.sub(r"[^a-z0-9 ]", " ", text.lower()) + " "
    for code, aliases in TYPE_ALIASES.items():
        alias_hits = [mt.start() for a in aliases for mt in re.finditer(rf"\b{re.escape(a)}", low)]
        if not alias_hits:
            continue
        group = [m for m in machines if m["type_code"] == code]
        nums = [(mt.start(1), mt.group(1)) for mt in
                re.finditer(r"\b(?:machine|press|filler|compressor|no|number|#)?\s*(\d{1,2})\b", low)]
        hit = [(pos, m) for m in group for pos, n in nums if m["machine_name"].split()[-1] == n]
        if hit:
            found += [(pos, m["machine_id"]) for pos, m in hit]
        elif len(group) == 1:
            found.append((min(alias_hits), group[0]["machine_id"]))
    return list(dict.fromkeys(mid for _, mid in sorted(found)))  # in the order the user mentioned them


def get_machine(mid: str) -> dict | None:
    return db.one("""
        SELECT m.*, l.line_name, l.area, p.plant_id, p.plant_name, p.location, c.company_name,
               d.title AS manual_title, d.version AS manual_version
        FROM machines m JOIN production_lines l USING(line_id) JOIN plants p USING(plant_id)
        LEFT JOIN companies c USING(company_id)
        LEFT JOIN documents d ON d.doc_id = m.manual_doc_id
        WHERE m.machine_id = ?""", (mid,))


# ----------------------------------------------------------------------------- maintenance
def maintenance_records(mid: str, limit: int | None = None, since: str | None = None,
                        types: tuple[str, ...] | None = None) -> list[dict]:
    sql = """SELECT r.*, t.name AS technician_name FROM maintenance_records r
             LEFT JOIN technicians t ON t.technician_id = r.technician_id WHERE r.machine_id = ?"""
    params: list = [mid]
    if since:
        sql += " AND r.date >= ?"
        params.append(since)
    if types:
        sql += f" AND r.maintenance_type IN ({','.join('?' * len(types))})"
        params.extend(types)
    sql += " ORDER BY r.date DESC, r.mr_id DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    recs = db.rows(sql, params)
    if not recs:
        return []
    ids = [r["mr_id"] for r in recs]
    ph = ",".join("?" * len(ids))
    acts, parts = {}, {}
    for a in db.rows(f"SELECT mr_id, activity, result FROM maintenance_activities WHERE mr_id IN ({ph}) ORDER BY activity_id", ids):
        acts.setdefault(a["mr_id"], []).append(a)
    for p in db.rows(f"""SELECT pr.mr_id, pr.part_no, p.description, pr.quantity, pr.reason FROM parts_replaced pr
                         JOIN parts p USING(part_no) WHERE pr.mr_id IN ({ph})""", ids):
        parts.setdefault(p["mr_id"], []).append(p)
    for r in recs:
        r["activities"] = acts.get(r["mr_id"], [])
        r["parts"] = parts.get(r["mr_id"], [])
        r["days_ago"] = db.days_since(r["date"])
        r["deferred_tasks"] = [a["activity"] for a in r["activities"] if a["result"].startswith("Not performed")]
    return recs


def last_maintenance(mid: str, preventive_only: bool = False) -> dict | None:
    types = ("Preventive", "Calibration") if preventive_only else None
    recs = maintenance_records(mid, limit=1, types=types)
    return recs[0] if recs else None


def schedule(mid: str) -> list[dict]:
    out = db.rows("""SELECT s.*, d.title AS procedure_title FROM maintenance_schedule s
                     LEFT JOIN documents d ON d.doc_id = s.procedure_doc_id
                     WHERE s.machine_id = ? ORDER BY s.next_due_date""", (mid,))
    for s in out:
        # status is recomputed against today so it never goes stale
        if s["next_due_date"] and s["last_done_date"]:
            delta = (date.fromisoformat(s["next_due_date"]) - db.today()).days
            s["days_until_due"] = delta
            s["status"] = "Overdue" if delta < 0 else ("Due soon" if delta <= 7 else "Scheduled")
        else:
            s["days_until_due"] = None
    return out


def parts_history(mid: str, since: str | None = None) -> list[dict]:
    sql = """SELECT r.date, r.mr_id, r.maintenance_type, r.linked_incident_id, pr.part_no, p.description,
                    p.category, pr.quantity, pr.reason
             FROM parts_replaced pr JOIN maintenance_records r USING(mr_id) JOIN parts p USING(part_no)
             WHERE r.machine_id = ?"""
    params: list = [mid]
    if since:
        sql += " AND r.date >= ?"
        params.append(since)
    return db.rows(sql + " ORDER BY r.date DESC", params)


def incidents(mid: str, limit: int | None = None) -> list[dict]:
    sql = "SELECT * FROM incidents WHERE machine_id = ? ORDER BY reported_date DESC"
    return db.rows(sql + (f" LIMIT {int(limit)}" if limit else ""), (mid,))


def maintenance_stats(mid: str, months: int = 12) -> dict:
    since = (db.today() - timedelta(days=30 * months)).isoformat()
    by_type = {r["maintenance_type"]: r["n"] for r in db.rows(
        "SELECT maintenance_type, COUNT(*) n FROM maintenance_records WHERE machine_id=? AND date>=? GROUP BY 1",
        (mid, since))}
    pm_dates = [r["date"] for r in db.rows(
        "SELECT date FROM maintenance_records WHERE machine_id=? AND maintenance_type IN ('Preventive','Calibration') "
        "AND date>=? ORDER BY date", (mid, since))]
    gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(pm_dates, pm_dates[1:])]
    tasks = db.one("""SELECT COUNT(*) total, SUM(a.result LIKE 'Not performed%') deferred
                      FROM maintenance_activities a JOIN maintenance_records r USING(mr_id)
                      WHERE r.machine_id=? AND r.date>=? AND r.maintenance_type IN ('Preventive','Calibration')""",
                   (mid, since))
    inc = db.one("""SELECT COUNT(*) n, COALESCE(SUM(downtime_hours),0) downtime FROM incidents
                    WHERE machine_id=? AND reported_date>=?""", (mid, since))
    total, deferred = tasks["total"] or 0, tasks["deferred"] or 0
    return dict(
        period_months=months, since=since, records_by_type=by_type,
        pm_count=len(pm_dates), avg_pm_interval_days=round(statistics.mean(gaps), 1) if gaps else None,
        pm_tasks_total=total, pm_tasks_deferred=deferred,
        pm_task_completion_pct=round(100 * (total - deferred) / total, 1) if total else None,
        incidents=inc["n"], downtime_hours=round(inc["downtime"], 1),
        mtbf_days=round(30 * months / inc["n"], 1) if inc["n"] else None,
    )


# ----------------------------------------------------------------------------- condition monitoring
def vib_zone(v: float) -> str:
    return next(z for limit, z in VIB_ZONES if v < limit)


def condition_trend(mid: str, days: int = 90, recent: int = 7) -> dict:
    readings = db.rows("""SELECT * FROM condition_readings WHERE machine_id=? AND reading_date>=?
                          ORDER BY reading_date""", (mid, (db.today() - timedelta(days=days)).isoformat()))
    findings: list[Fact] = []
    if not readings:
        findings.append(Fact("Condition monitoring", "No condition-monitoring readings available for this machine.",
                             Source.MISSING))
        return dict(readings=[], findings=findings)
    cut = (db.today() - timedelta(days=recent)).isoformat()
    base_cut = (db.today() - timedelta(days=recent + 30)).isoformat()
    rec = [r for r in readings if r["reading_date"] > cut]
    base = [r for r in readings if base_cut < r["reading_date"] <= cut]
    refs = ["condition_readings"]
    if not rec or not base:
        findings.append(Fact("Condition trend", "Not enough recent readings to evaluate a trend.", Source.MISSING))
        return dict(readings=readings, findings=findings)

    def med(rows_, key):
        vals = [r[key] for r in rows_ if r[key] is not None]
        return statistics.median(vals) if vals else None

    latest = rec[-1]
    v_now, v_base = latest["vibration_mm_s"], med(base, "vibration_mm_s")
    v_change = 100 * (v_now - v_base) / v_base
    findings.append(Fact(
        "Vibration", f"{v_now} mm/s on {latest['reading_date']} - zone {vib_zone(v_now)}; 30-day baseline "
                     f"{v_base:.1f} mm/s ({v_change:+.0f}%)", Source.COMPUTED, refs + [VIB_REF],
        note="Rise >25% between readings warrants investigation (SOP-MNT-005)" if v_change > 25 else None))
    t_now, t_base = med(rec, "max_temp_c"), med(base, "max_temp_c")
    findings.append(Fact(
        "Temperature", f"Last {recent} days median max temperature {t_now:.1f} C vs 30-day baseline {t_base:.1f} C "
                       f"({t_now - t_base:+.1f} C); latest {latest['max_temp_c']} C", Source.COMPUTED, refs))
    seals_rec = [r["sealing_temp_c"] for r in rec if r["sealing_temp_c"] is not None]
    seals_base = [r["sealing_temp_c"] for r in base if r["sealing_temp_c"] is not None]
    if len(seals_rec) > 2 and len(seals_base) > 2:
        sb = statistics.median(seals_base)
        worst = max(seals_rec, key=lambda x: abs(x - sb))
        findings.append(Fact(
            "Sealing temperature stability",
            f"Last {recent} days std-dev {statistics.pstdev(seals_rec):.1f} C (baseline {statistics.pstdev(seals_base):.1f} C); "
            f"largest deviation {worst - sb:+.1f} C from baseline median {sb:.1f} C",
            Source.COMPUTED, refs,
            note=f"Deviation beyond +/-{SEAL_DEV_LIMIT:.0f} C is outside the OEM limit (manual §8)"
            if abs(worst - sb) > SEAL_DEV_LIMIT else None))
    alarms = sum(r["alarm_count"] for r in rec)
    alarms_base = sum(r["alarm_count"] for r in base) / max(1, len(base)) * len(rec)
    findings.append(Fact("Alarms", f"{alarms} alarms in last {recent} days (baseline expectation ~{alarms_base:.0f})",
                         Source.COMPUTED, refs))
    return dict(readings=readings, findings=findings)


# ----------------------------------------------------------------------------- consolidated facts
def machine_facts(mid: str) -> list[Fact]:
    """Evidence-backed overview used by Machine 360 and the investigation copilot."""
    m = get_machine(mid)
    if not m:
        return [Fact("Machine", f"No machine with id '{mid}' exists in the equipment master.", Source.MISSING)]
    facts = [Fact("Machine", f"{m['machine_id']} - {m['machine_name']} ({m['machine_type']})", Source.RECORD, [mid]),
             Fact("Manufacturer / model", f"{m['manufacturer']} {m['model']}, S/N {m['serial_no']}", Source.RECORD, [mid]),
             Fact("Location", f"{m['line_name']}, {m['plant_name']}, {m['company_name']}", Source.RECORD, [mid]),
             Fact("Criticality / status", f"{m['criticality']} / {m['status']}", Source.RECORD, [mid]),
             Fact("Installed", m["install_date"] or "Not recorded",
                  Source.RECORD if m["install_date"] else Source.MISSING, [mid])]
    if m["notes"]:
        facts.append(Fact("Note", m["notes"], Source.RECORD, [mid]))

    last = last_maintenance(mid)
    if not last:
        facts.append(Fact("Maintenance history", "No maintenance records exist for this machine.", Source.MISSING))
    else:
        facts.append(Fact("Last maintenance",
                          f"{last['date']} ({last['days_ago']} days ago) - {last['maintenance_type']}, {last['status']}",
                          Source.RECORD, [last["mr_id"]]))
        done = [f"{a['activity']}: {a['result']}" for a in last["activities"] if not a["result"].startswith("Not performed")]
        if done:
            facts.append(Fact("Activities performed (last maintenance)", "; ".join(done), Source.RECORD, [last["mr_id"]]))
        if last["deferred_tasks"]:
            facts.append(Fact("Tasks NOT performed (last maintenance)", "; ".join(last["deferred_tasks"]),
                              Source.RECORD, [last["mr_id"]]))
        if last["observations"]:
            facts.append(Fact("Technician observations (last maintenance)", last["observations"], Source.RECORD, [last["mr_id"]]))
        if last["maintenance_type"] not in ("Preventive", "Calibration"):
            lpm = last_maintenance(mid, preventive_only=True)
            if lpm:
                facts.append(Fact("Last preventive maintenance", f"{lpm['date']} ({lpm['days_ago']} days ago)",
                                  Source.RECORD, [lpm["mr_id"]]))

    since90 = (db.today() - timedelta(days=90)).isoformat()
    parts = parts_history(mid, since90)
    repl = [p for p in parts if p["category"] not in ("Lubricant", "Consumable")]
    if repl:
        facts.append(Fact("Parts replaced (last 90 days)",
                          "; ".join(f"{p['date']}: {p['description']} ({p['part_no']}) x{p['quantity']}" for p in repl),
                          Source.RECORD, sorted({p["mr_id"] for p in repl})))
    elif last:
        facts.append(Fact("Parts replaced (last 90 days)", "No non-consumable parts replaced in the last 90 days.",
                          Source.RECORD))

    sched = schedule(mid)
    overdue = [s for s in sched if s["status"] == "Overdue"]
    if overdue:
        facts.append(Fact("Overdue maintenance",
                          "; ".join(f"{s['task']} (due {s['next_due_date']}, {-s['days_until_due']} days overdue, "
                                    f"last done {s['last_done_date']})" for s in overdue),
                          Source.RECORD, [s["schedule_id"] for s in overdue]))
    upcoming = [s for s in sched if s["status"] == "Due soon"]
    if upcoming:
        facts.append(Fact("Due within 7 days", "; ".join(f"{s['task']} ({s['next_due_date']})" for s in upcoming),
                          Source.RECORD, [s["schedule_id"] for s in upcoming]))

    inc = incidents(mid)
    if inc:
        recent = inc[:3]
        facts.append(Fact("Previous issues (most recent)",
                          "; ".join(f"{i['incident_id']} {i['reported_date']}: {i['title']}" for i in recent),
                          Source.RECORD, [i["incident_id"] for i in recent]))
        open_ = [i for i in inc if i["status"] != "Closed"]
        if open_:
            facts.append(Fact("Open incidents", "; ".join(f"{i['incident_id']}: {i['title']} ({i['status']})" for i in open_),
                              Source.RECORD, [i["incident_id"] for i in open_]))
    else:
        facts.append(Fact("Incident history", "No incidents recorded for this machine.", Source.MISSING))

    facts.extend(condition_trend(mid)["findings"])
    return facts

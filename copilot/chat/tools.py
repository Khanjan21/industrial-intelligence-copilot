"""Chat tools: every answer the chatbot gives comes from one of these functions.

Each tool wraps a tested service and returns a ToolResult: a short text, tables built
directly from SQLite rows (never re-typed by the LLM), optional chart data, the record /
document ids used, and file downloads. Only `ask_documents` and `investigate_problem`
involve the LLM, and both verify its output.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta

import pandas as pd

from .. import config as cfg
from .. import db
from ..evidence import Fact, Source
from ..services import complaint_service as csvc
from ..services import cross_domain as cd
from ..services import doc_qa
from ..services import incident_service as isvc
from ..services import investigation as inv_svc
from ..services import machine_service as ms
from ..services import report as rpt


@dataclass
class ToolResult:
    text: str
    tables: list[tuple[str, pd.DataFrame]] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)
    chart: pd.DataFrame | None = None
    sources: list[str] = field(default_factory=list)
    downloads: list[tuple[str, bytes, str, str]] = field(default_factory=list)
    kind: Source = Source.RECORD          # main provenance of the answer
    note: str | None = None               # trust caveat shown under the answer
    removed: list[str] = field(default_factory=list)   # LLM statements removed by verifiers
    plot: dict | None = None              # generic chart: {df, x, y, kind: line|bar, title, x_type}


@dataclass
class ChatState:
    machine_id: str | None = None
    investigation: inv_svc.Investigation | None = None
    last_problem: str | None = None       # last machine problem described (for follow-up questions)


def _name(mid: str) -> str:
    m = ms.get_machine(mid)
    return f"{m['machine_name']} ({mid})" if m else mid


def _df(rows: list[dict], cols: dict[str, str]) -> pd.DataFrame:
    """Rows from SQLite -> DataFrame with readable column names (values untouched)."""
    if not rows:
        return pd.DataFrame(columns=list(cols.values()))
    return pd.DataFrame(rows)[list(cols)].rename(columns=cols)


def doc_display_name(meta: dict) -> str:
    """'MAN-BLS-100' -> 'Manual for Blister Packing Machine 1'; SOP/WI -> 'SOP: <title>'."""
    if meta["doc_type"] == "Equipment Manual":
        names = [r["machine_name"] for r in db.rows("SELECT machine_name FROM machines WHERE manual_doc_id=?",
                                                     (meta["doc_id"],))]
        if len(names) > 1 and len({n.rsplit(" ", 1)[0] for n in names}) == 1:   # "Sachet Packing Machines 1, 2 and 4"
            nums = [n.rsplit(" ", 1)[1] for n in names]
            return f"Manual for {names[0].rsplit(' ', 1)[0]}s {', '.join(nums[:-1])} and {nums[-1]}"
        return f"Manual for {' / '.join(names)}" if names else meta["title"]
    prefix = {"Standard Operating Procedure": "SOP", "Work Instruction": "Work instruction"}.get(meta["doc_type"], "Document")
    return f"{prefix}: {meta['title']}"


def section_display(meta: dict) -> str:
    sec = meta["section"].split(" > ")[-1]
    m = re.match(r"^(\d+[A-Z]?(?:\.\d+)?)\.?\s+(.*)$", sec)
    return f"Section {m.group(1)} {m.group(2)}" if m else sec


def _facts_df(facts: list[Fact]) -> pd.DataFrame:
    return pd.DataFrame([{"Source": f.source.value, "Item": f.label, "Value": f.value,
                          "Records": ", ".join(r for r in f.refs[:5] if r != "condition_readings")} for f in facts])


# ----------------------------------------------------------------------------- machines & maintenance
def list_machines(state: ChatState) -> ToolResult:
    rows = db.rows("""SELECT m.machine_id, m.machine_name, m.machine_type, l.line_name, p.plant_name, m.criticality, m.status
                      FROM machines m JOIN production_lines l USING(line_id) JOIN plants p USING(plant_id) ORDER BY 1""")
    plants = sorted({r["plant_name"] for r in rows})
    return ToolResult(f"**{cfg.COMPANY_NAME}** has **{len(rows)} machines** across {len(plants)} plants "
                      f"({' and '.join(plants)}):",
                      [("Machines", _df(rows, {"machine_id": "ID", "machine_name": "Name", "machine_type": "Type",
                                               "line_name": "Line", "plant_name": "Plant", "criticality": "Criticality",
                                               "status": "Status"}))], sources=["machines"])


def machine_overview(state: ChatState, machine: str) -> ToolResult:
    facts = ms.machine_facts(machine)
    m = ms.get_machine(machine)
    return ToolResult(f"Overview of **{_name(machine)}** - {m['machine_type']}, {m['line_name']}:",
                      [("Machine overview", _facts_df(facts))], facts=facts,
                      sources=sorted({r for f in facts for r in f.refs}))


def last_maintenance(state: ChatState, machine: str) -> ToolResult:
    last = ms.last_maintenance(machine)
    if not last:
        return ToolResult(f"No maintenance records exist for **{_name(machine)}**.", kind=Source.MISSING)
    text = (f"**{_name(machine)}** was last maintained on **{last['date']}** ({last['days_ago']} days ago) - "
            f"{last['maintenance_type']} maintenance, status *{last['status']}*, by {last['technician_name']} "
            f"(work order {last['work_order_no']}).")
    if last["deferred_tasks"]:
        text += f"\n\n⚠️ **Not performed:** {', '.join(last['deferred_tasks'])}."
    if last["observations"]:
        text += f"\n\n**Technician observations:** {last['observations']}"
    tables = [("Activities performed", _df(last["activities"], {"activity": "Activity", "result": "Result"}))]
    if last["parts"]:
        tables.append(("Parts replaced", _df(last["parts"], {"part_no": "Part no.", "description": "Description",
                                                            "quantity": "Qty", "reason": "Reason"})))
    return ToolResult(text, tables, sources=[last["mr_id"]])


def maintenance_history(state: ChatState, machine: str, limit: int = 15, maintenance_type: str | None = None) -> ToolResult:
    types = (maintenance_type.capitalize(),) if maintenance_type else None
    recs = ms.maintenance_records(machine, limit=int(limit or 15), types=types)
    if not recs:
        return ToolResult(f"No maintenance records found for **{_name(machine)}**.", kind=Source.MISSING)
    stats = ms.maintenance_stats(machine)
    for r in recs:
        r["not_performed"] = ", ".join(r["deferred_tasks"]) or "-"
        r["parts_list"] = ", ".join(p["part_no"] for p in r["parts"]) or "-"
    text = (f"Last {len(recs)} maintenance records for **{_name(machine)}**. In the last 12 months: "
            f"{stats['pm_count']} preventive work orders, PM task completion {stats['pm_task_completion_pct']}%, "
            f"{stats['incidents']} incidents, {stats['downtime_hours']} h downtime.")
    return ToolResult(text, [("Maintenance history", _df(recs, {
        "date": "Date", "mr_id": "Record", "maintenance_type": "Type", "status": "Status", "summary": "Summary",
        "technician_name": "Technician", "not_performed": "Not performed", "parts_list": "Parts"}))],
        sources=[r["mr_id"] for r in recs])


def maintenance_schedule(state: ChatState, machine: str | None = None, only_overdue: bool = False) -> ToolResult:
    mids = [machine] if machine else [m["machine_id"] for m in ms.all_machines()]
    rows = []
    for mid in mids:
        for s in ms.schedule(mid):
            if only_overdue and s["status"] != "Overdue":
                continue
            rows.append({**s, "machine_name": ms.get_machine(mid)["machine_name"],
                         "overdue_days": -s["days_until_due"] if s["days_until_due"] is not None and s["days_until_due"] < 0 else None})
    rows.sort(key=lambda r: (r["status"] != "Overdue", r["next_due_date"] or ""))
    scope = f"**{_name(machine)}**" if machine else "all machines"
    if not rows:
        return ToolResult(f"No {'overdue ' if only_overdue else ''}PM tasks for {scope}.", kind=Source.RECORD)
    n_over = sum(r["status"] == "Overdue" for r in rows)
    return ToolResult(f"PM schedule for {scope}: **{n_over} overdue** task(s).",
                      [("PM schedule", _df(rows, {"machine_id": "Machine", "machine_name": "Name", "task": "Task",
                                                 "status": "Status", "last_done_date": "Last done", "next_due_date": "Next due",
                                                 "overdue_days": "Days overdue", "frequency_days": "Every (days)",
                                                 "procedure_doc_id": "Procedure"}))],
                      sources=[r["schedule_id"] for r in rows])


def parts_replaced(state: ChatState, machine: str, months: int = 24) -> ToolResult:
    since = (db.today() - timedelta(days=30 * int(months or 24))).isoformat()
    rows = ms.parts_history(machine, since)
    if not rows:
        return ToolResult(f"No parts replaced on **{_name(machine)}** in the last {months} months.", kind=Source.RECORD)
    repeat = cd.repeat_parts(machine, int(months or 24))
    text = f"{len(rows)} part replacement(s) on **{_name(machine)}** in the last {months} months."
    if repeat:
        text += "\n\n" + "\n".join(f"- 🔁 {f.value}" for f in repeat[:3])
    return ToolResult(text, [("Parts replaced", _df(rows, {"date": "Date", "part_no": "Part no.", "description": "Description",
                                                          "category": "Category", "quantity": "Qty", "reason": "Reason",
                                                          "linked_incident_id": "Incident", "mr_id": "Record"}))],
                      facts=repeat, sources=sorted({r["mr_id"] for r in rows}))


_DATE_WORDS = re.compile(r"\b(yesterday|today|on \d|\d{4}-\d{2}-\d{2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|"
                         r"\d{1,2}(st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|"
                         r"jul|aug|sep|oct|nov|dec)|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}\b|"
                         r"last week|this week|last month|this month|between|from .+ to|in (january|february|march|april|"
                         r"may|june|july|august|september|october|november|december))", re.I)


def sensor_history(machine: str, question: str) -> ToolResult | None:
    """Readings for the exact day/period asked about ('on 20 November', 'yesterday', 'last week')."""
    from ..services import production as P
    if not _DATE_WORDS.search(question):
        return None
    start, end, label = P.parse_period(question)
    rows = db.rows("""SELECT * FROM condition_readings WHERE machine_id=? AND reading_date BETWEEN ? AND ?
                      ORDER BY reading_date""", (machine, start.isoformat(), end.isoformat()))
    if not rows:
        first = db.scalar("SELECT MIN(reading_date) FROM condition_readings WHERE machine_id=?", (machine,))
        return ToolResult(f"There are no sensor readings for **{_name(machine)}** for {label}"
                          + (f" (readings are stored from {first} to {db.today()})." if first else "."), kind=Source.MISSING)
    df = pd.DataFrame(rows)
    if start == end:
        r = rows[0]
        text = (f"Sensor readings for **{_name(machine)}** on **{label}**:\n\n"
                f"- **Vibration:** {r['vibration_mm_s']} mm/s - zone {ms.vib_zone(r['vibration_mm_s'])}\n"
                f"- **Temperature:** average {r['avg_temp_c']} C, maximum {r['max_temp_c']} C\n"
                + (f"- **Sealing temperature:** {r['sealing_temp_c']} C\n" if r["sealing_temp_c"] is not None else "")
                + f"- **Alarms:** {r['alarm_count']}")
    else:
        text = (f"Sensor readings for **{_name(machine)}** for **{label}** ({len(rows)} days):\n\n"
                f"- **Vibration:** {df['vibration_mm_s'].min():.2f} to {df['vibration_mm_s'].max():.2f} mm/s "
                f"(highest on {df.loc[df['vibration_mm_s'].idxmax(), 'reading_date']}, zone "
                f"{ms.vib_zone(df['vibration_mm_s'].max()).split()[0]})\n"
                f"- **Maximum temperature:** {df['max_temp_c'].min():.1f} to {df['max_temp_c'].max():.1f} C\n"
                f"- **Alarms:** {int(df['alarm_count'].sum())} in total")
    table = df.drop(columns=["machine_id"]).rename(columns={
        "reading_date": "Date", "avg_temp_c": "Avg temp (C)", "max_temp_c": "Max temp (C)",
        "vibration_mm_s": "Vibration (mm/s)", "sealing_temp_c": "Sealing temp (C)", "speed_per_min": "Speed /min",
        "alarm_count": "Alarms"})
    return ToolResult(text, [(f"Daily readings - {label}", table)], chart=df if len(rows) > 1 else None,
                      kind=Source.RECORD, sources=["condition_readings"],
                      note="Stored daily condition-monitoring readings. Vibration zones per SOP-MNT-005 §6.2.")


def sensor_readings(state: ChatState, machine: str, days: int = 30, question: str = "") -> ToolResult:
    hist = sensor_history(machine, question)
    if hist:
        return hist
    days = max(7, int(days or 30))
    trend = ms.condition_trend(machine, days=max(37, days))
    if not trend["readings"]:
        return ToolResult(f"No condition-monitoring readings are available for **{_name(machine)}**.", kind=Source.MISSING)
    df = pd.DataFrame(trend["readings"])
    df = df[pd.to_datetime(df["reading_date"]) >= pd.Timestamp(db.today()) - pd.Timedelta(days=int(days or 30))]
    text = f"Sensor trend for **{_name(machine)}** (last {days} days):\n\n" + \
           "\n".join(f"- **{f.label}:** {f.value}" + (f" - _{f.note}_" if f.note else "") for f in trend["findings"])
    return ToolResult(text, [("Daily readings", df.drop(columns=["machine_id"]).iloc[::-1].rename(columns={
        "reading_date": "Date", "avg_temp_c": "Avg temp (C)", "max_temp_c": "Max temp (C)",
        "vibration_mm_s": "Vibration (mm/s)", "sealing_temp_c": "Sealing temp (C)", "speed_per_min": "Speed /min",
        "alarm_count": "Alarms"}))], facts=trend["findings"], chart=df, kind=Source.COMPUTED,
        sources=["condition_readings", "SOP-MNT-005"],
        note="Limits: vibration zones per SOP-MNT-005 §6.2; temperature limits per the equipment manual §8.")


# ----------------------------------------------------------------------------- whole plant
def plant_overview(state: ChatState, question: str = "") -> ToolResult:
    """All machines side by side: condition, overdue work, incidents, rejects - and which need attention."""
    today = db.today()
    y12 = (today - timedelta(days=365)).isoformat()
    w7 = (today - timedelta(days=7)).isoformat()
    rows, attention = [], []
    for m in ms.all_machines():
        mid = m["machine_id"]
        tr = {f.label: f for f in ms.condition_trend(mid, days=40)["findings"]}
        last = db.one("SELECT * FROM condition_readings WHERE machine_id=? ORDER BY reading_date DESC LIMIT 1", (mid,))
        overdue = [s for s in ms.schedule(mid) if s["status"] == "Overdue"]
        inc12 = db.scalar("SELECT COUNT(*) FROM incidents WHERE machine_id=? AND reported_date>=?", (mid, y12))
        down12 = db.scalar("SELECT COALESCE(SUM(downtime_hours),0) FROM incidents WHERE machine_id=? AND reported_date>=?",
                           (mid, y12))
        open_inc = db.scalar("SELECT COUNT(*) FROM incidents WHERE machine_id=? AND status<>'Closed'", (mid,))
        rr = db.scalar("""SELECT ROUND(100.0*SUM(units_rejected)/SUM(units_produced),2) FROM production_runs
                          WHERE machine_id=? AND prod_date>=?""", (mid, w7))
        temp_rise = None
        if "Temperature" in tr and "(+" in tr["Temperature"].value:
            temp_rise = float(tr["Temperature"].value.split("(+")[1].split(" C")[0])
        flags = []
        if last and last["vibration_mm_s"] >= 4.5:
            flags.append(f"vibration {last['vibration_mm_s']} mm/s (zone {ms.vib_zone(last['vibration_mm_s']).split()[0]})")
        if temp_rise and temp_rise >= 8:
            flags.append(f"running {temp_rise:.0f} C hotter than usual")
        if rr and rr >= 2:
            flags.append(f"reject rate {rr}% this week")
        if overdue:
            flags.append(f"{len(overdue)} overdue PM task(s)")
        if open_inc:
            flags.append(f"{open_inc} open incident(s)")
        rows.append(dict(machine=f"{m['machine_name']} ({mid})", vib=last["vibration_mm_s"] if last else None,
                         zone=ms.vib_zone(last["vibration_mm_s"]).split()[0] if last else "no sensor",
                         temp_rise=temp_rise, overdue=len(overdue), open_inc=open_inc, inc12=inc12,
                         down12=round(down12, 1), rr=rr, flags=flags))
        if flags:
            attention.append((len(flags) + (3 if any("zone C" in f or "zone D" in f for f in flags) else 0),
                              m["machine_name"], mid, flags))
    attention.sort(reverse=True)
    t = question.lower()
    lines = []
    if re.search(r"breakdown|incident|failure|downtime|most problems", t):
        top = sorted(rows, key=lambda r: (r["inc12"], r["down12"]), reverse=True)
        lines.append(f"**{top[0]['machine']}** had the most breakdowns in the last 12 months: **{top[0]['inc12']} "
                     f"incidents**, {top[0]['down12']} h downtime. Ranking:")
        lines += [f"- {r['machine']}: {r['inc12']} incidents, {r['down12']} h" for r in top]
    elif re.search(r"vibration|temperature|sensor|condition", t):
        lines.append("Latest sensor readings for all machines:")
        lines += [f"- {r['machine']}: " + (f"vibration {r['vib']} mm/s (zone {r['zone']})" if r["vib"] is not None
                                           else "no sensors installed")
                  + (f", {r['temp_rise']:+.1f} C vs usual" if r["temp_rise"] is not None else "") for r in rows]
    if attention or not lines:
        lines.append("**Machines that need attention" + (" today" if "today" in t else "") + ":**" if attention
                     else "✅ No machine currently shows an alert, overdue task or open incident.")
        lines += [f"- {'🔴' if score >= 4 else '🟠'} **{name} ({mid})**: " + "; ".join(flags)
                  for score, name, mid, flags in attention]
    df = pd.DataFrame([{"Machine": r["machine"], "Vibration (mm/s)": r["vib"], "Zone": r["zone"],
                        "Temp vs usual (C)": r["temp_rise"], "Overdue PM": r["overdue"], "Open incidents": r["open_inc"],
                        "Incidents (12 mo)": r["inc12"], "Downtime (h, 12 mo)": r["down12"],
                        "Reject % (7 days)": r["rr"]} for r in rows])
    return ToolResult("\n".join(lines), [("All machines", df)], kind=Source.COMPUTED,
                      sources=["condition_readings", "maintenance_schedule", "incidents", "production_runs"],
                      note="Alert rules: vibration zones per SOP-MNT-005; temperature +8 C over the 30-day baseline; "
                           "reject rate above 2% (normal about 1%).")


# ----------------------------------------------------------------------------- incidents
def incident_list(state: ChatState, machine: str | None = None, status: str | None = None, limit: int = 20) -> ToolResult:
    sql = """SELECT i.*, m.machine_name FROM incidents i JOIN machines m USING(machine_id) WHERE 1=1"""
    params: list = []
    if machine:
        sql += " AND i.machine_id=?"
        params.append(machine)
    if status and status.lower().startswith("open"):
        sql += " AND i.status<>'Closed'"
    rows = db.rows(sql + f" ORDER BY reported_date DESC LIMIT {int(limit or 20)}", params)
    scope = f"**{_name(machine)}**" if machine else "the plant"
    if not rows:
        return ToolResult(f"No {'open ' if status else ''}incidents recorded for {scope}.", kind=Source.RECORD)
    facts = isvc.recurrence(machine) if machine else []
    text = f"Most recent {len(rows)} {'open ' if status else ''}incident(s) for {scope}."
    rec = [f for f in facts if f.label.startswith("Recurring")]
    if rec:
        text += "\n\n" + "\n".join(f"- 🔁 **{f.label.replace('Recurring: ', '')}:** {f.value}" for f in rec[:4])
    return ToolResult(text, [("Incidents", _df(rows, {"incident_id": "Incident", "reported_date": "Date",
                                                     "machine_id": "Machine", "title": "Title", "severity": "Severity",
                                                     "status": "Status", "root_cause": "Documented root cause",
                                                     "root_cause_status": "Root cause status",
                                                     "downtime_hours": "Downtime (h)"}))],
                      facts=facts, sources=[r["incident_id"] for r in rows])


ROOT_CAUSE_Q = re.compile(r"\b(root cause|what caused|why (is|did|does)|cause of|reason for)\b", re.I)


def similar_incidents(state: ChatState, problem: str, machine: str | None = None) -> ToolResult:
    sister = bool(re.search(r"\b(similar|other|sister|same type of) machines?\b", problem, re.I))
    res, q = isvc.find_similar(problem, machine, k=8, scope="type" if sister and machine else "all")
    if sister and machine:
        res = [r for r in res if r.scope == "sister machine"] or res
    if not res:
        return ToolResult(isvc.no_match_message("all equipment"), kind=Source.MISSING)
    rows = [{"incident_id": r.incident["incident_id"], "date": r.incident["reported_date"], "machine": r.incident["machine_id"],
             "title": r.incident["title"], "root_cause": r.incident["root_cause"] or "Not determined",
             "rc_status": r.incident["root_cause_status"], "relevance": round(r.relevance, 2), "why": "; ".join(r.reasons),
             "actions": isvc.action_outcomes(r.actions)} for r in res]
    from collections import Counter
    causes = Counter(r["root_cause"] for r in rows if r["root_cause"] != "Not determined")
    lines = []
    if ROOT_CAUSE_Q.search(problem):
        lines.append("⚠️ **The root cause of the current problem is not established in the records** - it must be "
                     "confirmed by inspection and measurement. What the records do show is what was found in "
                     "similar past incidents:")
    where = "on sister machines of the same type" if sister and machine else "in the history"
    lines.append(f"I found **{len(res)} similar incidents** {where} (symptoms recognised: {', '.join(q) or 'none'}).")
    lines += [f"- **{r['incident_id']}** ({r['date']}, {r['machine']}): {r['title']} - documented cause: "
              f"*{r['root_cause']}* ({r['rc_status']})" for r in rows[:6]]
    if causes:
        lines.append("Most often documented causes: " + "; ".join(f"{c} ({n}x)" for c, n in causes.most_common(3)) + ".")
    return ToolResult("\n".join(lines),
                      [("Similar incidents", _df(rows, {"incident_id": "Incident", "date": "Date", "machine": "Machine",
                                                         "title": "Title", "root_cause": "Documented root cause",
                                                         "rc_status": "Status", "relevance": "Relevance", "why": "Why it matched",
                                                         "actions": "Corrective actions"}))],
                      kind=Source.HISTORICAL, sources=[r["incident_id"] for r in rows],
                      note="A previous incident's root cause is history - it is not the cause of the current problem.")


def record_details(state: ChatState, record_id: str) -> ToolResult:
    rid = record_id.strip().upper()
    if rid.startswith("INC-"):
        i = isvc.get_incident(rid)
        if not i:
            return ToolResult(f"No incident {rid} exists in the records.", kind=Source.MISSING)
        acts = isvc.corrective_actions([rid]).get(rid, [])
        text = (f"**{rid}** · {i['machine_name']} ({i['machine_id']}) · {i['reported_date']} · {i['severity']} · {i['status']}\n\n"
                f"**{i['title']}** - {i['description']}\n\n**Technician observations:** {i['technician_observations']}\n\n"
                f"**Documented root cause ({i['root_cause_status']}):** {i['root_cause'] or 'not determined'}")
        return ToolResult(text, [("Corrective & preventive actions", _df(acts, {
            "ca_id": "Action", "action_type": "Type", "description": "Description", "status": "Status",
            "completion_date": "Completed", "effectiveness": "Effectiveness", "verification_notes": "Verification"}))],
            sources=[rid] + [a["ca_id"] for a in acts])
    if rid.startswith("QC-"):
        c = csvc.get_complaint(rid)
        if not c:
            return ToolResult(f"No complaint {rid} exists in the records.", kind=Source.MISSING)
        text = (f"**{rid}** · received {c['received_date']} from {c['source']} · {c['severity']} · {c['investigation_status']}\n\n"
                f"**{c['defect_category']}** - {c['description']}\n\nProduct: {c['product_name']}, batch {c['batch_no']} "
                f"(packed on {c['associated_machine_id'] or 'unknown'})\n\n**Investigation finding:** {c['investigation_finding']}"
                + (f"\n\nLinked incident: **{c['linked_incident_id']}**" if c["linked_incident_id"] else ""))
        return ToolResult(text, sources=[rid, c["batch_no"]] + ([c["linked_incident_id"]] if c["linked_incident_id"] else []))
    if rid.startswith("MR-"):
        r = db.one("SELECT * FROM maintenance_records WHERE mr_id=?", (rid,))
        if not r:
            return ToolResult(f"No maintenance record {rid} exists.", kind=Source.MISSING)
        rec = next(x for x in ms.maintenance_records(r["machine_id"]) if x["mr_id"] == rid)
        return ToolResult(f"**{rid}** · {_name(r['machine_id'])} · {r['date']} · {r['maintenance_type']} · {r['status']}\n\n"
                          f"{r['summary']}. Observations: {r['observations']}",
                          [("Activities", _df(rec["activities"], {"activity": "Activity", "result": "Result"}))], sources=[rid])
    return ToolResult(f"I could not find a record called {record_id}. Use ids like INC-062, QC-021 or MR-00123.",
                      kind=Source.MISSING)


# ----------------------------------------------------------------------------- quality & actions
def quality_complaints(state: ChatState, machine: str | None = None, defect: str | None = None) -> ToolResult:
    if machine:
        pat = csvc.patterns(machine)
        rows = [r for r in pat["rows"] if not defect or defect.lower() in r["defect_category"].lower()]
        text = f"Quality complaints associated with **{_name(machine)}** (last 24 months, via batch genealogy):\n\n" + \
               "\n".join(f"- **{f.label}:** {f.value}" for f in pat["facts"])
        facts = pat["facts"]
    else:
        rows = db.rows("""SELECT c.*, p.product_name FROM quality_complaints c JOIN products p USING(product_code)
                          ORDER BY received_date DESC LIMIT 25""")
        rows = [r for r in rows if not defect or defect.lower() in r["defect_category"].lower()]
        text, facts = f"Most recent {len(rows)} quality complaints across the plant:", []
    return ToolResult(text, [("Complaints", _df(rows, {"complaint_id": "Complaint", "received_date": "Received",
                                                      "associated_machine_id": "Machine", "product_name": "Product",
                                                      "batch_no": "Batch", "defect_category": "Defect", "severity": "Severity",
                                                      "investigation_status": "Status",
                                                      "root_cause_category": "Root cause category",
                                                      "linked_incident_id": "Linked incident"}))],
                      facts=facts, sources=[r["complaint_id"] for r in rows[:20]],
                      note="Machine association comes from batch genealogy - a lead for investigation, not proof of cause.")


def corrective_actions(state: ChatState, machine: str | None = None, problem: str | None = None) -> ToolResult:
    if problem:
        from ..retrieval.hybrid import get_index
        res, _ = isvc.find_similar(problem, machine, k=10)
        ids = [r.incident["incident_id"] for r in res]
        if not ids:  # topic questions ("how did we fix bearing problems?") have no symptoms -> search by topic
            hits = get_index("incidents").search(problem, k=8, where=lambda m: not machine or m["machine_id"] == machine)
            ids = [h.id for h in hits if h.bm25 > 0 or h.similarity >= 0.62]
        res = ids
        hist = cd.action_history(ids)
        for h in hist:
            v = h["effective"] + h["partially"] + h["not_effective"]
            h["verified"] = f"{h['effective']}/{v}" if v else "not verified"
            h["incidents"] = ", ".join(h["incidents"])
        if not hist:
            return ToolResult("No corrective actions were found for comparable incidents in the records.", kind=Source.MISSING)
        return ToolResult(f"Corrective/preventive actions used in **{len(res)} related historical incidents** "
                          f"({', '.join(res)}):",
                          [("Historical actions", _df(hist, {"action_type": "Type", "action": "Action", "times_used": "Used",
                                                             "verified": "Verified effective", "recurrence": "Recurred ≤90 d",
                                                             "incidents": "Incidents"}))],
                          kind=Source.HISTORICAL, sources=res,
                          note="Historical references only - validate against current evidence and approved procedures before use.")
    if not machine:
        return ToolResult("Which machine (or which problem) should I look up corrective actions for?", kind=Source.MISSING)
    rows = cd.open_actions(machine)
    return ToolResult(f"Open actions and actions awaiting an effectiveness check on **{_name(machine)}**:",
                      [("Actions", _df(rows, {"ca_id": "Action", "incident_id": "Incident", "action_type": "Type",
                                              "description": "Description", "status": "Status", "target_date": "Target",
                                              "effectiveness": "Effectiveness", "owner": "Owner"}))],
                      sources=[r["ca_id"] for r in rows])


def cross_domain_patterns(state: ChatState, machine: str, problem: str | None = None) -> ToolResult:
    from ..services import symptoms as sym
    ins = cd.machine_insights(machine, sym.extract(problem or ""))
    facts = [f for fs in ins["sections"].values() for f in fs if f.source != Source.MISSING]
    if not facts:
        return ToolResult(f"No cross-domain patterns found in the records for **{_name(machine)}**.", kind=Source.MISSING)
    text = f"Patterns connecting maintenance, sensors, incidents and quality for **{_name(machine)}**:\n\n" + \
           "\n".join(f"- **{f.label}:** {f.value}" for f in facts)
    return ToolResult(text, [("Evidence", _facts_df(facts))], facts=facts, kind=Source.COMPUTED,
                      sources=sorted({r for f in facts for r in f.refs}), note=cd.PATTERN_NOTE)


# ----------------------------------------------------------------------------- documents, investigation, report
def ask_documents(state: ChatState, question: str, machine: str | None = None) -> ToolResult:
    r = doc_qa.ask(question, machine)
    tables = []
    if r.record_facts:
        tables.append(("From maintenance records", _facts_df(r.record_facts)))
    if not r.found:
        return ToolResult(doc_qa.NOT_FOUND, tables, facts=r.record_facts, kind=Source.MISSING,
                          sources=[s.hit.meta["doc_id"] for s in r.reviewed], note=r.note)
    # plain-language citations: [S3] -> [1], with a readable "Sources" list underneath
    order: list[str] = []
    for sid in re.findall(r"\[(S\d+)\]", r.answer):
        if sid not in order:
            order.append(sid)
    num = {sid: i for i, sid in enumerate(order, 1)}
    by_sid = {s.sid: s for s in r.reviewed}
    answer = re.sub(r"\s*\[(S\d+)\]", lambda m: f" [{num[m.group(1)]}]" if m.group(1) in num else "", r.answer)
    answer = re.sub(r"(\[\d+\])(\s*\1)+", r"\1", answer)                  # "[1] [1]" -> "[1]"
    answer = "\n".join(re.sub(r"^\s*\d+\s+(?=[A-Z])", "- ", ln) for ln in answer.splitlines())  # "1 Isolate" -> "- Isolate"
    def _pages(meta):   # Word / text uploads have no page numbers
        p = meta["pages"].replace("pp.", "pages ").replace("p.", "page ")
        return f" ({p})" if p and not meta["section"].startswith("Page ") else ""
    src_lines = [f"[{num[sid]}] {doc_display_name(by_sid[sid].hit.meta)} - {section_display(by_sid[sid].hit.meta)}"
                 f"{_pages(by_sid[sid].hit.meta)}" for sid in order]
    answer += "\n\n**Sources**  \n" + "  \n".join(src_lines)
    cited = pd.DataFrame([{"Ref": f"[{num.get(s.sid, '-')}]", "Document": doc_display_name(s.hit.meta),
                           "Section": section_display(s.hit.meta), "Doc ID": s.hit.meta["doc_id"],
                           "Version": s.hit.meta["version"], "Exact text": s.hit.text} for s in r.sources])
    return ToolResult(answer + f"\n\n🦺 _{doc_qa.safety_note(question)}_", tables + [("Exact text of the sources", cited)],
                      facts=r.record_facts, kind=Source.DOCUMENT, sources=[s.hit.meta["doc_id"] for s in r.sources],
                      removed=r.removed, note="Answer written by the local LLM only from the cited sections; "
                                              "uncited statements and unsupported numbers are removed automatically.")


def investigate_problem(state: ChatState, problem: str, machine: str | None = None) -> ToolResult:
    inv = inv_svc.run(problem, machine)
    if inv.error:
        return ToolResult(inv.error + "\n\nMachines: " + ", ".join(f"{m['machine_name']} ({m['machine_id']})"
                                                                     for m in ms.all_machines()), kind=Source.MISSING)
    state.investigation = inv
    areas = [{"#": n, "Area": a.title, "Evidence items": len(a.evidence),
              "Key evidence": " | ".join(f"{f.label}: {f.value[:90]}" for f in a.evidence[:2]),
              "Procedures": ", ".join(dict.fromkeys(d["doc_id"] for d in a.documents))} for n, a in enumerate(inv.areas, 1)]
    sim = [{"Incident": r.incident["incident_id"], "Date": r.incident["reported_date"], "Machine": r.incident["machine_id"],
            "Title": r.incident["title"], "Documented root cause": r.incident["root_cause"] or "Not determined",
            "Relevance": round(r.relevance, 2)} for r in inv.similar]
    key = [f for f in inv.machine_facts if f.label in ("Last maintenance", "Tasks NOT performed (last maintenance)",
                                                         "Overdue maintenance", "Vibration", "Temperature",
                                                         "Sealing temperature stability", "Parts replaced (last 90 days)")]
    text = inv_svc.explain(inv) + "\n\n_Say **\"generate the report\"** to download the full investigation as Word or PDF._"
    tables = [("Short summary (written by the local AI, checked against the records)",
               pd.DataFrame([{"Summary": inv.summary}])),
              ("Key facts", _facts_df(key)), ("Potential investigation areas (ranked by evidence)", pd.DataFrame(areas)),
              ("Similar historical incidents", pd.DataFrame(sim))]
    if inv.complaints:
        tables.append(("Related quality complaints", pd.DataFrame([{
            "Complaint": r.complaint["complaint_id"], "Received": r.complaint["received_date"],
            "Defect": r.complaint["defect_category"], "Status": r.complaint["investigation_status"],
            "Root cause category": r.complaint["root_cause_category"],
            "Linked incident": r.complaint["linked_incident_id"]} for r in inv.complaints])))
    if inv.action_history:
        tables.append(("Historical corrective actions", pd.DataFrame([{
            "Type": a["action_type"], "Action": a["action"], "Used": a["times_used"],
            "Effective": a["effective"], "Not effective": a["not_effective"], "Recurred ≤90 d": a["recurrence"]}
            for a in inv.action_history])))
    srcs = sorted({r for f in inv.machine_facts for r in f.refs} | {r["Incident"] for r in sim})
    return ToolResult(text, tables, kind=inv.summary_source, sources=srcs, removed=inv.summary_removed,
                      note="Investigation areas are suggestions backed by the listed evidence - not a diagnosis. "
                           "The root cause must be confirmed by qualified engineers.")


def generate_report(state: ChatState) -> ToolResult:
    if not state.investigation:
        return ToolResult("There is no investigation to report on yet. Describe the problem first, e.g. "
                          "*\"Investigate: Sachet Packing Machine 4 is overheating and sealing is incorrect\"*.",
                          kind=Source.MISSING)
    rep = rpt.build(state.investigation)
    path = rpt.save(rep)
    return ToolResult(f"Report **{rep.report_id}** is ready (14 sections, every line tagged with its source). "
                      f"Status: *{rep.status}* - it must be reviewed and signed off by maintenance and QA.\n\n"
                      f"Draft saved to `{path}`.",
                      downloads=[("Word (.docx)", rpt.to_docx(rep), f"{rep.report_id}.docx",
                                  "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                                 ("PDF", rpt.to_pdf(rep), f"{rep.report_id}.pdf", "application/pdf"),
                                 ("Markdown", rpt.to_markdown(rep).encode("utf-8"), f"{rep.report_id}.md", "text/markdown")],
                      kind=Source.RECORD, sources=[rep.report_id])


# ----------------------------------------------------------------------------- production analytics
def _n(x) -> str:
    return f"{int(round(x)):,}"


def _ratio_summary(df: pd.DataFrame) -> dict:
    """Plant-level ratios from totals (never by adding different units)."""
    planned, run = df["planned"].sum(), df["run"].sum()
    perf = (df["produced"] / df["ideal"] * df["planned"]).sum() / planned      # per-machine performance, time-weighted
    qual = df["good"].sum() / df["produced"].sum() if df["unit"].nunique() == 1 else \
        (df["quality"] * df["planned"]).sum() / planned / 100
    avail = run / planned
    return dict(availability=100 * avail, performance=100 * perf, quality=100 * qual, oee=100 * avail * perf * qual,
                reject_rate=100 - 100 * qual, downtime=df["downtime_min"].sum() / 60, batches=df["batches"].sum())


def production_report(state: ChatState, question: str) -> ToolResult:
    from ..services import production as P
    spec = P.parse(question)
    if not spec.machines and state.machine_id and re.search(r"\b(it|its|this machine|that machine)\b", question, re.I):
        spec.machines = [state.machine_id]
    if spec.machines and len(spec.machines) == 1:
        state.machine_id = spec.machines[0]
    yest = db.today() - timedelta(days=1)
    if spec.start > yest:
        return ToolResult(f"Production records are entered at the end of each day, so there is no complete data for "
                          f"{spec.label} yet. The latest complete day is yesterday ({yest:%a %d %b %Y}) - ask about "
                          f"*yesterday* instead.", kind=Source.MISSING)
    df = P.query(spec)
    who = (" for " + " and ".join(_name(m) for m in spec.machines)) if spec.machines else f" at {cfg.COMPANY_NAME}"
    if spec.products:
        who += " (" + ", ".join(db.scalar("SELECT product_name FROM products WHERE product_code=?", (p,))
                                for p in spec.products) + ")"
    if df.empty:
        sunday = spec.start == spec.end and spec.start.weekday() == 6
        return ToolResult(f"No production was recorded{who} for {spec.label}." +
                          (" The plant does not run on Sundays." if sunday else ""), kind=Source.RECORD)

    lines = []
    by_unit = df.groupby("unit")[["good", "rejected", "produced"]].sum()
    metric = spec.metric
    if metric in ("good", "rejected"):
        col = metric
        parts = [f"**{_n(r[col])} {u}**" for u, r in by_unit.iterrows()]
        verb = "produced (good units)" if col == "good" else "rejected"
        lines.append(f"For {spec.label}{who}, we {verb}: " + " · ".join(parts) + ".")
        if col == "good" and {"sachets", "blister strips"} <= set(by_unit.index) and not spec.machines:
            packs = by_unit.loc["sachets", "good"] + by_unit.loc["blister strips", "good"]
            lines.append(f"That is **{_n(packs)} medicine packs** (sachets + blister strips) ready for cartoning.")
        if col == "rejected":
            lines.append("Reject rate: " + " · ".join(f"{u} {100 * r['rejected'] / r['produced']:.2f}%"
                                                      for u, r in by_unit.iterrows()) + ".")
    else:
        mdf = P.query(P.Spec(**{**spec.__dict__, "group_by": "machine"}))
        summ = _ratio_summary(mdf)
        unit = {"downtime": " hours", "batches": " batches"}.get(metric, "%")
        val = summ[metric]
        name = P.METRIC_NAME[metric]
        lines.append(f"For {spec.label}{who}, {name} was **{val:,.1f}{unit}**" +
                     (" (time-weighted across machines)." if len(mdf) > 1 and unit == "%" else "."))
        if metric == "oee":
            lines.append(f"OEE = availability {summ['availability']:.1f}% × performance {summ['performance']:.1f}% × "
                         f"quality {summ['quality']:.1f}%.")

    if spec.target:
        unit_word = next((u for u in by_unit.index if u.split()[0].rstrip("s") in question.lower()), None)
        if unit_word is None and len(by_unit) == 1:
            unit_word = by_unit.index[0]
        if unit_word:
            got = by_unit.loc[unit_word, "good"]
            diff = got - spec.target
            lines.append(("✅ **Yes** - " if diff >= 0 else "❌ **No** - ") +
                         f"{_n(got)} {unit_word} against {_n(spec.target)}: "
                         f"{'above' if diff >= 0 else 'below'} by {_n(abs(diff))}.")
        else:
            lines.append(f"Target {_n(spec.target)}: please say which unit (sachets, blister strips, cartons, tablets "
                         f"or capsules) - different products are not added together.")

    # one line per machine / product / shift, and an explicit answer to "which ... most / least"
    if spec.group_by in ("machine", "product", "shift", "plant", "line") and len(df) <= 12:
        names = {m["machine_id"]: m["machine_name"] for m in ms.all_machines()}
        label = (lambda g: f"{names.get(g, g)} ({g})") if spec.group_by == "machine" else (lambda g: str(g))
        rank_col = metric if metric not in ("good", "rejected") or df["unit"].nunique() == 1 else \
            ("reject_rate" if metric == "rejected" else "oee")
        low = bool(re.search(r"\b(lowest|least|fewest|worst|minimum|min)\b", question, re.I))
        ordered = df.sort_values(rank_col, ascending=low)
        for _, r in ordered.iterrows():
            if metric in ("good", "rejected"):
                lines.append(f"- {label(r['grp'])}: {_n(r[metric])} {r['unit']} (reject rate {r['reject_rate']:.2f}%, "
                             f"OEE {r['oee']:.1f}%)")
            else:
                lines.append(f"- {label(r['grp'])}: {r[metric]:,.1f}" + {"downtime": " h", "batches": " batches"}.get(metric, "%"))
        if re.search(r"\b(which|most|highest|lowest|least|best|worst|top|fewest|more|less)\b", question, re.I):
            top = ordered.iloc[0]
            why = "" if rank_col == metric else (
                f" (ranked by {P.METRIC_NAME[rank_col]}, because the {spec.group_by}s count different units)")
            lines.append(f"➡️ **{label(top['grp'])}** has the {'lowest' if low else 'highest'} "
                         f"{P.METRIC_NAME[rank_col]}{why}.")

    if spec.compare:
        ps, pe, what = P.previous_period(spec, question)
        prev = P.query(spec, ps, pe)
        if not prev.empty:
            if metric in ("good", "rejected"):
                pu = prev.groupby("unit")[[metric]].sum()
                deltas = [f"{u}: {_n(pu.loc[u, metric])} → {_n(by_unit.loc[u, metric])} "
                          f"({100 * (by_unit.loc[u, metric] - pu.loc[u, metric]) / pu.loc[u, metric]:+.1f}%)"
                          for u in by_unit.index if u in pu.index and pu.loc[u, metric]]
                lines.append(f"Compared with {what} ({ps:%d %b} to {pe:%d %b}): " + "; ".join(deltas) + ".")
            else:
                pm = _ratio_summary(P.query(P.Spec(**{**spec.__dict__, "group_by": "machine"}), ps, pe))
                lines.append(f"Compared with {what} ({ps:%d %b} to {pe:%d %b}): {pm[metric]:,.1f} → now {summ[metric]:,.1f} "
                             f"({summ[metric] - pm[metric]:+.1f}).")

    gcol = {"none": "Scope", "machine": "Machine", "product": "Product", "day": "Date", "week": "Week",
            "month": "Month", "shift": "Shift", "plant": "Plant", "line": "Line"}[spec.group_by]
    table = df.rename(columns={"grp": gcol, "unit": "Unit", "good": "Good units", "rejected": "Rejected",
                               "reject_rate": "Reject rate %", "downtime": "Downtime (h)", "oee": "OEE %",
                               "availability": "Availability %", "performance": "Performance %", "quality": "Quality %",
                               "batches": "Batches", "days": "Days"})
    if spec.group_by == "machine":
        names = {m["machine_id"]: m["machine_name"] for m in ms.all_machines()}
        table.insert(1, "Name", table["Machine"].map(names))
    keep = [c for c in [gcol, "Name", "Unit", "Good units", "Rejected", "Reject rate %", "Downtime (h)", "OEE %",
                        "Availability %", "Performance %", "Quality %", "Batches", "Days"] if c in table.columns]
    if spec.group_by == "none":
        keep.remove(gcol)
    table = table[keep]
    if metric in ("good", "rejected") and spec.group_by in ("machine", "product", "shift"):
        table = table.sort_values("Good units" if metric == "good" else "Rejected", ascending=False)
    tables = [(f"Production - {spec.label}", table)]

    plot = None
    ycol = {"good": "Good units", "rejected": "Rejected"}.get(metric, P.METRIC_LABEL[metric])
    if spec.group_by in ("day", "week", "month") and (table["Unit"].nunique() == 1 or metric not in ("good", "rejected")):
        plot = dict(df=table, x=gcol, y=ycol, kind="line", title=f"{ycol} by {gcol.lower()}",
                    x_type="T" if spec.group_by == "day" else "O")
    elif spec.group_by in ("machine", "product", "shift") and (table["Unit"].nunique() == 1 or metric not in ("good", "rejected")):
        plot = dict(df=table, x=gcol, y=ycol, kind="bar", title=f"{ycol} by {gcol.lower()}", x_type="N")

    events = P.context_events(spec)
    if not events.empty:
        tables.append(("What happened in this period (incidents and planned maintenance)", events.rename(columns={
            "date": "Date", "machine_id": "Machine", "event": "Event", "detail": "Detail", "downtime_hours": "Hours"})))
        if len(events[events["event"].str.startswith("Incident")]):
            lines.append(f"ℹ️ {len(events[events['event'].str.startswith('Incident')])} incident(s) happened in this "
                         f"period - see the table below; they explain lost production time.")
    return ToolResult("\n\n".join(lines), tables, kind=Source.COMPUTED, plot=plot,
                      sources=["production_runs"] + sorted(set(spec.machines)),
                      note="Calculated with SQL from shift-level production records. Different units (sachets, "
                           "blister strips, cartons, tablets, capsules) are never added together.")


# ----------------------------------------------------------------------------- conversation (greetings, help, off-topic)
CONVERSE_SYSTEM = """You are the friendly maintenance, quality and production assistant of {company}.
Reply in 1 to 3 short, warm sentences in plain English.
You can help with: when a machine was last maintained, overdue maintenance, sensor readings, breakdowns and
similar past problems, quality complaints, corrective actions, production output, manuals and SOPs, investigating
a machine problem, and creating an investigation report.
- If the user greets you, thanks you or asks what you can do: answer naturally and suggest one or two things to ask.
- If the message is unrelated to the plant (general knowledge, weather, jokes, coding...): politely say you can only
  help with {company}'s plant topics, and suggest something you can do.
- NEVER state facts, numbers, dates, names of records or machine details yourself - those only come from the database."""
_SMALL_TALK_FALLBACK = (f"Hello! I'm the plant assistant for {cfg.COMPANY_NAME}. Ask me about a machine's maintenance, "
                        "sensor readings, breakdowns, quality complaints, production, or what a manual or SOP says - or "
                        "describe a machine problem and I'll investigate it.")


def converse(state: ChatState, question: str) -> ToolResult:
    """Natural reply for greetings, thanks, 'what can you do' and off-topic messages. The model may not state any
    facts: a reply containing digits or record ids is replaced by a safe standard reply."""
    from .. import llm
    try:   # JSON mode: this model does not "think out loud" in JSON mode, so the reply is clean
        reply = llm.chat_json([{"role": "system", "content": CONVERSE_SYSTEM.format(company=cfg.COMPANY_NAME)},
                               {"role": "user", "content": question}],
                              schema={"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"]},
                              temperature=0.4, max_tokens=150).get("reply", "").strip()
    except (llm.OllamaError, ValueError):
        reply = ""
    echo = reply.lower().strip(" .!?") == question.lower().strip(" .!?")
    meta = re.search(r"\b(the user|the instructions|guidelines|I need to|I should)\b", reply, re.I)
    if not reply or echo or meta or len(reply) < 25 or re.search(r"\d", reply) or \
            re.search(r"\b(INC|QC|MR|CA|SOP|WI|MAN)-", reply) or len(reply) > 600:
        greeting = re.search(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|namaste|thanks?|thank you|who are you|"
                             r"what can you do|help)\b", question, re.I)
        reply = _SMALL_TALK_FALLBACK if greeting else (
            f"Sorry, I can only help with {cfg.COMPANY_NAME}'s plant: machine maintenance, sensor readings, breakdowns, "
            "quality complaints, production and our manuals and SOPs. Try asking: \"Which machine needs attention today?\"")
    return ToolResult(reply, kind=Source.AI,
                      note=None if reply == _SMALL_TALK_FALLBACK else "Conversational reply - contains no plant data.")


# ----------------------------------------------------------------------------- registry
TOOLS = {
    "conversation": (converse, "Greetings, thanks, 'who are you / what can you do', small talk, or anything unrelated "
                     "to the plant (it will politely decline).", {"question": "the user's message"}),
    "list_machines": (list_machines, "List all machines in the plant (ids, names, types, lines, status).", {}),
    "plant_overview": (plant_overview, "Compare ALL machines: which machine needs attention, has the most breakdowns "
                       "or downtime, current vibration/temperature of all machines, plant status.",
                       {"question": "the user's question"}),
    "machine_overview": (machine_overview, "Overview of one machine: details, last maintenance, overdue tasks, previous issues, current sensor trend.",
                         {"machine": "machine id"}),
    "last_maintenance": (last_maintenance, "When a machine was last maintained, what was done, what was NOT done, parts replaced.",
                         {"machine": "machine id"}),
    "maintenance_history": (maintenance_history, "List of past maintenance work orders for a machine.",
                            {"machine": "machine id", "limit": "number of records (default 15)",
                             "maintenance_type": "optional: Preventive, Corrective, Breakdown or Calibration"}),
    "maintenance_schedule": (maintenance_schedule, "Planned / overdue / upcoming preventive maintenance tasks. Omit machine for the whole plant.",
                             {"machine": "optional machine id", "only_overdue": "true to show only overdue tasks"}),
    "parts_replaced": (parts_replaced, "Spare parts replaced on a machine and repeat replacements.",
                       {"machine": "machine id", "months": "look-back in months (default 24)"}),
    "sensor_readings": (sensor_readings, "Condition monitoring: vibration, temperature, sealing temperature - current "
                        "trend vs limits, or the stored readings for a specific day or period (e.g. 'on 20 November').",
                        {"machine": "machine id", "days": "days to show (default 30)", "question": "the user's question"}),
    "incident_list": (incident_list, "List incidents/breakdowns (and recurring failures) for a machine or the whole plant.",
                      {"machine": "optional machine id", "status": "optional: 'open'"}),
    "similar_incidents": (similar_incidents, "Find historical incidents similar to a described problem, with their root causes.",
                          {"problem": "problem description", "machine": "optional machine id"}),
    "record_details": (record_details, "Show one record by id, e.g. INC-062, QC-021, MR-00123.", {"record_id": "record id"}),
    "quality_complaints": (quality_complaints, "Quality complaints and defect patterns for a machine (or the plant).",
                           {"machine": "optional machine id", "defect": "optional defect keyword, e.g. sealing"}),
    "corrective_actions": (corrective_actions, "Corrective/preventive actions: open ones for a machine, or historical ones for a problem.",
                           {"machine": "optional machine id", "problem": "optional problem description"}),
    "cross_domain_patterns": (cross_domain_patterns, "Patterns linking maintenance gaps, sensor trends, incidents and complaints for a machine.",
                              {"machine": "machine id", "problem": "optional problem description"}),
    "ask_documents": (ask_documents, "Answer questions from manuals, SOPs and work instructions: procedures, inspections, limits, safety, tolerances, frequencies.",
                      {"question": "the user's question", "machine": "optional machine id"}),
    "investigate_problem": (investigate_problem, "Full investigation of a reported machine problem (history, similar incidents, complaints, procedures, investigation areas).",
                            {"problem": "the reported problem", "machine": "optional machine id"}),
    "generate_report": (generate_report, "Create the investigation report (Word/PDF) from the last investigation.", {}),
    "production_report": (production_report, "Production numbers: how much was produced/packed, output, rejects, reject "
                          "rate, downtime hours, OEE, batches - for any period (yesterday, last week, a month, dates), by "
                          "machine/product/day/shift, comparisons and targets.", {"question": "the user's question"}),
}
REQUIRES_MACHINE = {"machine_overview", "last_maintenance", "maintenance_history", "parts_replaced", "sensor_readings",
                    "cross_domain_patterns"}

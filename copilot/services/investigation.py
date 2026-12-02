"""Investigation Copilot (module G): one call turns a reported problem into an
evidence-backed investigation overview.

Deterministic evidence gathering + rule-based investigation areas; the LLM only
writes the narrative summary, which is then verified (ids, numbers, causal claims).
"""
from __future__ import annotations

import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from .. import db, llm
from ..evidence import Fact, Source
from ..retrieval.hybrid import get_index
from . import complaint_service as csvc
from . import cross_domain as cd
from . import incident_service as isvc
from . import machine_service as ms
from . import symptoms as sym

# symptom -> failure components worth examining (generic engineering mapping, used only to *suggest* areas)
SYMPTOM_COMPONENTS = {
    "vibration": ["Main drive bearing", "Shaft coupling", "Drive belt"],
    "noise": ["Main drive bearing", "Gearbox", "Drive belt"],
    "overheating": ["Lubrication system", "Main motor", "Cooling system", "Main drive bearing"],
    "incorrect sealing": ["Sealing jaws", "Temperature sensor", "Sealing heater", "Pneumatic system"],
    "temperature fluctuation": ["Temperature sensor", "Sealing heater"],
    "leakage": ["Sealing jaws", "Seals and gaskets"],
    "inconsistent performance": ["Pneumatic system", "Drive belt", "Sensors"],
    "speed fluctuation": ["Drive belt", "Drive (VFD)"],
    "registration error": ["Film / foil feed"],
    "jam": ["Feeder"],
}
AREA_TITLES = {
    "Main drive bearing": "Bearing condition and vibration measurements",
    "Lubrication system": "Lubrication condition and lubrication records",
    "Temperature sensor": "Temperature readings and thermocouple calibration",
    "Sealing heater": "Sealing heater performance",
    "Sealing jaws": "Sealing jaw condition and sealing-system performance",
    "Pneumatic system": "Pneumatic pressure and jaw closing force",
    "Main motor": "Main motor load and temperature",
    "Shaft coupling": "Shaft alignment and coupling condition",
    "Drive belt": "Drive belt condition and tension",
    "Cooling system": "Cooling system / panel temperature",
}
CAUSAL = re.compile(r"\b(the (root )?cause (is|was)|is caused by|was caused by|caused the|is due to|resulted from|"
                    r"definitely|confirmed that|proves?)\b", re.I)
_IDS = re.compile(r"\b(?:INC|QC|MR|CA|PMS|SOP|WI|MAN)-[A-Z0-9-]+\b")
_NUM = re.compile(r"(?<![A-Za-z\-\d.])\d+(?:\.\d+)?")


@dataclass
class Area:
    component: str
    title: str
    score: float
    evidence: list[Fact] = field(default_factory=list)
    documents: list[dict] = field(default_factory=list)


@dataclass
class Investigation:
    problem: str
    machine_id: str | None
    machine: dict | None
    symptoms: list[str]
    machine_facts: list[Fact] = field(default_factory=list)
    similar: list = field(default_factory=list)
    recurrence: list[Fact] = field(default_factory=list)
    complaints: list = field(default_factory=list)
    complaint_patterns: dict = field(default_factory=dict)
    insights: dict = field(default_factory=dict)
    action_history: list[dict] = field(default_factory=list)
    areas: list[Area] = field(default_factory=list)
    documents: list[dict] = field(default_factory=list)
    batches_at_risk: list[dict] = field(default_factory=list)
    limitations: list[Fact] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    summary: str | None = None
    summary_source: Source = Source.AI
    summary_removed: list[str] = field(default_factory=list)
    timings: dict = field(default_factory=dict)
    error: str | None = None


# ----------------------------------------------------------------------------- helpers
def _docs_for(query: str, type_code: str, k: int = 2) -> list[dict]:
    def where(m):
        return not m["boilerplate"] and (m["doc_type"] == "Standard Operating Procedure" or type_code in m["machine_types"]
                                         or "ALL" in m["machine_types"])
    return [dict(doc_id=h.meta["doc_id"], title=h.meta["title"], section=h.meta["section"], pages=h.meta["pages"],
                 file_path=h.meta["file_path"], similarity=round(h.similarity, 3))
            for h in get_index("docs").search(query, k=k, where=where)]


def _area_docs(component: str, symptoms: list[str], machine: dict, schedule: list[dict]) -> list[dict]:
    """Specific procedures for an area: the manual's component inspection section + the procedures that the
    PM schedule uses to maintain this component; generic search only as a fallback."""
    idx = get_index("docs")
    out: list[dict] = []

    def add(meta, sim=None):
        if all(not (d["doc_id"] == meta["doc_id"] and d["section"] == meta["section"]) for d in out):
            out.append(dict(doc_id=meta["doc_id"], title=meta["title"], section=meta["section"], pages=meta["pages"],
                            file_path=meta["file_path"], similarity=sim))

    for r in idx.records:  # manual: "10.x <Component>" inspection procedure
        mt = r["meta"]
        if mt["doc_id"] == machine["manual_doc_id"] and mt["section"].startswith("10.") and component in mt["section"]:
            add(mt)
            break
    keys = cd.COMPONENT_TASKS.get(component, ())
    proc_docs = list(dict.fromkeys(s["procedure_doc_id"] for s in schedule
                                   if any(k in s["task"].lower() for k in keys) and s["procedure_doc_id"]
                                   and s["procedure_doc_id"] != machine["manual_doc_id"]))
    for doc_id in proc_docs[:2]:
        hits = idx.search(f"{component} {' '.join(symptoms)} procedure", k=1,
                          where=lambda m, d=doc_id: m["doc_id"] == d and not m["boilerplate"])
        for h in hits:
            add(h.meta, round(h.similarity, 3))
    if len(out) < 2:
        for d in _docs_for(f"{component} inspection check {' '.join(symptoms)}", machine["type_code"], k=2):
            if len(out) < 3:
                add(d, d["similarity"])
    return out[:3]


def _recent_batches(mid: str, days: int = 7) -> list[dict]:
    rows = db.rows("""SELECT b.batch_no, b.product_code, p.product_name, b.packing_date, b.quantity_packed,
                             b.quantity_rejected, b.status FROM batches b JOIN products p USING(product_code)
                      WHERE b.packing_machine_id=? AND b.packing_date>=? ORDER BY b.packing_date DESC""",
                   (mid, (db.today() - timedelta(days=days)).isoformat()))
    for r in rows:
        r["reject_pct"] = round(100 * r["quantity_rejected"] / r["quantity_packed"], 2) if r["quantity_packed"] else None
    return rows


# ----------------------------------------------------------------------------- investigation areas
def build_areas(inv: Investigation) -> list[Area]:
    m = inv.machine
    cands: dict[str, Area] = {}

    def area(comp: str) -> Area:
        if comp not in cands:
            cands[comp] = Area(comp, AREA_TITLES.get(comp, f"{comp} condition"), 0.0)
        return cands[comp]

    for s in inv.symptoms:                                   # reported symptoms -> components (weak prior)
        for comp in SYMPTOM_COMPONENTS.get(s, []):
            a = area(comp)
            a.score += 0.5
    sim_by_comp = defaultdict(list)
    for r in inv.similar:
        sim_by_comp[r.incident["failure_component"]].append(r)
    for comp, rs in sim_by_comp.items():                     # similar historical incidents
        a = area(comp)
        a.score += sum(r.relevance for r in rs)
        same = [r for r in rs if r.scope == "same machine"]
        a.evidence.append(Fact(
            "Similar historical incidents", "; ".join(f"{r.incident['incident_id']} ({r.incident['reported_date']}, "
                                                      f"{r.incident['machine_id']}): {r.incident['title']}" for r in rs[:4]),
            Source.HISTORICAL, [r.incident["incident_id"] for r in rs],
            note=f"{len(same)} on this machine" if same else "sister machines only"))
    for f in inv.recurrence:                                 # recurring failures on this machine
        if f.label.startswith("Recurring: "):
            comp = f.label.replace("Recurring: ", "")
            if comp in cands:
                cands[comp].score += 1.0
                cands[comp].evidence.append(f)
    for sec, facts in inv.insights.get("sections", {}).items():   # deferred PM / repeat parts / precursors
        for f in facts:
            if f.source == Source.MISSING:
                continue
            for comp, a in cands.items():
                if comp.lower() in f.label.lower() or (comp == "Main drive bearing" and ("bearing" in f.value.lower()
                                                                                          or f.label.startswith("Vibration rise"))):
                    a.score += 0.8
                    a.evidence.append(f)
    sched = ms.schedule(inv.machine_id)
    for s in sched:                                          # overdue tasks that maintain the component
        if s["status"] != "Overdue":
            continue
        for comp, a in cands.items():
            if any(k in s["task"].lower() for k in cd.COMPONENT_TASKS.get(comp, ())):
                a.score += 1.0
                a.evidence.append(Fact("Overdue PM task", f"{s['task']} - due {s['next_due_date']} "
                                       f"({-s['days_until_due']} days overdue)", Source.RECORD, [s["schedule_id"]]))
    for f in inv.machine_facts:                              # current condition
        if f.source != Source.COMPUTED:
            continue
        targets = {"Vibration": ["Main drive bearing", "Shaft coupling"], "Temperature": ["Lubrication system", "Main motor"],
                   "Sealing temperature stability": ["Temperature sensor", "Sealing heater", "Sealing jaws"]}.get(f.label, [])
        for comp in targets:
            if comp in cands and (f.note or "+" in f.value):
                cands[comp].score += 0.7
                cands[comp].evidence.append(f)
    areas = [a for a in cands.values() if a.evidence]
    areas.sort(key=lambda a: a.score, reverse=True)
    for a in areas[:6]:
        a.documents = _area_docs(a.component, inv.symptoms, m, sched)
    return areas[:6]


def quality_area(inv: Investigation) -> Area | None:
    quality_syms = {"incorrect sealing", "leakage", "damaged packaging", "printing defect", "weight variation"}
    if not (set(inv.symptoms) & quality_syms) and not inv.complaints:
        return None
    a = Area("Product quality", "Product impact - batches packed during the issue and related complaints", 0.0)
    if inv.batches_at_risk:
        hi = [b for b in inv.batches_at_risk if (b["reject_pct"] or 0) >= 2]
        a.evidence.append(Fact("Batches packed in the last 7 days",
                               f"{len(inv.batches_at_risk)} batch(es); {len(hi)} with reject rate ≥2%: " +
                               ", ".join(f"{b['batch_no']} ({b['reject_pct']}%)" for b in inv.batches_at_risk[:6]),
                               Source.RECORD, [b["batch_no"] for b in inv.batches_at_risk[:6]]))
    for f in inv.complaint_patterns.get("facts", []):
        if f.label.startswith(("Recurring defect", "Open complaint")):
            a.evidence.append(f)
    a.score = 1.0 + len(a.evidence)
    a.documents = _docs_for("seal integrity leak test action on failure complaint investigation", inv.machine["type_code"])
    return a if a.evidence else None


# ----------------------------------------------------------------------------- limitations & next steps
def limitations(inv: Investigation) -> list[Fact]:
    out = [Fact("Root cause of the current issue",
                "Not established. The records show related history and patterns only; the cause must be determined "
                "by inspection and measurement.", Source.MISSING)]
    nd = [r.incident["incident_id"] for r in inv.similar if r.incident["root_cause_status"] in ("Not determined", "Probable")]
    if nd:
        out.append(Fact("Unconfirmed historical root causes",
                        f"{len(nd)} of {len(inv.similar)} similar incidents have a root cause that is only probable or "
                        f"not determined", Source.COMPUTED, nd))
    for f in inv.machine_facts:
        if f.source == Source.MISSING:
            out.append(f)
    text_wo_ids = inv.problem
    for mid in ms.resolve_machine_ids(inv.problem):
        text_wo_ids = re.sub(re.escape(mid).replace(r"\-", "[- ]?"), " ", text_wo_ids, flags=re.I)
    if not re.search(r"\d", text_wo_ids):
        out.append(Fact("Current measurements", "No measured values (temperature, vibration, sealing parameters) were "
                                                "entered with the report; the latest sensor readings are used instead.",
                        Source.MISSING))
    open_c = [r for r in inv.complaints if r.complaint["investigation_status"] != "Closed"]
    if open_c:
        out.append(Fact("Open complaint investigations", f"{len(open_c)} related complaint(s) are still under investigation; "
                                                         "their conclusions are not yet available",
                        Source.RECORD, [r.complaint["complaint_id"] for r in open_c]))
    return out


def next_steps(inv: Investigation) -> list[str]:
    steps = ["Review this evidence with the responsible maintenance engineer and quality engineer."]
    for a in inv.areas[:4]:
        docs = ", ".join(sorted({d["doc_id"] for d in a.documents})) or "approved procedures"
        steps.append(f"Examine: {a.title.lower()} - following {docs}.")
    if any(f.label == "Overdue maintenance" for f in inv.machine_facts):
        steps.append("Assess the overdue PM tasks listed above before the machine continues production.")
    if any(a.component == "Product quality" for a in inv.areas):
        steps.append("QA to assess the product impact of batches packed during the issue (SOP-QA-011 / SOP-PRD-021).")
    steps.append("Record the confirmed findings, root cause and actions in the incident record; "
                 "all maintenance decisions remain with qualified personnel.")
    return steps


# ----------------------------------------------------------------------------- LLM summary
SUMMARY_SYSTEM = """You write the summary section of an equipment investigation report in a pharmaceutical plant.
Use ONLY the EVIDENCE lines. Rules:
- 4 to 6 sentences, plain factual language, cite record ids in square brackets e.g. [MR-01909] [INC-062].
- Copy numbers exactly. Do not introduce any fact, value or id that is not in the evidence.
- Historical root causes are history: say "previous incidents involved ..." - never say what caused the current problem.
- Describe relationships as patterns or potential links that require investigation.
Return JSON: {"summary": "<text>"}"""


def evidence_pack(inv: Investigation) -> str:
    lines = [f"Reported problem (user input): {inv.problem}",
             f"Machine: {inv.machine['machine_id']} {inv.machine['machine_type']}, {inv.machine['line_name']}"]
    wanted = ("Last maintenance", "Activities performed (last maintenance)", "Tasks NOT performed (last maintenance)",
              "Parts replaced (last 90 days)", "Overdue maintenance", "Vibration", "Temperature",
              "Sealing temperature stability", "Open incidents")
    for f in inv.machine_facts:
        if f.label in wanted and f.source != Source.MISSING:
            lines.append(f"[{', '.join(f.refs[:3]) or f.source.value}] {f.label}: {f.value[:260]}")
    for r in inv.similar[:5]:
        i = r.incident
        lines.append(f"[{i['incident_id']}] Similar incident {i['reported_date']} on {i['machine_id']}: {i['title']}. "
                     f"Documented root cause ({i['root_cause_status']}): {i['root_cause'] or 'not determined'}")
    for a in inv.areas[:4]:
        for f in a.evidence[:2]:
            if f.source == Source.COMPUTED:
                lines.append(f"[{', '.join(x for x in f.refs[:3] if x != 'condition_readings') or 'computed'}] {f.label}: {f.value[:220]}")
    for f in inv.complaint_patterns.get("facts", [])[:4]:
        lines.append(f"[{', '.join(f.refs[:3])}] {f.label}: {f.value[:220]}")
    return "\n".join(dict.fromkeys(lines))


def _verify_summary(text: str, pack: str) -> tuple[str, list[str]]:
    kept, removed = [], []
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\[])", text.strip()):
        if not s:
            continue
        bad_ids = [x for x in _IDS.findall(s) if x not in pack]
        body = _IDS.sub(" ", re.sub(r"\[[^\]]*\]", lambda m: _IDS.sub(" ", m.group(0)), s))
        bad_nums = [n for n in _NUM.findall(body) if not re.search(rf"(?<![\d.]){re.escape(n)}(?!\d|\.\d)", pack)]
        if bad_ids or bad_nums:
            removed.append(f"{s}  (unsupported: {', '.join(bad_ids + bad_nums)})")
        elif CAUSAL.search(s) and not re.search(r"\b(previous|historical|past|documented)\b", s, re.I):
            removed.append(f"{s}  (states a cause for the current problem)")
        else:
            kept.append(s)
    return " ".join(kept), removed


def template_summary(inv: Investigation) -> str:
    last = next((f for f in inv.machine_facts if f.label == "Last maintenance"), None)
    parts = [f"{inv.machine_id} was reported with: {', '.join(inv.symptoms) or 'the described problem'}."]
    if last:
        parts.append(f"Last maintenance: {last.value} [{', '.join(last.refs)}].")
    if inv.similar:
        parts.append(f"{len(inv.similar)} similar historical incidents were found, e.g. "
                     + ", ".join(r.incident["incident_id"] for r in inv.similar[:3]) + ".")
    if inv.areas:
        parts.append("Highest-priority investigation areas: " + "; ".join(a.title.lower() for a in inv.areas[:3]) + ".")
    parts.append("The available records indicate patterns but do not establish the cause of the current issue.")
    return " ".join(parts)


# ----------------------------------------------------------------------------- plain-language explanation
# What each possible reason means and how it is checked / fixed - taken from the plant's manuals and SOPs.
PLAIN = {
    "Main drive bearing": ("A worn main drive bearing",
                           "a worn bearing rubs instead of rolling smoothly, which creates heat and vibration",
                           "Listen to the drive-end bearing and measure its temperature and vibration. Replace it if the "
                           "housing is above 70 °C, vibration is above 7.1 mm/s, or there is play or damage (SOP-MNT-004)."),
    "Lubrication system": ("Not enough grease on moving parts",
                           "without enough grease, the cam followers and bearings rub and get hot",
                           "Check every grease point and the lubrication records. Clean any blocked grease lines and "
                           "re-grease with the specified food-grade grease (SOP-MNT-003)."),
    "Temperature sensor": ("The temperature sensor reading wrong",
                           "if the sensor is out of calibration, the heaters can run hotter or colder than the screen shows",
                           "Calibrate the heater and thermocouple against a reference probe; it must read within ±2 °C. "
                           "Replace the thermocouple if its cable is damaged (SOP-MNT-007)."),
    "Sealing heater": ("A faulty sealing heater",
                       "a damaged heater heats the jaws unevenly, which gives weak or burnt seals",
                       "Measure the heater resistance and current and check its connections; replace heaters in pairs "
                       "(manual section 10)."),
    "Main motor": ("The main motor working too hard",
                   "if something in the drive is stiff, or the motor's cooling is blocked, the motor overheats",
                   "Measure the motor current and temperature, clean the cooling fins and fan cover, and check the drive "
                   "for anything binding (WI-GEN-001)."),
    "Sealing jaws": ("Worn or misaligned sealing jaws",
                     "jaws that are dirty, worn or not parallel give incomplete or wrinkled seals",
                     "Clean the jaws, replace torn PTFE tape and check that the jaws are parallel (WI-FFS-001); then do a "
                     "leak test (SOP-PRD-021)."),
    "Shaft coupling": ("A misaligned shaft or worn coupling",
                       "a misaligned shaft makes the machine shake and the bearings run hot",
                       "Check shaft alignment with the laser tool and replace a worn coupling spider (SOP-MNT-005)."),
    "Pneumatic system": ("Low or unsteady air pressure",
                         "if the air pressure drops, the jaws close with uneven force",
                         "Check the air pressure is 6 bar, listen for leaks and service the filter regulator."),
    "Cooling system": ("A cooling fan or filter problem",
                       "a stopped fan or blocked filter lets the electrical panel and motor overheat",
                       "Check the panel cooling fan is running and clean or replace the filter mat."),
    "Drive belt": ("A worn or loose drive belt",
                   "a slipping belt makes the speed uneven and can cause noise and heat",
                   "Check the belt for wear and set the tension as per the manual."),
}


def _median(vals):
    vals = sorted(v for v in vals if v is not None)
    return vals[len(vals) // 2] if vals else None


def explain(inv: Investigation) -> str:
    """Plain-language answer: what is happening, possible reasons (with why), and how to check / fix."""
    mid = inv.machine_id
    name = inv.machine["machine_name"]
    today = db.today()
    out = [f"## {name} ({mid})"]

    # 1. what is happening now (numbers explained against normal)
    now = []
    temp_up = vib_up = False
    rd = db.rows("SELECT * FROM condition_readings WHERE machine_id=? AND reading_date>=? ORDER BY reading_date",
                 (mid, (today - timedelta(days=37)).isoformat()))
    if rd:
        cut = (today - timedelta(days=7)).isoformat()
        rec = [r for r in rd if r["reading_date"] > cut]
        base = [r for r in rd if r["reading_date"] <= cut]
        t_norm, t_now, last = _median([r["max_temp_c"] for r in base]), _median([r["max_temp_c"] for r in rec]), rd[-1]
        if t_norm and t_now:
            diff = t_now - t_norm
            temp_up = diff >= 3
            now.append(f"🌡️ **Temperature:** normally the hottest part of this machine runs at about **{t_norm:.0f} °C**. "
                       f"In the last 7 days it has been about **{t_now:.0f} °C**, so it is running "
                       + (f"**about {diff:.0f} °C hotter than normal**" if diff >= 3 else "at its normal temperature")
                       + f" (latest reading {last['max_temp_c']:.0f} °C on {last['reading_date']}).")
        v_norm, v_now = _median([r["vibration_mm_s"] for r in base]), last["vibration_mm_s"]
        if v_norm:
            ratio = v_now / v_norm
            vib_up = ratio >= 1.25
            now.append(f"📳 **Vibration (shaking):** now **{v_now:.1f} mm/s**, normally about **{v_norm:.1f} mm/s**"
                       + (f" - that is **{ratio:.1f} times higher than normal**" if ratio >= 1.3 else "")
                       + (". Above 4.5 mm/s the vibration SOP (SOP-MNT-005) says maintenance must be planned, and above "
                          "7.1 mm/s the machine must be stopped." if v_now >= 4.5 else "."))
    else:
        now.append("No sensor readings are available for this machine.")
    reported = set(inv.symptoms)
    if rd and (("overheating" in reported and not temp_up) or ("vibration" in reported and not vib_up)):
        now.append("ℹ️ The reported " + " and ".join(s for s in ("overheating", "vibration") if s in reported) +
                   " does **not** show in the daily sensor readings yet - the problem may be short or intermittent, "
                   "so measure it on the machine.")
    last_m = ms.last_maintenance(mid)
    if last_m:
        txt = f"🔧 **Last service:** {last_m['date']} ({last_m['days_ago']} days ago, {last_m['maintenance_type'].lower()})."
        if last_m["deferred_tasks"]:
            txt += f" These jobs were **not done**: {', '.join(t.lower() for t in last_m['deferred_tasks'])}."
        overdue = [s for s in ms.schedule(mid) if s["status"] == "Overdue"]
        if overdue:
            txt += " Overdue now: " + "; ".join(f"{s['task'].lower()} (**{-s['days_until_due']} days late**)"
                                               for s in overdue) + "."
        now.append(txt)
    rr = db.one("""SELECT 100.0*SUM(CASE WHEN prod_date>=? THEN units_rejected END)/SUM(CASE WHEN prod_date>=? THEN units_produced END) w,
                          100.0*SUM(CASE WHEN prod_date<? THEN units_rejected END)/SUM(CASE WHEN prod_date<? THEN units_produced END) n
                   FROM production_runs WHERE machine_id=? AND prod_date>=?""",
                (d7 := (today - timedelta(days=7)).isoformat(), d7, d7, d7, mid,
                 (today - timedelta(days=60)).isoformat()))
    if rr and rr["w"] and rr["n"] and rr["w"] >= 1.5 * rr["n"]:
        now.append(f"📦 **Product quality:** {rr['w']:.1f}% of packs were rejected this week, against a normal "
                   f"{rr['n']:.1f}%. Open sealing complaints exist for this machine.")
    out += ["### What is happening now", *[f"- {x}" for x in now]]

    # 2. possible reasons, each with the evidence in plain words and what fixed it before
    reasons = [a for a in inv.areas if a.component in PLAIN][:4]
    if reasons:
        out.append("### Possible reasons (from this machine's history)")
    for n, a in enumerate(reasons, 1):
        title, meaning, _fix = PLAIN[a.component]
        why = []
        same = [r for r in inv.similar if r.incident["failure_component"] == a.component]
        if same:
            ex = same[0].incident
            cause = ex["root_cause"] or "not recorded"
            cause = cause[0].lower() + cause[1:]
            why.append(f"it happened before: {ex['incident_id']} on {ex['reported_date']} ({ex['machine_id']}) - "
                       f"\"{ex['title'].lower()}\", cause found: {cause}")
        for f in a.evidence:
            if f.label.startswith("Recurring: "):
                why.append(f"this part has failed {f.value.split(' incidents')[0]} times in the last 2 years")
            elif f.label.startswith("Deferred PM before"):
                why.append("before earlier failures, the related maintenance job had been skipped")
            elif f.label == "Overdue PM task":
                why.append(f"{f.value.split(' - ')[0].lower()} is overdue right now")
            elif f.label.startswith("Vibration rise before") and vib_up:
                why.append("before past failures the vibration rose in the same way it is rising now")
        fixes = [h for h in inv.action_history if h["action_type"] == "Corrective"
                 and any(r.incident["incident_id"] in h["incidents"] for r in same)]
        fix_txt = ""
        if fixes:
            f0 = fixes[0]
            done = f0["effective"] + f0["partially"] + f0["not_effective"]
            act = f0["action"][0].lower() + f0["action"][1:]
            if not done:
                result = "."
            elif f0["effective"] == done:
                result = " - and the problem did not come back."
            elif f0["effective"] == 0:
                result = " - but the problem came back afterwards, so it did not fix the real cause."
            else:
                result = f" - it solved the problem {f0['effective']} out of {done} times."
            fix_txt = f" Last time we *{act}*{result}"
        out.append(f"**{n}. {title}** - {meaning}.\n   *Why we suspect it:* " +
                   ("; ".join(dict.fromkeys(why)) if why else "linked to the reported symptoms") + "." + fix_txt)

    # 3. how to check and fix
    if reasons:
        out.append("### How to check and fix it")
        steps = [PLAIN[a.component][2] for a in reasons]
        steps.insert(0, "Stop the machine if the bearing housing is above 70 °C or vibration is above 7.1 mm/s, and lock "
                        "it out (LOTO, SOP-MNT-006) before any work.")
        sealing = inv.machine["type_code"] in ("FFS", "BLS")
        steps.append("After the repair, run the machine and check the temperature and vibration are back to normal"
                     + (", then do a seal leak test (SOP-PRD-021) before restarting production." if sealing
                        else " before restarting production."))
        steps.append("Write down what you found and fixed in the incident record.")
        out += [f"{i}. {s}" for i, s in enumerate(steps, 1)]
    out.append("\n⚠️ *These are possible reasons based on this machine's records and our manuals. The real cause must "
               "be confirmed by a qualified engineer during inspection.*")
    return "\n".join(out)


# ----------------------------------------------------------------------------- orchestration
def run(problem: str, machine_id: str | None = None, use_llm: bool = True, progress=None) -> Investigation:
    def step(name):
        if progress:
            progress(name)
        return time.time()

    t = step("Identifying machine and symptoms")
    if not machine_id:
        found = ms.resolve_machine_ids(problem)
        machine_id = found[0] if found else None
    m = ms.get_machine(machine_id) if machine_id else None
    inv = Investigation(problem=problem, machine_id=machine_id, machine=m, symptoms=sym.extract(problem))
    if not m:
        inv.error = "No machine identified. Select the machine or include its id (e.g. PKG-204) in the description."
        return inv
    inv.timings["identify"] = round(time.time() - t, 2)

    t = step("Retrieving machine information and maintenance history")
    inv.machine_facts = ms.machine_facts(machine_id)
    inv.batches_at_risk = _recent_batches(machine_id)
    inv.timings["machine"] = round(time.time() - t, 2)

    t = step("Searching similar historical incidents")
    inv.similar, _ = isvc.find_similar(problem, machine_id, k=8)
    inv.recurrence = isvc.recurrence(machine_id)
    inv.timings["incidents"] = round(time.time() - t, 2)

    t = step("Searching quality complaints")
    inv.complaints, _ = csvc.find_related(problem, machine_id, k=10)
    inv.complaint_patterns = csvc.patterns(machine_id)
    inv.timings["complaints"] = round(time.time() - t, 2)

    t = step("Correlating across maintenance, sensors, incidents and quality")
    inv.insights = cd.machine_insights(machine_id, inv.symptoms)
    inv.action_history = cd.action_history([r.incident["incident_id"] for r in inv.similar])
    inv.timings["cross_domain"] = round(time.time() - t, 2)

    t = step("Identifying investigation areas and relevant procedures")
    inv.areas = build_areas(inv)
    qa = quality_area(inv)
    if qa:
        inv.areas.append(qa)
    seen, docs = set(), []
    for a in inv.areas:
        for d in a.documents:
            key = (d["doc_id"], d["section"])
            if key not in seen:
                seen.add(key)
                docs.append(d)
    inv.documents = docs
    inv.limitations = limitations(inv)
    inv.next_steps = next_steps(inv)
    inv.timings["areas"] = round(time.time() - t, 2)

    t = step("Writing investigation summary (local LLM)")
    if use_llm:
        pack = evidence_pack(inv)
        try:
            out = llm.chat_json([{"role": "system", "content": SUMMARY_SYSTEM},
                                 {"role": "user", "content": f"EVIDENCE:\n{pack}\n\nWrite the investigation summary."}],
                                schema={"type": "object", "properties": {"summary": {"type": "string"}},
                                        "required": ["summary"]}, temperature=0.1, max_tokens=400)
            text, removed = _verify_summary(out.get("summary", ""), pack)
            inv.summary_removed = removed
            if len(text) > 80:
                inv.summary, inv.summary_source = text, Source.AI
        except llm.OllamaError as e:
            inv.summary_removed = [f"LLM unavailable: {e}"]
    if not inv.summary:
        inv.summary, inv.summary_source = template_summary(inv), Source.COMPUTED
    inv.timings["summary"] = round(time.time() - t, 2)
    return inv

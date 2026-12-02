"""Generates all transactional records (incidents, maintenance, CAPA, batches,
complaints, condition readings) with realistic cross-domain correlations."""
from __future__ import annotations

import math
import random
from collections import defaultdict
from datetime import date, timedelta

from . import catalog as C
from .config import SEED, history_start
from .failure_modes import DEFECT_TEXT, DEFECTS, FAILURE_MODES as FM, NON_MACHINE_FINDINGS

SHIFTS = ["A", "B", "C"]
SHIFT_NAME = {"A": "morning", "B": "afternoon", "C": "night"}
CITIES = ["Hyderabad", "Chennai", "Bengaluru", "Pune", "Mumbai", "Kolkata", "Delhi", "Lucknow", "Jaipur",
          "Vijayawada", "Bhubaneswar", "Nagpur", "Indore", "Kochi", "Patna", "Ahmedabad"]
COMPLAINT_SOURCES = [("Pharmacist", 22), ("Distributor", 20), ("Hospital", 12), ("Consumer", 18),
                     ("Internal QA (IPQC)", 18), ("Finished Goods Inspection", 10)]

TECH_POOL = {
    "Packaging": ["T-001", "T-012", "T-017", "T-002", "T-003", "T-007"],
    "Manufacturing": ["T-013", "T-016", "T-018", "T-009", "T-002"],
    "Utilities": ["T-008", "T-014", "T-005"],
    "Electrical": ["T-005", "T-006", "T-015"],
    "Calibration": ["T-004", "T-011"],
}
ELECTRICAL_MODES = {"PLC_FAULT", "VFD_FAULT", "MOTOR_OVERLOAD", "COOLING_FAN", "HEATER_FAIL"}
CALIB_MODES = {"TC_DRIFT", "CALIB_DRIFT"}

# Packaging-line secondary equipment (stage, machine)
LINE_SECONDARY = {
    "L-PKG-01": [("Labelling", "LBL-402"), ("Conveying", "CNV-901")],
    "L-PKG-02": [("Cartoning", "CTN-303"), ("Checkweighing", "CKW-502"), ("Conveying", "CNV-902")],
    "L-BLS-01": [("Cartoning", "CTN-301"), ("Checkweighing", "CKW-501"), ("Conveying", "CNV-903")],
    "L-BLS-02": [("Cartoning", "CTN-302")],
    "L-LIQ-01": [("Induction Sealing", "SEL-451"), ("Labelling", "LBL-401"), ("Conveying", "CNV-904")],
}
COATED = {"PRD-MET-500", "PRD-ATV-10", "PRD-PAN-40", "PRD-AZI-500"}
PACK_MACHINE_TYPES = {"Sachet": "FFS", "Blister": "BLS", "Bottle": "FIL"}

# Incident modes that make operators/technicians defer related PM tasks beforehand
DEFERRAL_LINKS = {
    "LUB_FAIL": (40, ("lubrication", "greasing", "oil"), "Not performed - deferred due to production priority"),
    "TC_DRIFT": (100, ("calibration",), "Not performed - deferred, calibration technician unavailable"),
    "FILTER_CLOG": (40, ("filter",), "Not performed - filter stock not available, deferred"),
}

PM_OBSERVATIONS = [
    "No abnormality observed.", "Machine in satisfactory condition.", "Minor powder accumulation cleaned.",
    "All checks within limits.", "Slight oil seepage observed; monitored.", "Guards and interlocks verified.",
    "Minor wear observed on wear parts; to be monitored at next PM.", "Machine handed over to production after PM.",
]


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


class Generator:
    def __init__(self, ref: date):
        self.ref = ref
        self.start = history_start(ref)
        self.rng = random.Random(SEED)
        self.part_types = {p[0]: set(p[3].split(",")) for p in C.PARTS}
        self.machines: dict[str, dict] = {}
        self.incidents: list[dict] = []
        self.cas: list[dict] = []
        self.maint: list[dict] = []
        self.activities: list[dict] = []
        self.parts_used: list[dict] = []
        self.schedule: list[dict] = []
        self.readings: list[dict] = []
        self.batches: list[dict] = []
        self.batch_equipment: list[dict] = []
        self.complaints: list[dict] = []
        self.deferrals: dict[str, list] = defaultdict(list)

    # ------------------------------------------------------------------ helpers
    def rdate(self, a: date, b: date) -> date:
        if b <= a:
            return a
        return a + timedelta(days=self.rng.randint(0, (b - a).days))

    def wchoice(self, weighted: dict | list):
        items = list(weighted.items()) if isinstance(weighted, dict) else weighted
        total = sum(w for _, w in items)
        r = self.rng.uniform(0, total)
        for k, w in items:
            r -= w
            if r <= 0:
                return k
        return items[-1][0]

    def pick_parts(self, mode: str, mtype: str, maxn: int = 2) -> list[str]:
        cands = [p for p in FM[mode]["parts"] if mtype in self.part_types[p]]
        if not cands:
            return []
        first = cands[0]
        out = [first]
        if len(cands) > 1 and self.rng.random() < 0.35 and maxn > 1:
            out.append(self.rng.choice(cands[1:]))
        return out

    def tech_for(self, machine: dict, mode: str | None = None, task: str | None = None) -> str:
        if mode in CALIB_MODES or (task and "calibrat" in task.lower()):
            pool = TECH_POOL["Calibration"]
        elif mode in ELECTRICAL_MODES:
            pool = TECH_POOL["Electrical"]
        else:
            pool = TECH_POOL[C.MACHINE_TYPES[machine["type"]]["category"]]
        return self.rng.choice(pool)

    def fill(self, text: str, m: dict, mode: str, shift: str, extra: dict | None = None) -> str:
        b = C.MACHINE_TYPES[m["type"]]["baseline"]
        a = FM[mode]["anomaly"]
        temp = round(b["temp"] + a["temp"] + self.rng.uniform(1, 6))
        vib = round(b["vib"] + a["vib"] + self.rng.uniform(0.3, 1.8), 1)
        seal = round((b["seal"] or b["temp"]) + a["seal"] + self.rng.uniform(-3, 3))
        vals = dict(mid=m["id"], shift=SHIFT_NAME[shift], temp=temp, vib=vib, seal=seal)
        if extra:
            vals.update(extra)
        return text.format(**vals)

    # ------------------------------------------------------------------ machines
    def build_machines(self):
        for mid, mtype, name, line, inst, crit, status in C.MACHINES:
            t = C.MACHINE_TYPES[mtype]
            install = _d(inst)
            active_from = max(self.start, install) if install else None
            active_to = self.ref
            if status == "Decommissioned":
                active_to = self.ref - timedelta(days=420)
            if mid == "PKG-206":
                install = self.ref - timedelta(days=11)
            self.machines[mid] = dict(
                id=mid, type=mtype, name=name, line=line, install=install, crit=crit, status=status,
                active_from=active_from, active_to=active_to,
                manufacturer=t["manufacturer"], model=t["model"], manual=t["manual"],
                serial=f"{t['model'].replace('-', '')}-{install.year if install else 0}-{abs(hash(mid)) % 9000 + 1000}",
                pm_interval=C.PM_INTERVAL[crit],
            )
        # deterministic serials (hash() is salted per process)
        for i, m in enumerate(self.machines.values()):
            m["serial"] = f"{m['model'].replace('-', '')}-{m['install'].year if m['install'] else 'NA'}-{1000 + i * 37}"

    def machine_rows(self):
        decom = self.ref - timedelta(days=420)
        rows = []
        for m in self.machines.values():
            notes = None
            if m["id"] == "PKG-206":
                notes = "New machine under commissioning (IQ/OQ in progress). No maintenance or incident history yet."
            if m["status"] == "Decommissioned":
                notes = f"Decommissioned on {decom.isoformat()}; replaced by newer press capacity."
            rows.append(dict(
                machine_id=m["id"], machine_name=m["name"], type_code=m["type"],
                machine_type=C.MACHINE_TYPES[m["type"]]["name"], manufacturer=m["manufacturer"],
                model=m["model"], serial_no=m["serial"], line_id=m["line"],
                install_date=m["install"].isoformat() if m["install"] else None,
                criticality=m["crit"], status=m["status"], pm_frequency_days=m["pm_interval"],
                manual_doc_id=m["manual"], notes=notes))
        return rows

    # ------------------------------------------------------------------ incidents
    def chronic_modes(self, m: dict) -> list[str]:
        if m["id"] == "PKG-204":
            return ["BRG_WEAR", "LUB_FAIL", "TC_DRIFT", "JAW_MISALIGN"]
        modes = list(C.MACHINE_TYPES[m["type"]]["failure_modes"].keys())
        return self.rng.sample(modes, k=min(2, len(modes)))

    def make_incident(self, m: dict, d: date, mode: str, forced: dict | None = None) -> dict:
        f = FM[mode]
        forced = forced or {}
        shift = forced.get("shift") or self.rng.choice(SHIFTS)
        sev = forced.get("severity") or self.wchoice({"High": 25, "Medium": 50, "Low": 25})
        downtime = {"High": (4, 16), "Medium": (1, 6), "Low": (0.5, 2)}[sev]
        age = (self.ref - d).days
        if age <= 21:
            status = self.wchoice({"Open": 40, "Under Investigation": 60})
        else:
            status = "Closed"
        cause, cat = self.rng.choice(f["causes"])
        rc_status = self.wchoice({"Confirmed": 72, "Probable": 18, "Not determined": 10})
        if cause is None:
            rc_status = "Not determined"
        if status != "Closed":
            cause, cat, rc_status = None, None, "Pending investigation"
        elif rc_status == "Not determined":
            cause, cat = None, None
        inc = dict(
            machine_id=m["id"], reported_date=d, shift=shift, reported_by=self.rng.choice(C.OPERATORS),
            title=forced.get("title") or self.rng.choice(f["titles"]),
            description=forced.get("description") or self.fill(self.rng.choice(f["descriptions"]), m, mode, shift),
            symptoms=", ".join(forced.get("symptoms") or f["symptoms"]),
            failure_component=f["component"], severity=sev,
            downtime_hours=forced.get("downtime") or round(self.rng.uniform(*downtime), 1),
            technician_observations=forced.get("observation") or self.rng.choice(f["observations"]),
            root_cause=forced.get("root_cause", cause), cause_category=forced.get("cause_category", cat),
            root_cause_status=forced.get("root_cause_status", rc_status),
            failure_code=mode if status == "Closed" else None,
            status=status, closed_date=None,
            related_doc_ids=",".join(dict.fromkeys(f["docs"] + [m["manual"]])),
            _mode=mode, _forced_actions=forced.get("actions"), _forced_parts=forced.get("parts"),
            _forced_effect=forced.get("effectiveness"),
        )
        if status == "Closed":
            inc["closed_date"] = min(self.ref, d + timedelta(days=self.rng.randint(1, 25)))
        return inc

    def build_incidents(self):
        rate = {"A": 9.0, "B": 6.0, "C": 4.0}  # 8 machines -> ~200 incidents over 3 years
        for m in self.machines.values():
            if not m["active_from"]:
                continue
            years = (m["active_to"] - m["active_from"]).days / 365
            n = max(1, round(rate[m["crit"]] * years * self.rng.uniform(0.7, 1.3)))
            weights = dict(C.MACHINE_TYPES[m["type"]]["failure_modes"])
            for cm in self.chronic_modes(m):
                weights[cm] = weights.get(cm, 3) * 3
            for _ in range(n):
                d = self.rdate(m["active_from"], m["active_to"])
                if m["id"] == "PKG-204" and (self.ref - d).days < 75:
                    continue  # scenario controls PKG-204's recent history
                self.incidents.append(self.make_incident(m, d, self.wchoice(weights)))
        self.incidents.sort(key=lambda x: x["reported_date"])

    def insert_at(self, items: list, pos_1based: int, item: dict, date_key: str):
        """Insert item so that it receives sequence number pos_1based after sorting."""
        idx = pos_1based - 1
        prev_d = items[idx - 1][date_key] if idx > 0 else self.start
        next_d = items[idx][date_key] if idx < len(items) else self.ref
        item[date_key] = self.rdate(prev_d, next_d)
        items.insert(idx, item)

    def assign_incident_ids(self):
        for i, inc in enumerate(self.incidents, 1):
            inc["incident_id"] = f"INC-{i:03d}"

    # ------------------------------------------------------------------ CAPA
    def build_cas(self):
        n = 0
        by_machine_mode = defaultdict(list)
        for inc in self.incidents:
            by_machine_mode[(inc["machine_id"], inc["_mode"])].append(inc)
        for inc in self.incidents:
            f = FM[inc["_mode"]]
            if inc["_forced_actions"]:
                acts = inc["_forced_actions"]
            else:
                corr = [a for a in f["actions"] if a[0] == "Corrective"]
                prev = [a for a in f["actions"] if a[0] == "Preventive"]
                acts = self.rng.sample(corr, k=min(len(corr), self.rng.randint(1, 2)))
                acts += self.rng.sample(prev, k=min(len(prev), self.rng.randint(0, 2)))
            inc["corrective_action_summary"] = "; ".join(a[1] for a in acts) if inc["status"] != "Open" else None
            inc["_ca_ids"] = []
            for atype, desc in acts:
                n += 1
                ca_id = f"CA-{n:04d}"
                d0 = inc["reported_date"]
                target = d0 + timedelta(days=self.rng.randint(1, 5) if atype == "Corrective" else self.rng.randint(15, 45))
                owner = self.rng.choice(["T-001", "T-010", "T-016", "T-004", "T-008"]) if atype == "Preventive" \
                    else self.tech_for(self.machines[inc["machine_id"]], inc["_mode"])
                completion, status = None, None
                if inc["status"] == "Open":
                    status = "Open"
                elif inc["status"] == "Under Investigation":
                    status = "In Progress"
                else:
                    completion = target + timedelta(days=self.rng.randint(-2, 12))
                    if completion > self.ref:
                        completion, status = None, ("Overdue" if target < self.ref else "In Progress")
                    else:
                        status = "Completed"
                effect, recur, note = "Not Verified", "Pending", "Effectiveness check pending."
                if completion:
                    window_end = completion + timedelta(days=90)
                    later = [x for x in by_machine_mode[(inc["machine_id"], inc["_mode"])]
                             if completion < x["reported_date"] <= window_end]
                    if later:
                        effect = self.rng.choice(["Not Effective", "Partially Effective"])
                        recur = "Yes"
                        note = f"Similar {f['component'].lower()} issue recurred on {later[0]['reported_date'].isoformat()} (see {later[0].get('incident_id', 'later incident')})."
                    elif window_end <= self.ref:
                        effect, recur = "Effective", "No"
                        note = f"No recurrence of {f['component'].lower()} issue within 90 days (verified {window_end.isoformat()})."
                    else:
                        note = f"90-day effectiveness review due on {window_end.isoformat()}."
                if inc["_forced_effect"] and completion:
                    effect, recur, note = inc["_forced_effect"]
                self.cas.append(dict(
                    ca_id=ca_id, incident_id=inc["incident_id"], machine_id=inc["machine_id"], action_type=atype,
                    description=desc, owner_id=owner, raised_date=d0.isoformat(), target_date=target.isoformat(),
                    completion_date=completion.isoformat() if completion else None, status=status,
                    effectiveness=effect, recurrence_within_90d=recur, verification_notes=note))
                inc["_ca_ids"].append(ca_id)

    # ------------------------------------------------------------------ maintenance
    def task_result(self, m: dict, task: str) -> str:
        t = task.lower()
        b = C.MACHINE_TYPES[m["type"]]["baseline"]
        r = self.rng.random()
        if "vibration" in t:
            v = round(b["vib"] * self.rng.uniform(0.85, 1.35), 1)
            return f"Vibration {v} mm/s - within acceptable limit" if v < 4.5 else f"Vibration {v} mm/s - elevated, monitor"
        if "calibrat" in t:
            return "Calibrated - within tolerance" if r < 0.8 else f"As-found deviation {self.rng.randint(3, 6)} units; adjusted and recalibrated"
        if any(k in t for k in ("lubrication", "greasing", "oil")):
            return "Performed as per lubrication chart" if r < 0.85 else "Performed; old grease purged, slight discoloration noted"
        if "clean" in t:
            return "Cleaned" if r < 0.8 else "Cleaned; minor residue build-up removed"
        if "inspection" in t or "check" in t or "verification" in t:
            if r < 0.72:
                return "Checked - OK"
            if r < 0.92:
                return "Minor wear observed - monitor"
            return "Adjusted to specification"
        return "Completed"

    def build_deferrals(self):
        for inc in self.incidents:
            link = DEFERRAL_LINKS.get(inc["_mode"])
            if link and self.rng.random() < 0.75:
                days, keys, reason = link
                d = inc["reported_date"]
                self.deferrals[inc["machine_id"]].append((d - timedelta(days=days), d, keys, reason))

    def deferral_for(self, mid: str, d: date, task: str) -> str | None:
        for a, b, keys, reason in self.deferrals.get(mid, []):
            if a <= d < b and any(k in task.lower() for k in keys):
                return reason
        return None

    def add_maint(self, rec: dict, acts: list[tuple[str, str]], parts: list[tuple[str, int, str]]):
        rec["_acts"], rec["_parts"] = acts, parts
        self.maint.append(rec)

    def build_pm(self):
        for m in self.machines.values():
            if not m["active_from"]:
                continue
            tasks = C.MACHINE_TYPES[m["type"]]["pm_tasks"]
            last = {t[0]: m["active_from"] - timedelta(days=self.rng.randint(0, t[1])) for t in tasks}
            m["_last_done"] = last
            interval = m["pm_interval"]
            d = m["active_from"] + timedelta(days=self.rng.randint(0, interval))
            while d <= m["active_to"]:
                if m["id"] == "PKG-204" and (self.ref - d).days < 40:
                    break
                due = [t for t in tasks if (d - last[t[0]]).days >= t[1] - 7]
                if due:
                    pm_deferred = self.rng.random() < 0.035
                    acts, parts = [], []
                    performed = 0
                    for task, freq, _doc in due:
                        reason = "Not performed - PM deferred due to production priority" if pm_deferred \
                            else self.deferral_for(m["id"], d, task)
                        if reason:
                            acts.append((task, reason))
                            continue
                        res = self.task_result(m, task)
                        acts.append((task, res))
                        last[task] = d
                        performed += 1
                        tl = task.lower()
                        if any(k in tl for k in ("lubrication", "greasing")) and "GRS-EP2-FG" in self.part_ids_for(m):
                            parts.append(("GRS-EP2-FG", self.rng.randint(1, 2), "Consumable - scheduled lubrication"))
                        if "oil" in tl and "GBX-OIL-320" in self.part_ids_for(m) and self.rng.random() < 0.3:
                            parts.append(("GBX-OIL-320", 1, "Oil top-up"))
                        if "filter" in tl and self.rng.random() < 0.35:
                            fp = [p for p in ("FLT-BAG-FBD", "FLT-PRE-G4", "FLT-FINE-F9", "FLT-VAC-CPF") if p in self.part_ids_for(m)]
                            if fp:
                                parts.append((fp[0], 1, "Filter replaced - scheduled"))
                        if "jaw" in tl and "PTFE-TAPE-25" in self.part_ids_for(m) and self.rng.random() < 0.4:
                            parts.append(("PTFE-TAPE-25", 1, "PTFE tape worn - replaced during PM"))
                        if "belt" in tl and res.startswith("Minor wear") and self.rng.random() < 0.4:
                            bp = [p for p in ("BLT-HTD-8M", "BLT-V-B52", "BLT-CNV-PU") if p in self.part_ids_for(m)]
                            if bp:
                                parts.append((bp[0], 1, "Belt wear observed - replaced proactively"))
                    status = "Completed" if performed == len(due) else ("Deferred" if performed == 0 else "Partially Completed")
                    rtype = "Calibration" if all("calibrat" in t[0].lower() for t in due) else "Preventive"
                    self.add_maint(dict(
                        machine_id=m["id"], date=d, maintenance_type=rtype, technician_id=self.tech_for(m, task=due[0][0]),
                        duration_hours=round(0.5 * len(due) + self.rng.uniform(0.2, 1.5), 1),
                        summary=f"Scheduled preventive maintenance - {len(due)} task(s)",
                        observations="PM deferred; machine released to production without PM." if status == "Deferred"
                        else self.rng.choice(PM_OBSERVATIONS),
                        status=status, next_due_date=d + timedelta(days=interval), linked_incident_id=None), acts, parts)
                d += timedelta(days=interval + self.rng.randint(-3, 3))

    def part_ids_for(self, m: dict) -> set[str]:
        return {p for p, ts in self.part_types.items() if m["type"] in ts}

    def build_cm(self):
        for inc in self.incidents:
            m = self.machines[inc["machine_id"]]
            mode = inc["_mode"]
            d = inc["reported_date"] + timedelta(days=0 if self.rng.random() < 0.7 else 1)
            if d > self.ref:
                d = self.ref
            acts = [("Inspection and fault diagnosis", inc["technician_observations"])]
            parts = []
            if inc["status"] == "Open":
                acts = [("Inspection and fault diagnosis", "In progress - " + inc["technician_observations"])]
                status = "In Progress"
            else:
                corr = [c for c in self.cas if c["incident_id"] == inc["incident_id"] and c["action_type"] == "Corrective"]
                for c in corr:
                    acts.append((c["description"], "Completed" if c["status"] == "Completed" else c["status"]))
                plist = inc["_forced_parts"] if inc["_forced_parts"] is not None else self.pick_parts(mode, m["type"])
                parts = [(p, 2 if p.startswith("BRG") and self.rng.random() < 0.2 else 1,
                          f"Replaced during repair of {inc['incident_id']}") for p in plist]
                acts.append(("Trial run and handover to production", "Machine run for 30 min; parameters within limits"))
                status = "Completed" if inc["status"] == "Closed" else "In Progress"
            self.add_maint(dict(
                machine_id=m["id"], date=d, maintenance_type="Breakdown" if inc["severity"] == "High" else "Corrective",
                technician_id=self.tech_for(m, mode), duration_hours=round(max(0.5, inc["downtime_hours"] * 0.8), 1),
                summary=f"Corrective maintenance for {inc['incident_id']}: {inc['title']}",
                observations=inc["technician_observations"], status=status, next_due_date=None,
                linked_incident_id=inc["incident_id"]), acts, parts)

    def finalize_maintenance(self):
        self.maint.sort(key=lambda r: (r["date"], r["machine_id"]))
        aid = 0
        for i, r in enumerate(self.maint, 1):
            r["mr_id"] = f"MR-{i:05d}"
            r["work_order_no"] = f"WO-{r['date'].strftime('%y')}-{i:05d}"
            for task, res in r.pop("_acts"):
                aid += 1
                self.activities.append(dict(activity_id=aid, mr_id=r["mr_id"], activity=task, result=res))
            for p, q, why in r.pop("_parts"):
                self.parts_used.append(dict(mr_id=r["mr_id"], part_no=p, quantity=q, reason=why))
            r["date"] = r["date"].isoformat()
            r["next_due_date"] = r["next_due_date"].isoformat() if r["next_due_date"] else None

    def build_schedule(self):
        sid = 0
        done = defaultdict(dict)  # machine -> task -> last date performed
        recs = {r["mr_id"]: r for r in self.maint}
        for a in self.activities:
            r = recs[a["mr_id"]]
            if r["maintenance_type"] in ("Preventive", "Calibration") and not a["result"].startswith("Not performed"):
                prev = done[r["machine_id"]].get(a["activity"])
                if not prev or r["date"] > prev:
                    done[r["machine_id"]][a["activity"]] = r["date"]
        for m in self.machines.values():
            if m["status"] == "Decommissioned":
                continue
            for task, freq, doc in C.MACHINE_TYPES[m["type"]]["pm_tasks"]:
                sid += 1
                last = done[m["id"]].get(task)
                if m["id"] == "PKG-206":
                    nxt = (m["install"] + timedelta(days=30)).isoformat()
                    status = "Scheduled (post-commissioning)"
                elif last:
                    nd = date.fromisoformat(last) + timedelta(days=freq)
                    nxt = nd.isoformat()
                    status = "Overdue" if nd < self.ref else ("Due soon" if (nd - self.ref).days <= 7 else "Scheduled")
                else:
                    nxt, status = None, "No record"
                self.schedule.append(dict(schedule_id=f"PMS-{sid:04d}", machine_id=m["id"], task=task,
                                          frequency_days=freq, last_done_date=last, next_due_date=nxt,
                                          status=status, procedure_doc_id=doc))

    # ------------------------------------------------------------------ condition monitoring
    def build_readings(self, days: int = 730):
        incs = defaultdict(list)
        for inc in self.incidents:
            incs[inc["machine_id"]].append(inc)
        for m in self.machines.values():
            if m["crit"] != "A" or not m["active_from"]:
                continue
            b = C.MACHINE_TYPES[m["type"]]["baseline"]
            d0 = max(m["active_from"], self.ref - timedelta(days=days - 1))
            d = d0
            while d <= m["active_to"]:
                if self.rng.random() < 0.012:  # sensor offline / data gap
                    d += timedelta(days=1)
                    continue
                fac = {"temp": 0.0, "vib": 0.0, "seal": 0.0}
                seal_noise = 1.2
                for inc in incs[m["id"]]:
                    a = FM[inc["_mode"]]["anomaly"]
                    delta = (inc["reported_date"] - d).days
                    if 0 <= delta <= 10:
                        w = 1 - delta / 11
                    elif -1 <= delta < 0 and inc["status"] == "Closed":
                        w = 0.6
                    elif delta < 0 and inc["status"] != "Closed":
                        w = 1.0
                    else:
                        continue
                    for k in fac:
                        if abs(a[k] * w) > abs(fac[k]):
                            fac[k] = a[k] * w
                    if inc["_mode"] == "TC_DRIFT":
                        seal_noise = max(seal_noise, 5 * w)
                if m["id"] == "PKG-204":
                    days_left = (self.ref - d).days
                    if days_left <= 11:  # current, unrecorded developing problem
                        w = 1 - days_left / 12
                        fac["temp"] = max(fac["temp"], 13 * w)
                        fac["vib"] = max(fac["vib"], 3.6 * w)
                        fac["seal"] = -5 * w
                        seal_noise = max(seal_noise, 1.2 + 6 * w)
                season = 2.0 * math.sin(2 * math.pi * (d.timetuple().tm_yday - 100) / 365)
                temp = b["temp"] + season + self.rng.gauss(0, 1.0) + fac["temp"]
                vib = max(0.3, b["vib"] * (1 + self.rng.gauss(0, 0.07)) + fac["vib"])
                seal = None
                if b["seal"]:
                    seal = b["seal"] + self.rng.gauss(0, seal_noise) + fac["seal"]
                speed = None
                if b["speed"]:
                    speed = b["speed"] * (1 + self.rng.gauss(0, 0.02)) * (1 - 0.04 * (fac["vib"] + abs(fac["seal"]) / 4))
                activity = abs(fac["temp"]) / 5 + fac["vib"] + abs(fac["seal"]) / 5
                alarms = int(self.rng.expovariate(1 / (0.25 + 1.5 * activity)))
                self.readings.append(dict(
                    machine_id=m["id"], reading_date=d.isoformat(), avg_temp_c=round(temp - 2.5, 1),
                    max_temp_c=round(temp + self.rng.uniform(1, 3), 1), vibration_mm_s=round(vib, 2),
                    sealing_temp_c=round(seal, 1) if seal else None, speed_per_min=round(speed) if speed else None,
                    alarm_count=alarms))
                d += timedelta(days=1)

    # ------------------------------------------------------------------ batches
    def active(self, mid: str, d: date) -> bool:
        m = self.machines[mid]
        return bool(m["active_from"]) and m["active_from"] <= d <= m["active_to"]

    def build_batches(self):
        prods = defaultdict(list)
        for p in C.PRODUCTS:
            prods[p[3]].append(p)
        upstream = {
            "TPR": ["TPR-601", "TPR-602", "TPR-603", "TPR-604"], "CPF": ["CPF-651", "CPF-652"],
        }
        incident_days = defaultdict(set)
        for inc in self.incidents:
            if FM[inc["_mode"]]["defects"]:
                for k in range(-2, 2):
                    incident_days[inc["machine_id"]].add(inc["reported_date"] + timedelta(days=k))
        seq = defaultdict(int)
        for m in self.machines.values():
            pack_type = next((pt for pt, ty in PACK_MACHINE_TYPES.items() if ty == m["type"]), None)
            if not pack_type or not m["active_from"]:
                continue
            d = m["active_from"] + timedelta(days=self.rng.randint(0, 2))
            while d <= m["active_to"]:
                prod = self.rng.choice(prods[pack_type])
                short = prod[0].replace("PRD-", "").replace("-", "")
                seq[(short, d.year)] += 1
                bno = f"{short}-{d.strftime('%y')}{seq[(short, d.year)]:03d}"
                stages = [("Primary Packing" if pack_type != "Bottle" else "Filling", m["id"])]
                stages += [(s, mid) for s, mid in LINE_SECONDARY.get(m["line"], [])
                           if mid in self.machines and self.active(mid, d)]
                ud = max(self.start, d - timedelta(days=self.rng.randint(2, 8)))
                def pick(key):  # upstream machine of a stage, if the plant has one active
                    opts = [x for x in upstream[key] if x in self.machines and self.active(x, ud)]
                    return self.rng.choice(opts) if opts else None
                plan = {"Sachet": [], "Tablet": [("Compression", "TPR")], "Capsule": [("Capsule Filling", "CPF")]}
                for stage, key in plan.get(prod[2] if pack_type != "Sachet" else "Sachet", []):
                    mid_up = pick(key)
                    if mid_up:
                        stages.append((stage, mid_up))
                qty = {"Sachet": (40000, 120000), "Blister": (20000, 60000), "Bottle": (8000, 25000)}[pack_type]
                qty = self.rng.randint(*qty) // 100 * 100
                rej_rate = self.rng.uniform(0.003, 0.012)
                if d in incident_days[m["id"]]:
                    rej_rate = self.rng.uniform(0.03, 0.08)
                age = (self.ref - d).days
                status = "Under QA Review" if age <= 7 else ("Rejected" if self.rng.random() < 0.008 else "Released")
                self.batches.append(dict(batch_no=bno, product_code=prod[0], packing_date=d.isoformat(),
                                         packing_machine_id=m["id"], line_id=m["line"], quantity_packed=qty,
                                         quantity_rejected=int(qty * rej_rate), status=status, _d=d))
                for stage, mid in stages:
                    sd = d if stage in ("Primary Packing", "Filling") or mid in dict(LINE_SECONDARY.get(m["line"], [])).values() else ud
                    self.batch_equipment.append(dict(batch_no=bno, stage=stage, machine_id=mid, stage_date=sd.isoformat()))
                d += timedelta(days=self.rng.choice([1, 1, 2, 2, 2, 3]))
        self.batches.sort(key=lambda b: b["_d"])

    # ------------------------------------------------------------------ complaints
    def severity_for(self, defect: str) -> str:
        if defect in ("Foreign particle", "Wrong / missing leaflet"):
            return self.wchoice({"Critical": 60, "Major": 40})
        if defect in ("Incorrect sealing", "Package leakage", "Printing defect", "Empty pocket / missing tablet",
                      "Loose cap / induction seal failure", "Underweight pack"):
            return self.wchoice({"Major": 70, "Minor": 20, "Critical": 10})
        return self.wchoice({"Minor": 65, "Major": 35})

    def complaint(self, batch: dict, defect: str, machine: str | None, received: date, source: str | None = None) -> dict:
        source = source or self.wchoice(COMPLAINT_SOURCES)
        internal = source.startswith(("Internal", "Finished"))
        return dict(
            received_date=received, source=source,
            customer_location=None if internal else self.rng.choice(CITIES),
            product_code=batch["product_code"], batch_no=batch["batch_no"], associated_machine_id=machine,
            defect_category=defect, description=self.rng.choice(DEFECT_TEXT[defect]),
            severity=self.severity_for(defect), quantity_affected=self.rng.choice([1, 2, 3, 5, 10, 12, 24, 50, 100]),
            assigned_to=self.rng.choice(C.QA_STAFF))

    def close_complaint(self, c: dict, finding: str, rc_cat: str, linked: str | None = None, capa: str | None = None):
        age = (self.ref - c["received_date"]).days
        if age <= 30:
            c.update(investigation_status=self.wchoice({"Open": 40, "Under Investigation": 60}),
                     investigation_finding="Investigation in progress.", root_cause_category="Pending",
                     linked_incident_id=None, capa_ref=None, closed_date=None)
        else:
            c.update(investigation_status="Closed", investigation_finding=finding, root_cause_category=rc_cat,
                     linked_incident_id=linked, capa_ref=capa,
                     closed_date=min(self.ref, c["received_date"] + timedelta(days=self.rng.randint(7, 30))))

    def build_complaints(self):
        eq = defaultdict(list)  # machine -> [(stage_date, batch)]
        bmap = {b["batch_no"]: b for b in self.batches}
        stages_of = defaultdict(list)
        for be in self.batch_equipment:
            eq[be["machine_id"]].append((date.fromisoformat(be["stage_date"]), bmap[be["batch_no"]]))
            stages_of[be["batch_no"]].append(be["machine_id"])
        # (a) complaints correlated with equipment incidents
        for inc in self.incidents:
            m = self.machines[inc["machine_id"]]
            defects = [d for d in FM[inc["_mode"]]["defects"] if m["type"] in DEFECTS[d]]
            if not defects:
                continue
            p = 0.8 if m["id"] == "PKG-204" else 0.5
            if self.rng.random() > p:
                continue
            d0 = inc["reported_date"]
            cands = [b for sd, b in eq[m["id"]] if d0 - timedelta(days=6) <= sd <= d0 + timedelta(days=1)]
            if not cands:
                continue
            for b in self.rng.sample(cands, k=min(len(cands), self.rng.randint(1, 3))):
                defect = self.rng.choice(defects)
                source = self.wchoice(COMPLAINT_SOURCES)
                lag = self.rng.randint(1, 6) if source.startswith(("Internal", "Finished")) else self.rng.randint(25, 150)
                rec = b["_d"] + timedelta(days=lag)
                if rec > self.ref:
                    continue
                c = self.complaint(b, defect, m["id"], rec, source)
                if inc["status"] == "Closed" and inc["root_cause"] and self.rng.random() < 0.7:
                    self.close_complaint(
                        c, f"Batch record review, retained-sample testing and equipment history linked the defect to "
                           f"'{inc['title']}' on {m['id']} ({inc['incident_id']}) during packing of this batch. "
                           f"Documented equipment root cause: {inc['root_cause'].lower()}.",
                        "Equipment", inc["incident_id"], inc["_ca_ids"][0] if inc["_ca_ids"] else None)
                else:
                    self.close_complaint(
                        c, f"Defect confirmed on retained samples. Equipment contribution from {m['id']} suspected "
                           f"but not confirmed by the investigation. Trend monitoring initiated.", "Not confirmed")
                self.complaints.append(c)
        # (b) background complaints (mostly non-equipment)
        eligible = [b for b in self.batches if (self.ref - b["_d"]).days > 20]
        for _ in range(110):
            b = self.rng.choice(eligible)
            ms = stages_of[b["batch_no"]]
            options = [(d, mid) for d in DEFECTS for mid in ms if self.machines[mid]["type"] in DEFECTS[d]]
            defect, mid = self.rng.choice(options) if options else (self.rng.choice(list(DEFECTS)), None)
            rec = b["_d"] + timedelta(days=self.rng.randint(20, 200))
            if rec > self.ref:
                rec = self.ref - timedelta(days=self.rng.randint(0, 10))
            c = self.complaint(b, defect, mid, rec)
            r = self.rng.random()
            if r < 0.62:
                finding = self.rng.choice(NON_MACHINE_FINDINGS)
                cat = ("Transport/Handling" if "ransport" in finding or "andling" in finding else
                       "Storage" if "Storage" in finding else "Material" if "material" in finding else
                       "Customer" if "misuse" in finding else "Not confirmed")
                self.close_complaint(c, finding, cat)
            elif r < 0.85:
                self.close_complaint(c, "Retained samples and batch records reviewed; root cause could not be established. "
                                        "Complaint trended for recurrence.", "Not confirmed")
            else:
                self.close_complaint(c, f"Minor setting deviation identified on {mid or 'packing line'} during investigation; "
                                        f"corrected during line clearance. No equipment incident was raised.", "Process")
            self.complaints.append(c)
        self.complaints.sort(key=lambda c: c["received_date"])

    # ------------------------------------------------------------------ production (shift level)
    PRODUCTION_RATE = {"FFS": (60, "sachets"), "BLS": (110, "blister strips"), "CTN": (120, "cartons"),
                       "TPR": (4000, "tablets"), "CPF": (550, "capsules")}

    def build_production(self):
        """Shift-level output per machine, consistent with incidents (downtime, rejects), PM work orders
        (planned downtime), batches (product) and the PKG-204 scenario (falling speed, rising rejects)."""
        self.production = []
        inc_min = defaultdict(float)
        bad_days = set()
        for inc in self.incidents:
            inc_min[(inc["machine_id"], inc["reported_date"])] += inc["downtime_hours"] * 60
            if FM[inc["_mode"]]["defects"]:
                for k in range(-2, 2):
                    bad_days.add((inc["machine_id"], inc["reported_date"] + timedelta(days=k)))
        pm_min = defaultdict(float)
        for r in self.maint:
            if r["maintenance_type"] in ("Preventive", "Calibration"):
                pm_min[(r["machine_id"], date.fromisoformat(r["date"]))] += r["duration_hours"] * 60
        prod_of = {}
        for b in self.batches:
            prod_of[(b["packing_machine_id"], b["_d"])] = (b["product_code"], b["batch_no"])
        batch_product = {b["batch_no"]: b["product_code"] for b in self.batches}
        for be in self.batch_equipment:          # upstream machines make the product of the batch they processed
            if be["stage"] in ("Compression", "Capsule Filling"):
                key = (be["machine_id"], date.fromisoformat(be["stage_date"]))
                prod_of.setdefault(key, (batch_product[be["batch_no"]], be["batch_no"]))
        default_product = {"FFS": "PRD-ORS-21", "BLS": "PRD-PAR-500", "CTN": "PRD-PAR-500", "TPR": "PRD-PAR-500",
                           "CPF": "PRD-AMX-250"}
        run_id = 0
        for m in self.machines.values():
            if m["type"] not in self.PRODUCTION_RATE or not m["active_from"]:
                continue
            rate, unit = self.PRODUCTION_RATE[m["type"]]
            current = (default_product[m["type"]], None)
            d = m["active_from"]
            end = min(m["active_to"], self.ref - timedelta(days=1))
            while d <= end:
                if d.weekday() == 6:                          # no production on Sundays
                    d += timedelta(days=1)
                    continue
                if (m["id"], d) in prod_of:
                    pc, bno = prod_of[(m["id"], d)]
                    current = (pc or batch_product.get(bno, current[0]), bno)
                day_incident = inc_min.get((m["id"], d), 0.0)
                for shift in ("A", "B", "C"):
                    planned = 450
                    down = self.rng.uniform(5, 30) + day_incident / 3
                    if shift == "A":
                        down += pm_min.get((m["id"], d), 0.0)
                    down = min(planned, round(down))
                    run = planned - down
                    perf = self.rng.uniform(0.86, 0.97)
                    rej = self.rng.uniform(0.004, 0.012)
                    if day_incident:
                        perf *= 0.9
                    if (m["id"], d) in bad_days:
                        rej = self.rng.uniform(0.03, 0.07)
                    if m["id"] == "PKG-204":
                        days_left = (self.ref - d).days
                        if days_left <= 11:
                            perf *= 1 - 0.18 * (1 - days_left / 12)
                        if days_left <= 6:
                            rej = self.rng.uniform(0.03, 0.06)
                    produced = int(run * rate * perf)
                    rejected = int(produced * rej)
                    run_id += 1
                    self.production.append(dict(
                        run_id=run_id, prod_date=d.isoformat(), shift=shift, machine_id=m["id"],
                        product_code=current[0], batch_no=current[1], planned_minutes=planned,
                        downtime_minutes=down, run_minutes=run, ideal_rate_per_min=rate, units_produced=produced,
                        units_rejected=rejected, units_good=produced - rejected, unit=unit))
                d += timedelta(days=1)

    def assign_complaint_ids(self):
        for i, c in enumerate(self.complaints, 1):
            c["complaint_id"] = f"QC-{i:03d}"

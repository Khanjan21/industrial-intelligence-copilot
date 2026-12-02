"""Scripted demo scenario for PKG-204 (matches the use case in the project brief).

Guarantees in the generated data:
- INC-062  packaging quality problem linked to inconsistent machine temperature
- INC-087  excessive vibration associated with bearing wear (bearing replaced)
- INC-104  overheating caused by a lubrication-related issue
- A recent (~62 days ago) excessive-vibration incident with bearing replacement
- Last preventive maintenance exactly 18 days before the reference date
  (bearing inspected, lubrication performed, vibration level reviewed)
- Heater/thermocouple calibration overdue
- QC-021 / QC-037 / QC-044 complaints on PKG-204 batches
- Rising temperature / vibration / sealing-temperature instability in the last ~11 days
"""
from __future__ import annotations

from datetime import date, timedelta

from .records import Generator

MID = "PKG-204"
SEAL_RELEVANT = {"TC_DRIFT", "JAW_MISALIGN", "HEATER_FAIL", "PNEU_LEAK", "BRG_WEAR", "LUB_FAIL"}

SCRIPTED_INCIDENTS = [
    (62, "TC_DRIFT", dict(
        title="Packaging quality problems - inconsistent machine temperature",
        description="During the {shift} shift QA reported inconsistent seal quality on sachets from PKG-204 (some "
                    "over-sealed and brittle, some weak). HMI showed a stable 165 C sealing setpoint, but independent "
                    "probe readings varied between 152 C and 171 C across the shift.",
        symptoms=["temperature fluctuation", "incorrect sealing", "inconsistent performance"],
        severity="High", downtime=6.5,
        observation="Horizontal jaw thermocouple read 9 C lower than the reference probe; thermocouple cable insulation "
                    "damaged near the jaw pivot. Temperature loop calibration was 41 days overdue.",
        root_cause="Thermocouple calibration drift and damaged thermocouple cable causing inconsistent sealing temperature",
        cause_category="Sensor", root_cause_status="Confirmed",
        actions=[("Corrective", "Replaced horizontal jaw thermocouple (TC-K-150) and recalibrated the temperature controller loop"),
                 ("Corrective", "Rerouted thermocouple cable with flexible protective sleeve"),
                 ("Corrective", "Seal integrity (vacuum leak) test on first 200 sachets after repair - passed"),
                 ("Preventive", "Reduced temperature loop calibration interval from 180 to 90 days for all FFS machines")],
        parts=["TC-K-150"])),
    (87, "BRG_WEAR", dict(
        title="Excessive vibration - main drive bearing wear",
        description="Operator reported loud rumbling noise and excessive vibration from the PKG-204 main drive during "
                    "the {shift} shift. Vibration on the drive end bearing housing measured 7.4 mm/s (alert limit "
                    "4.5 mm/s). Bearing housing temperature 68 C.",
        symptoms=["vibration", "noise", "overheating"], severity="High", downtime=9.0,
        observation="Drive end bearing (6205-2RS) outer race spalled; radial play excessive. Grease dry and darkened. "
                    "Vibration spectrum showed bearing outer-race defect frequency (BPFO) peaks.",
        root_cause="Main drive bearing wear (end of service life, accelerated by inadequate grease replenishment)",
        cause_category="Mechanical", root_cause_status="Confirmed",
        actions=[("Corrective", "Replaced main drive end bearing (BRG-6205-2RS) and jaw coupling spider"),
                 ("Corrective", "Post-repair vibration check: 2.2 mm/s (good zone)"),
                 ("Preventive", "Added PKG-204 main drive to the monthly vibration monitoring route (SOP-MNT-005)")],
        parts=["BRG-6205-2RS", "CPL-JAW-L100", "GRS-EP2-FG"])),
    (104, "LUB_FAIL", dict(
        title="Machine overheating - lubrication-related issue",
        description="PKG-204 drive and cam area overheated during the {shift} shift; surface temperature reached 79 C "
                    "and a squealing noise was heard from the cam followers. Operator stopped the machine; overheating "
                    "alarm active.",
        symptoms=["overheating", "noise"], severity="Medium", downtime=4.5,
        observation="Grease lines to cam followers blocked with hardened grease; two lubrication points dry. The "
                    "previous monthly lubrication task had been deferred due to production priority.",
        root_cause="Insufficient lubrication - blocked grease lines and deferred lubrication PM",
        cause_category="Lubrication", root_cause_status="Confirmed",
        actions=[("Corrective", "Flushed and cleaned grease lines; relubricated all points with food-grade EP2 grease"),
                 ("Corrective", "Replaced two cam follower bearings showing scoring"),
                 ("Preventive", "Deferral of lubrication PM tasks now requires Maintenance Manager approval"),
                 ("Preventive", "Added lubrication point check to the shift start checklist")],
        parts=["GRS-EP2-FG", "BRG-6205-2RS"])),
]

RECENT_VIBRATION = ("BRG_WEAR", dict(
    title="Excessive vibration reported at main drive",
    description="Vibration on the PKG-204 main drive increased to 6.1 mm/s during the {shift} shift with an "
                "intermittent knocking noise. Sealing quality was not affected at the time.",
    symptoms=["vibration", "noise"], severity="Medium", downtime=5.0,
    observation="Drive end bearing showing early-stage wear; grease contaminated with fine powder.",
    root_cause="Bearing wear accelerated by powder contamination ingress", cause_category="Mechanical",
    root_cause_status="Probable",
    actions=[("Corrective", "Replaced main drive end bearing (BRG-6205-2RS) and re-greased"),
             ("Corrective", "Post-repair vibration check: 2.3 mm/s"),
             ("Preventive", "Evaluate improved labyrinth seal for drive end bearing housing")],
    parts=["BRG-6205-2RS", "GRS-EP2-FG"]))


def _fmt(g: Generator, forced: dict, shift: str) -> dict:
    from .records import SHIFT_NAME
    f = dict(forced)
    f["shift"] = shift
    f["description"] = forced["description"].format(shift=SHIFT_NAME[shift])
    return f


def add_incidents(g: Generator):
    m = g.machines[MID]
    for pos, mode, forced in SCRIPTED_INCIDENTS:
        shift = g.rng.choice(["A", "B", "C"])
        inc = g.make_incident(m, g.start, mode, _fmt(g, forced, shift))
        g.insert_at(g.incidents, pos, inc, "reported_date")
        inc["closed_date"] = min(g.ref, inc["reported_date"] + timedelta(days=g.rng.randint(2, 10)))
        inc["status"] = "Closed"
        inc["failure_code"] = mode
    mode, forced = RECENT_VIBRATION
    d = g.ref - timedelta(days=62)
    inc = g.make_incident(m, d, mode, _fmt(g, forced, "B"))
    inc["closed_date"] = d + timedelta(days=1)
    g.incidents.append(inc)
    g.incidents.sort(key=lambda x: x["reported_date"])  # stable: scripted ids preserved


def add_deferrals(g: Generator):
    for inc in g.incidents:
        if inc["machine_id"] == MID and inc["title"].startswith("Machine overheating - lubrication"):
            d = inc["reported_date"]
            g.deferrals[MID].append((d - timedelta(days=40), d, ("lubrication",),
                                     "Not performed - deferred due to production priority"))
    g.deferrals[MID].append((g.ref - timedelta(days=124), g.ref + timedelta(days=1), ("calibration",),
                             "Not performed - deferred, calibration technician unavailable"))


def add_last_pm(g: Generator):
    d = g.ref - timedelta(days=18)
    acts = [
        ("Sealing jaw inspection and cleaning", "Cleaned; PTFE tape replaced. Minor powder build-up on jaw face."),
        ("Main drive bearing inspection and lubrication", "Bearing inspected - slight noise at drive end; lubricated. Monitor."),
        ("Lubrication of cam followers and guide rods", "Performed as per lubrication chart"),
        ("Vibration level review at main drive",
         "Vibration 4.1 mm/s - within acceptable zone but above post-repair baseline of 2.3 mm/s; monitor"),
        ("Pneumatic system leak check and FRL service", "Checked - OK"),
        ("Heater and thermocouple calibration", "Not performed - deferred, calibration technician unavailable"),
    ]
    parts = [("PTFE-TAPE-25", 1, "PTFE tape worn - replaced during PM"),
             ("GRS-EP2-FG", 2, "Consumable - scheduled lubrication")]
    g.add_maint(dict(
        machine_id=MID, date=d, maintenance_type="Preventive", technician_id="T-012", duration_hours=3.5,
        summary="Scheduled preventive maintenance - 6 task(s)",
        observations="Bearing noise and elevated vibration noted at drive end; vibration re-check recommended within "
                     "2 weeks. Heater/thermocouple calibration remains overdue.",
        status="Partially Completed", next_due_date=d + timedelta(days=30), linked_incident_id=None), acts, parts)


def adjust_batches(g: Generator):
    for b in g.batches:
        if b["packing_machine_id"] == MID and (g.ref - b["_d"]).days <= 6:
            b["quantity_rejected"] = int(b["quantity_packed"] * g.rng.uniform(0.03, 0.06))


def _pkg_batches(g: Generator):
    return [b for b in g.batches if b["packing_machine_id"] == MID]


def _link_incident(g: Generator, batch: dict):
    for inc in g.incidents:
        if inc["machine_id"] == MID and inc["_mode"] in SEAL_RELEVANT and inc["status"] == "Closed":
            # batch packed while the problem was developing (up to 6 days before it was reported)
            if batch["_d"] - timedelta(days=1) <= inc["reported_date"] <= batch["_d"] + timedelta(days=6):
                return inc
    return None


SCRIPTED_COMPLAINTS = [
    (21, "Incorrect sealing", "Pharmacist reported multiple sachets with open side seal; powder spilled inside the carton."),
    (37, "Package leakage", "Distributor reported powder leakage from sachets; product caked inside several sachets due to moisture ingress."),
    (44, "Damaged packaging", "Packaging defect: sachets deformed with wrinkled and partially open horizontal seals."),
]


def add_complaints(g: Generator):
    batches = _pkg_batches(g)
    inc62 = next(i for i in g.incidents if i["incident_id"] == "INC-062")
    used = set()
    for pos, defect, text in SCRIPTED_COMPLAINTS:
        c = dict(received_date=None)
        g.insert_at(g.complaints, pos, c, "received_date")
        rec = c["received_date"]
        near62 = [b for b in batches if inc62["reported_date"] - timedelta(days=6) <= b["_d"] <= inc62["reported_date"]
                  and b["_d"] + timedelta(days=20) <= rec and b["batch_no"] not in used]
        earlier = [b for b in batches if b["_d"] + timedelta(days=20) <= rec and b["batch_no"] not in used] or batches[:5]
        batch = near62[-1] if near62 else earlier[-1]
        used.add(batch["batch_no"])
        c.update(g.complaint(batch, defect, MID, rec, "Pharmacist" if pos == 21 else "Distributor"))
        c["description"] = text
        c["severity"] = "Major"
        inc = _link_incident(g, batch)
        if inc:
            g.close_complaint(c, f"Retained-sample seal strength and leak tests failed. Batch packed on {MID} during the "
                                 f"period of '{inc['title']}' ({inc['incident_id']}). Documented equipment root cause: "
                                 f"{inc['root_cause'].lower()}.", "Equipment", inc["incident_id"], inc["_ca_ids"][0])
        else:
            g.close_complaint(c, f"Retained samples showed weak horizontal seals. Batch packed on {MID}. Equipment "
                                 f"contribution (sealing temperature / jaw condition) suspected but not confirmed; "
                                 f"trend monitoring initiated.", "Not confirmed")
    recent = sorted(batches, key=lambda b: b["_d"])[-3:]
    for days_ago, src, defect, text, b in [
        (4, "Finished Goods Inspection", "Damaged packaging", "Wrinkled horizontal seals observed on sachets during finished goods inspection.", recent[0]),
        (1, "Internal QA (IPQC)", "Incorrect sealing", "IPQC leak test failure: 7 of 50 sachets failed vacuum leak test; weak horizontal seals observed.", recent[-1]),
    ]:
        c = g.complaint(b, defect, MID, g.ref - timedelta(days=days_ago), src)
        c["description"] = text
        c["severity"] = "Major"
        c.update(investigation_status="Under Investigation", investigation_finding="Investigation in progress.",
                 root_cause_category="Pending", linked_incident_id=None, capa_ref=None, closed_date=None)
        g.complaints.append(c)
    g.complaints.sort(key=lambda c: c["received_date"])

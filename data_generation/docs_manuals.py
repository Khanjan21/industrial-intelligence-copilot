"""OEM-style operation & maintenance manuals, generated per machine type from the
catalog + failure-mode library, with hand-written extra sections for key types."""
from __future__ import annotations

from . import catalog as C
from .docs_operation import operation_section
from .failure_modes import FAILURE_MODES as FM

SPECS = {
    "FFS": [("Output", "Up to 70 sachets/min (product dependent)"), ("Sachet size range", "W 50-120 mm x L 60-180 mm"),
            ("Sealing type", "Heat seal - 3-side / centre seal, serrated jaws"), ("Horizontal jaw heaters", "2 x 250 W cartridge heaters per jaw"),
            ("Temperature control", "PID, Type-K thermocouple, range 80-220 C"), ("Main drive", "2.2 kW AC motor with VFD, HTD-8M timing belt"),
            ("Main drive bearings", "6205-2RS deep groove ball bearings"), ("Air requirement", "6 bar, 150 NL/min, dry and oil-free"),
            ("Power supply", "415 V, 3 phase, 50 Hz, 5.5 kW"), ("Packaging material", "Laminates PET/Al/PE, paper/PE; 60-120 microns")],
    "BLS": [("Output", "Up to 120 blisters/min"), ("Forming", "Flat plate forming with pre-heating"),
            ("Sealing", "Heated sealing roller, 1 kW, 150-220 C"), ("Indexing", "Servo indexing with gearbox"),
            ("Power supply", "415 V, 3 phase, 50 Hz, 12 kW"), ("Air requirement", "6 bar, 300 NL/min")],
    "CTN": [("Output", "Up to 150 cartons/min"), ("Carton size", "W 20-90, H 15-80, L 50-180 mm"),
            ("Drive", "Main motor 1.5 kW with VFD"), ("Leaflet feeder", "Rotary pick-up with folding unit")],
    "LBL": [("Output", "Up to 100 bottles/min"), ("Label applicator", "Stepper driven, peel plate dispensing"),
            ("Label sensor", "Fork-type gap sensor"), ("Accuracy", "+/- 1 mm")],
    "CKW": [("Weighing range", "5 - 6000 g"), ("Accuracy", "+/- 0.2 g (static)"), ("Throughput", "Up to 120 packs/min"),
            ("Load cell", "6 kg strain gauge load cell")],
    "IND": [("Output", "Up to 80 bottles/min"), ("Cap size", "20 - 70 mm"), ("Power", "2 kW induction generator"),
            ("Cooling", "Closed loop water cooling with fan radiator")],
    "FIL": [("Output", "Up to 90 bottles/min"), ("Fill range", "30 - 250 mL"), ("Accuracy", "+/- 1%"),
            ("Pumps", "6 volumetric piston pumps")],
    "TPR": [("Stations", "45 (D tooling)"), ("Max output", "270,000 tablets/h"), ("Max compression force", "100 kN"),
            ("Main motor", "11 kW with VFD"), ("Turret bearings", "NU210 cylindrical roller")],
    "CPF": [("Output", "Up to 36,000 capsules/h"), ("Capsule sizes", "00 to 4"), ("Dosing", "Dosing disc with tamping pins"),
            ("Vacuum", "Liquid ring pump, 0.6 bar")],
    "GRN": [("Working capacity", "600 L gross"), ("Impeller motor", "37 kW, 2 speed"), ("Chopper motor", "7.5 kW"),
            ("Shaft seal", "45 mm mechanical seal with air purge")],
    "FBD": [("Capacity", "120 kg per batch"), ("Inlet air heater", "15 kW electric heater bank"),
            ("Max inlet temperature", "90 C"), ("Filter", "Polyester finger bags with shaking")],
    "CTG": [("Pan capacity", "150 kg"), ("Spray system", "3 guns, 1.2 mm nozzles, peristaltic pump"),
            ("Inlet air", "Max 80 C"), ("Pan drive", "5.5 kW geared motor")],
    "BLD": [("Bin capacity", "1000 L"), ("Rotation", "6 - 15 rpm"), ("Drive", "Geared motor with chain drive")],
    "CNV": [("Belt width", "300 mm"), ("Speed", "5 - 30 m/min"), ("Drive", "0.37 kW gear motor")],
    "CMP": [("Free air delivery", "12 m3/min at 7.5 bar"), ("Motor", "75 kW"), ("Type", "Oil-free rotary screw, air cooled")],
    "AHU": [("Air flow", "20,000 CMH"), ("Filtration", "G4 pre-filter, F9 fine filter, terminal HEPA"),
            ("Blower drive", "V-belt with VFD")],
    "CHL": [("Cooling capacity", "120 kW"), ("Refrigerant", "R407C"), ("Chilled water", "7 C supply / 12 C return")],
}

COMPONENT_PROCEDURES = {
    "Main drive bearing": [
        "Isolate the machine as per SOP-MNT-006 (LOTO) and allow bearing housings to cool below 40 C.",
        "Clean the bearing housing exterior and check for grease leakage, discoloration or debris.",
        "With the machine running (before isolation), listen with a mechanic's stethoscope for grinding, knocking or irregular noise.",
        "Measure bearing housing temperature with an IR thermometer. Normal: below 60 C. Investigate above 60 C; stop above 70 C.",
        "Measure vibration velocity (mm/s RMS) at the bearing housing in horizontal, vertical and axial directions (see Condition Monitoring Limits).",
        "Check radial play by hand after isolation; any perceptible play requires bearing replacement.",
        "Inspect purged grease: dark, dry or metallic grease indicates bearing distress.",
        "Record all readings in the PM checklist and compare with previous trend. Replace bearings as per SOP-MNT-004.",
    ],
    "Lubrication system": [
        "Use only food-grade (NSF H1) EP2 grease (part GRS-EP2-FG) unless specified otherwise in the lubrication chart.",
        "Clean each grease nipple before applying the grease gun to avoid contamination.",
        "Apply the specified number of shots; do not over-grease sealed housings.",
        "If a nipple does not accept grease, do not force it. Remove and clean the nipple and grease line, then relubricate.",
        "Check automatic lubricator cartridges for level and replace when below 20%.",
        "Record lubrication in the PM checklist. Deferral of any lubrication task requires Maintenance Manager approval (SOP-MNT-003).",
    ],
    "Sealing heater": [
        "Isolate electrical supply and allow jaws to cool below 50 C before handling heaters.",
        "Measure heater resistance with a multimeter and compare with the nameplate value (250 W cartridge: approx. 211 ohm at 230 V, +/- 10%).",
        "Inspect heater terminals and wiring for looseness, discoloration or insulation damage.",
        "Measure heater current during operation with a clamp meter; deviation of more than 15% from nominal indicates heater degradation.",
        "Replace heater cartridges in pairs on the same jaw to maintain uniform temperature across the jaw width.",
        "After replacement, verify temperature profile across the jaw using a calibrated contact probe (SOP-MNT-007).",
    ],
    "Temperature sensor": [
        "Compare the controller reading with a calibrated reference contact probe at the operating setpoint.",
        "Acceptance: deviation within +/- 2 C. If outside, recalibrate the loop or replace the thermocouple (part TC-K-150).",
        "Inspect thermocouple cable along the jaw movement path for chafing or insulation damage.",
        "Ensure thermocouple tip is fully inserted and secured in the jaw pocket.",
        "Calibrate temperature loops at the interval defined in SOP-MNT-007 (90 days for sealing loops).",
    ],
    "Sealing jaws": [
        "Isolate the machine and allow jaws to cool. Wear heat resistant gloves.",
        "Clean jaw faces with a brass brush and lint-free cloth moistened with IPA. Never use steel tools on serrations.",
        "Inspect serrations for wear, burrs or product build-up. Check PTFE tape condition; replace if torn or burnt.",
        "Check jaw parallelism with a feeler gauge: maximum gap variation 0.05 mm across jaw length.",
        "Check jaw closing pressure at the regulator (typical 4.0 - 5.0 bar). Adjust as per product setting sheet.",
        "Perform a seal integrity test (SOP-PRD-021) after any jaw adjustment or replacement.",
    ],
    "Drive belt": [
        "Isolate the machine and remove the belt guard.",
        "Inspect the belt for cracks, missing teeth, glazing or fraying.",
        "Check belt tension with a tension meter as per the specification table; adjust using the motor base screws.",
        "Check pulley alignment with a straight edge or laser alignment tool.",
        "Replace belts showing visible damage. Refit the guard before removing LOTO.",
    ],
    "Main motor": [
        "Check motor body temperature (normal below 70 C at rated load) and current against nameplate.",
        "Clean cooling fins and fan cover; ensure free air flow.",
        "Check terminal box connections for tightness and signs of overheating.",
        "Measure insulation resistance annually (minimum 100 Mohm at 500 V DC).",
        "Investigate mechanical binding in the driven train if current exceeds 110% of rated value.",
    ],
    "Cooling system": [
        "Verify panel cooling fan operation and clean / replace filter mats.",
        "Check cooling water flow and inlet temperature where applicable.",
        "Clean strainers and radiator fins.",
        "Verify panel temperature is below 40 C during operation.",
    ],
    "Pneumatic system": [
        "Check supply pressure at the FRL unit (6 bar nominal); drain the filter bowl.",
        "Listen for leaks or use an ultrasonic leak detector along tubing and fittings.",
        "Check cylinder speed and cushioning; inspect solenoid valves for sticking.",
        "Replace damaged tubing and push-fit connectors.",
    ],
    "Film / foil feed": [
        "Clean the registration sensor lens and re-teach the sensor on the current material.",
        "Check film unwind brake and dancer arm tension.",
        "Verify film tracking is centred on the forming collar.",
        "Run test packs and verify print registration within +/- 1 mm.",
    ],
    "Sensors": [
        "Check sensor mounting bracket and sensing distance against the setting sheet.",
        "Verify sensor LED indication with a test object.",
        "Inspect cable and connector for damage.",
        "Replace faulty sensors with the same type and re-verify function.",
    ],
    "Feeder": [
        "Clean the feed track and remove dust and broken product.",
        "Check feeder brush wear and replace if bristles are shortened or deformed.",
        "Verify feed guide settings against the changeover parts setting sheet.",
    ],
    "Gearbox": [
        "Check oil level at the sight glass with the machine stopped.",
        "Inspect for oil leakage at shaft seals and gaskets.",
        "Listen for abnormal whining or knocking noise during operation.",
        "Change oil (ISO VG 320) at the interval in the lubrication chart.",
    ],
    "Punches and dies": [
        "Remove and clean tooling after each campaign.",
        "Inspect punch tips under magnification for wear, pitting and chipping.",
        "Measure punch working length; variation must be within 0.05 mm across the set.",
        "Record tooling inspection in the punch usage log (WI-TPR-001).",
    ],
    "Filters": [
        "Record differential pressure across filters.",
        "Replace or clean filters when differential pressure reaches the change limit.",
        "Inspect filters for tears and proper seating.",
    ],
    "Seals and gaskets": [
        "Inspect mechanical seals and gaskets for leakage or wear.",
        "Replace O-rings showing hardening, cracking or compression set.",
        "Use only approved seal materials (food grade / Viton).",
    ],
    "Nozzles": [
        "Clean nozzles at the end of each batch.",
        "Inspect nozzle tips for damage and blockage.",
        "Verify spray pattern / fill volume after cleaning.",
    ],
    "Label applicator": [
        "Clean the peel plate and wipe-down roller.",
        "Teach the label gap sensor on each new label roll.",
        "Check label placement accuracy on test bottles.",
    ],
    "Load cell": [
        "Zero and span calibrate using certified test weights.",
        "Check for external vibration sources affecting weighing.",
        "Verify reject function with under- and over-weight test packs.",
    ],
    "Refrigeration circuit": [
        "Check suction and discharge pressures against the operating chart.",
        "Perform leak test on joints when pressure is low.",
        "Clean condenser coils.",
    ],
    "Shaft coupling": [
        "Check shaft alignment with a laser alignment tool after any motor or gearbox removal.",
        "Acceptance: parallel offset below 0.05 mm, angularity below 0.05 mm/100 mm.",
        "Inspect coupling spider for wear or cracking; replace if damaged.",
    ],
    "Control system": [
        "Check PLC status LEDs and HMI alarm log.",
        "Verify communication cable connections.",
        "Take a program backup before replacing modules.",
    ],
    "Drive (VFD)": [
        "Check VFD fault history.",
        "Clean heat sink and verify cooling fan.",
        "Verify parameter set against the approved parameter list.",
    ],
    "Changeover / setup": [
        "Follow the product setting sheet and SOP-PRD-020 for changeover.",
        "Verify recipe parameters on the HMI against the approved recipe.",
    ],
    "Packaging material": [
        "Verify packaging material lot is QA released.",
        "Check material specification (thickness, sealant layer) against the approved specification.",
    ],
}

LUBRICATION = {
    "FFS": [("Main drive bearings (DE/NDE)", "EP2 food-grade grease (GRS-EP2-FG)", "2 shots (~3 g)", "30 days"),
            ("Cam followers (jaw mechanism)", "EP2 food-grade grease", "1 shot each", "30 days"),
            ("Jaw guide rods", "Food-grade light oil (H1)", "Thin film", "Weekly"),
            ("Pull-down belt rollers", "EP2 food-grade grease", "1 shot", "60 days"),
            ("Gearbox (if fitted)", "ISO VG 320 gear oil", "Check level", "90 days")],
    "default": [("Motor / drive bearings", "EP2 food-grade grease (GRS-EP2-FG)", "2 shots", "As per PM schedule"),
                ("Chains and sprockets", "Food-grade chain oil", "Thin film", "30 days"),
                ("Gearbox", "ISO VG 320 gear oil (GBX-OIL-320)", "Check level / change at 4000 h", "60-90 days")],
}

EXTRA_SECTIONS = {
    "FFS": [
        dict(heading="5A. Sealing System", blocks=[
            ("p", "Seal quality depends on three parameters: temperature, dwell time and jaw pressure. All three must be "
                  "set as per the approved product setting sheet. The sealing temperature displayed on the HMI is the "
                  "controller reading from the jaw thermocouple; it must be periodically verified with a calibrated probe."),
            ("table", [["Product (sachet)", "Horizontal jaw temp", "Vertical jaw temp", "Dwell / Pressure"],
                       ["ORS 21 g", "165 +/- 5 C", "160 +/- 5 C", "0.35 s / 4.5 bar"],
                       ["ORS 4.2 g (Paediatric)", "160 +/- 5 C", "155 +/- 5 C", "0.30 s / 4.2 bar"],
                       ["Paracetamol granules", "170 +/- 5 C", "165 +/- 5 C", "0.35 s / 4.5 bar"],
                       ["Electrolyte powder 50 g", "175 +/- 5 C", "170 +/- 5 C", "0.40 s / 5.0 bar"],
                       ["Effervescent powders", "168 +/- 5 C", "162 +/- 5 C", "0.35 s / 4.5 bar"]]),
            ("warning", "Jaw surfaces operate above 150 C. Never touch jaws during operation or within 20 minutes of switching off heaters."),
            ("h2", "5A.1 Effect of temperature deviation"),
            ("bullets", ["Temperature too low: weak seals, channel leaks, seal peeling, failure in vacuum leak test.",
                         "Temperature too high: brittle or burnt seals, laminate shrinkage, wrinkled seals, pin-holes.",
                         "Fluctuating temperature: inconsistent seal strength between consecutive sachets; typically caused by thermocouple drift, damaged thermocouple cable or failing heater."]),
            ("h2", "5A.2 Mechanical factors affecting seal quality"),
            ("bullets", ["Excessive vibration of the main drive can cause jaw bounce and uneven seal pressure.",
                         "Worn bearings or insufficient lubrication in the jaw mechanism increase friction and can cause localised overheating and timing variation.",
                         "Jaw misalignment or worn serrations produce incomplete seal patterns on one side.",
                         "Low or fluctuating air pressure gives inconsistent jaw closing force."]),
        ]),
        dict(heading="5B. Overheating - Guidance", blocks=[
            ("p", "Machine overheating may present as high surface temperature on the drive/cam area, motor over-temperature, "
                  "panel over-temperature or sealing temperature above setpoint. Identify which area is overheating before acting."),
            ("table", [["Overheating area", "Typical causes", "Checks"],
                       ["Drive / cam area", "Insufficient lubrication, blocked grease lines, worn cam followers or bearings",
                        "Check lubrication records and grease points; check bearing temperature and vibration"],
                       ["Main motor", "Mechanical binding, blocked cooling, overload", "Measure motor current; clean cooling fins"],
                       ["Electrical panel", "Cooling fan failure, blocked filter mat", "Verify fan; clean filter"],
                       ["Sealing jaws (above setpoint)", "Thermocouple drift, controller fault", "Verify with reference probe (SOP-MNT-007)"]]),
            ("note", "Stop the machine if any bearing housing exceeds 70 C or the drive area exceeds 75 C, and inform the maintenance engineer."),
        ]),
    ],
    "TPR": [
        dict(heading="5A. Tooling Management", blocks=[
            ("p", "Punch and die condition directly affects tablet weight, hardness and appearance. Maintain a punch usage log and inspect tooling at every campaign end (WI-TPR-001)."),
            ("bullets", ["Replace punches with tip wear above 0.1 mm or visible pitting.",
                         "Polish punch tips only with approved polishing compounds.",
                         "Store tooling oiled in dedicated cabinets."]),
        ])
    ],
    "BLS": [
        dict(heading="5A. Sealing Station", blocks=[
            ("p", "Sealing roller temperature is typically 180-200 C for Alu-PVC and 200-220 C for Alu-Alu. Verify sealing temperature with a calibrated probe at each batch start and perform leak test per SOP-PRD-021."),
            ("warning", "Sealing roller and forming plates are hot surfaces. Use heat resistant gloves."),
        ])
    ],
}


_IMPERATIVE = {"Replaced": "Replace", "Cleaned": "Clean", "Performed": "Perform", "Realigned": "Realign",
               "Tightened": "Tighten", "Rerouted": "Reroute", "Freed": "Free", "Rewound": "Rewind",
               "Recalibrated": "Recalibrate", "Laser-aligned": "Laser-align", "Quarantined": "Quarantine",
               "Serviced": "Service", "Drained": "Drain", "Secured": "Secure", "Readjusted": "Readjust",
               "Repaired": "Repair", "Added": "Add", "Flushed": "Flush", "Installed": "Install",
               "Reviewed": "Review", "Checked": "Check", "Tightened and": "Tighten and"}


def imperative(text: str) -> str:
    parts = []
    for clause in text.split("; "):
        first, _, rest = clause.partition(" ")
        parts.append(f"{_IMPERATIVE.get(first, first)} {rest}".strip())
    out = "; ".join(parts)
    for a, b in _INNER.items():
        out = out.replace(a, b)
    return out


_INNER = {"re-taught": "re-teach", "re-greased": "re-grease", "relubricated": "relubricate",
          "and lubricated": "and lubricate", "and recalibrated": "and recalibrate", "and verified": "and verify",
          "and adjusted": "and adjust", "and cleaned": "and clean", "and replaced": "and replace",
          "and topped up": "and top up", "and recharged": "and recharge", "and drained": "and drain",
          "and refilled": "and refill", "Drained": "Drain", "/ replaced": "/ replace", "/ replaced motor": "/ replace motor"}


def _alarms(modes: list[str]) -> list[list[str]]:
    rows, code = [["Alarm code", "Message", "Operator / maintenance action"]], 100
    for m in modes:
        f = FM[m]
        code += 1
        rows.append([f"A{code}", f"{f['component']} fault - {f['symptoms'][0]}",
                     f"Stop machine and inform maintenance. Typical action after diagnosis: {imperative(f['actions'][0][1]).lower()}."])
    return rows


def manual_docs() -> list[tuple[dict, list[dict]]]:
    out = []
    machines_by_type: dict[str, list[str]] = {}
    for mid, mtype, *_ in C.MACHINES:
        machines_by_type.setdefault(mtype, []).append(mid)
    for code, t in C.MACHINE_TYPES.items():
        if code not in machines_by_type:  # manuals only for equipment the plant has
            continue
        modes = list(t["failure_modes"].keys())
        b = t["baseline"]
        meta = dict(doc_id=t["manual"], doc_type="Equipment Manual",
                    title=f"Operation and Maintenance Manual - {t['manufacturer']} {t['model']} {t['name']}",
                    version="Rev. 4" if code in ("FFS", "BLS", "TPR") else "Rev. 2",
                    owner=f"{t['manufacturer']} (OEM) / Engineering",
                    applicable=f"{t['model']} - " + ", ".join(machines_by_type.get(code, [])),
                    prepared=f"{t['manufacturer']} Technical Documentation", approved=f"Engineering Head, {C.COMPANY[1]} (site adoption)")
        component_set = list(dict.fromkeys(FM[m]["component"] for m in modes))
        alert_v, danger_v = 4.5, 7.1
        secs = [
            dict(heading="1. Introduction and Scope", blocks=[
                ("p", f"This manual covers operation and maintenance of the {t['manufacturer']} {t['model']} {t['name'].lower()}. "
                      f"It applies to the following site equipment: {', '.join(machines_by_type.get(code, []))}."),
                ("p", f"Adopted for use at {C.COMPANY[1]}. {C.COMPANY[1]} site SOPs take precedence over this manual "
                      "where they are more stringent. All maintenance must be "
                      "performed by trained and authorised personnel following approved procedures."),
            ]),
            dict(heading="2. Safety Instructions", blocks=[
                ("bullets", ["Apply lockout/tagout (SOP-MNT-006) before any maintenance, cleaning or jam clearing inside guards.",
                             "Never bypass safety interlocks or operate the machine with guards removed.",
                             "Wear safety shoes, safety glasses and, where specified, heat resistant gloves and hearing protection.",
                             "Release stored pneumatic pressure and allow heated parts to cool before work.",
                             "Use only original or approved spare parts.",
                             "Report any abnormal noise, vibration, smell or temperature to the maintenance engineer immediately."]),
                ("warning", "Pinch, crush and shear hazards exist at all moving assemblies. Keep hands clear while the machine is energised."),
            ]),
            dict(heading="3. Technical Specifications", blocks=[("table", [["Parameter", "Specification"]] + [list(r) for r in SPECS[code]])]),
            dict(heading="4. Main Assemblies", blocks=[("bullets", component_set)]),
            operation_section(code),
        ]
        secs += EXTRA_SECTIONS.get(code, [])
        secs += [
            dict(heading="6. Preventive Maintenance Schedule", blocks=[
                ("table", [["Task", "Frequency", "Reference procedure"]] +
                 [[task, f"Every {f} days", doc] for task, f, doc in t["pm_tasks"]]),
                ("note", "Frequencies are maximum intervals. Increase frequency for high-utilisation equipment or when condition monitoring indicates deterioration."),
            ]),
            dict(heading="7. Lubrication Chart", blocks=[
                ("table", [["Lubrication point", "Lubricant", "Quantity", "Frequency"]] +
                 [list(r) for r in LUBRICATION.get(code, LUBRICATION["default"])]),
            ]),
            dict(heading="8. Condition Monitoring Limits", blocks=[
                ("table", [["Parameter", "Normal", "Alert (plan maintenance)", "Danger (stop machine)"],
                           ["Vibration velocity (mm/s RMS)", "below 2.8", f"{alert_v} - {danger_v}", f"above {danger_v}"],
                           ["Bearing housing temperature", "below 60 C", "60 - 70 C", "above 70 C"],
                           ["Machine surface temperature (drive area)", f"below {b['temp'] + 10} C", f"{b['temp'] + 10} - {b['temp'] + 25} C", f"above {b['temp'] + 25} C"]] +
                 ([["Sealing temperature deviation from setpoint", "+/- 3 C", "+/- 3 to 5 C", "beyond +/- 5 C (stop and investigate)"]] if b["seal"] else [])),
                ("p", "Vibration between 2.8 and 4.5 mm/s is acceptable for continued operation but should be trended. A rising trend "
                      "of more than 25% between consecutive readings warrants investigation even within acceptable limits."),
            ]),
            dict(heading="9. Troubleshooting Guide", blocks=[
                ("table", [["Symptom", "Possible cause", "Check / action"]] +
                 [[", ".join(FM[m]["symptoms"]).capitalize(),
                   "; ".join(c for c, _ in FM[m]["causes"] if c),
                   "; ".join(imperative(a[1]) for a in FM[m]["actions"] if a[0] == "Corrective")] for m in modes]),
                ("note", "This guide lists possible causes only. Confirm the actual cause by inspection and measurement before replacing parts."),
            ]),
            dict(heading="10. Component Inspection Procedures", blocks=sum(
                [[("h2", f"10.{i} {comp}"), ("steps", COMPONENT_PROCEDURES[comp])]
                 for i, comp in enumerate(component_set, 1) if comp in COMPONENT_PROCEDURES], [])),
            dict(heading="11. Recommended Spare Parts", blocks=[
                ("table", [["Part number", "Description", "Category"]] +
                 [[p[0], p[1], p[2]] for p in C.PARTS if code in p[3].split(",")]),
            ]),
            dict(heading="12. Alarm List", blocks=[("table", _alarms(modes))]),
        ]
        out.append((meta, secs))
    return out

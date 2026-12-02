"""Static master data: plants, lines, machine types, machines, parts, products, people."""

from .config import COMPANY_NAME

# The customer company (B2B: one installation per customer)
COMPANY = ("XYZ", COMPANY_NAME, "Pharmaceutical manufacturing - oral solids and sachets", "Hyderabad, Telangana, India")

PLANTS = [
    ("PLT-HYD", "Hyderabad Oral Solids Plant", "Genome Valley, Hyderabad, Telangana"),
    ("PLT-VZG", "Visakhapatnam Liquids & Packaging Plant", "Pharma City, Visakhapatnam, Andhra Pradesh"),
]

# line_id, plant_id, name, area
LINES = [
    ("L-CMP-01", "PLT-HYD", "Compression Hall A", "Manufacturing"),
    ("L-CAP-01", "PLT-HYD", "Capsule Filling Room", "Manufacturing"),
    ("L-BLS-01", "PLT-HYD", "Blister Packing Line 1", "Packaging"),
    ("L-UTL-01", "PLT-HYD", "Utilities Block", "Utilities"),
    ("L-PKG-01", "PLT-VZG", "Sachet Packaging Line 1", "Packaging"),
    ("L-PKG-02", "PLT-VZG", "Sachet Packaging Line 2", "Packaging"),
]

# Machine types. pm_tasks: (task, frequency_days, procedure_doc_id)
# failure_modes: {mode_code: relative weight}
# baseline: typical condition-monitoring values
MACHINE_TYPES = {
    "FFS": dict(
        name="Vertical Form-Fill-Seal Sachet Packaging Machine", category="Packaging",
        manufacturer="SealPro Packaging Systems", model="VFFS-200", manual="MAN-FFS-200",
        pm_tasks=[
            ("Sealing jaw inspection and cleaning", 30, "WI-FFS-001"),
            ("Main drive bearing inspection and lubrication", 30, "SOP-MNT-004"),
            ("Lubrication of cam followers and guide rods", 30, "SOP-MNT-003"),
            ("Vibration level review at main drive", 30, "SOP-MNT-005"),
            ("Pneumatic system leak check and FRL service", 60, "MAN-FFS-200"),
            ("Drive belt tension and wear check", 60, "MAN-FFS-200"),
            ("Heater and thermocouple calibration", 90, "SOP-MNT-007"),
            ("Film registration sensor verification", 90, "WI-FFS-002"),
        ],
        failure_modes={"BRG_WEAR": 14, "LUB_FAIL": 10, "HEATER_FAIL": 10, "TC_DRIFT": 10,
                       "JAW_MISALIGN": 12, "BELT_WEAR": 6, "MOTOR_OVERLOAD": 6, "PNEU_LEAK": 8,
                       "FILM_TRACK": 9, "SENSOR_FAULT": 5, "PLC_FAULT": 3, "OPERATOR_SETUP": 5,
                       "MATERIAL_ISSUE": 5, "SHAFT_MISALIGN": 4, "COOLING_FAN": 3},
        baseline=dict(temp=48, vib=2.1, seal=165, speed=60),
    ),
    "BLS": dict(
        name="Blister Packing Machine (Alu-PVC / Alu-Alu)", category="Packaging",
        manufacturer="Formix Pharma Machines", model="BX-120", manual="MAN-BLS-100",
        pm_tasks=[
            ("Forming and sealing station inspection", 30, "WI-BLS-001"),
            ("Sealing roller temperature verification", 30, "SOP-MNT-007"),
            ("Indexing gearbox oil level check", 30, "SOP-MNT-003"),
            ("Bearing inspection and lubrication", 45, "SOP-MNT-004"),
            ("Feeder track and brush inspection", 30, "MAN-BLS-100"),
            ("Vibration level review", 90, "SOP-MNT-005"),
            ("Heater and thermocouple calibration", 90, "SOP-MNT-007"),
        ],
        failure_modes={"HEATER_FAIL": 10, "TC_DRIFT": 8, "JAW_MISALIGN": 8, "FEEDER_JAM": 12,
                       "SENSOR_FAULT": 8, "FILM_TRACK": 8, "GEARBOX": 6, "BRG_WEAR": 6,
                       "PNEU_LEAK": 6, "MOTOR_OVERLOAD": 4, "MATERIAL_ISSUE": 6, "OPERATOR_SETUP": 6,
                       "PLC_FAULT": 3, "COOLING_FAN": 2},
        baseline=dict(temp=45, vib=1.8, seal=180, speed=120),
    ),
    "CTN": dict(
        name="Horizontal Cartoning Machine", category="Packaging",
        manufacturer="Formix Pharma Machines", model="CX-300", manual="MAN-CTN-300",
        pm_tasks=[
            ("Carton magazine and pick-up suction check", 30, "MAN-CTN-300"),
            ("Chain and sprocket lubrication", 30, "SOP-MNT-003"),
            ("Leaflet feeder inspection", 30, "MAN-CTN-300"),
            ("Bearing inspection and lubrication", 60, "SOP-MNT-004"),
            ("Sensor and reject mechanism verification", 60, "MAN-CTN-300"),
        ],
        failure_modes={"FEEDER_JAM": 14, "SENSOR_FAULT": 12, "PNEU_LEAK": 8, "BELT_WEAR": 6,
                       "BRG_WEAR": 5, "GEARBOX": 4, "OPERATOR_SETUP": 6, "PLC_FAULT": 4, "VFD_FAULT": 3},
        baseline=dict(temp=40, vib=1.6, seal=None, speed=150),
    ),
    "LBL": dict(
        name="Self-Adhesive Labeling Machine", category="Packaging",
        manufacturer="LabelTech Automation", model="LT-400", manual="MAN-LBL-400",
        pm_tasks=[
            ("Label applicator and peel plate cleaning", 30, "MAN-LBL-400"),
            ("Label sensor and print verification check", 30, "MAN-LBL-400"),
            ("Conveyor chain lubrication", 60, "SOP-MNT-003"),
            ("Stepper motor and drive inspection", 90, "MAN-LBL-400"),
        ],
        failure_modes={"LABEL_SKEW": 16, "SENSOR_FAULT": 10, "BELT_WEAR": 5, "PLC_FAULT": 4,
                       "OPERATOR_SETUP": 6, "MATERIAL_ISSUE": 5},
        baseline=dict(temp=38, vib=1.2, seal=None, speed=100),
    ),
    "CKW": dict(
        name="Dynamic Checkweigher", category="Packaging",
        manufacturer="PrecisionWeigh Instruments", model="DW-500", manual="MAN-CKW-500",
        pm_tasks=[
            ("Load cell calibration with standard weights", 30, "SOP-MNT-007"),
            ("Reject mechanism function test", 30, "MAN-CKW-500"),
            ("Belt tracking and tension check", 60, "MAN-CKW-500"),
        ],
        failure_modes={"CALIB_DRIFT": 14, "SENSOR_FAULT": 8, "BELT_WEAR": 6, "PNEU_LEAK": 4, "PLC_FAULT": 3},
        baseline=dict(temp=35, vib=0.8, seal=None, speed=120),
    ),
    "IND": dict(
        name="Induction Cap Sealing Machine", category="Packaging",
        manufacturer="SealPro Packaging Systems", model="IS-450", manual="MAN-SEL-450",
        pm_tasks=[
            ("Sealing head coil inspection", 30, "MAN-SEL-450"),
            ("Cooling water flow and temperature check", 30, "MAN-SEL-450"),
            ("Seal integrity verification with test bottles", 30, "SOP-PRD-021"),
            ("Power output calibration", 90, "SOP-MNT-007"),
        ],
        failure_modes={"HEATER_FAIL": 10, "COOLING_FAN": 8, "SENSOR_FAULT": 6, "OPERATOR_SETUP": 6,
                       "MATERIAL_ISSUE": 6, "PLC_FAULT": 3},
        baseline=dict(temp=42, vib=0.9, seal=None, speed=80),
    ),
    "FIL": dict(
        name="Volumetric Oral Liquid Filling Machine", category="Packaging",
        manufacturer="FlowFill Engineering", model="VF-350", manual="MAN-FIL-350",
        pm_tasks=[
            ("Filling nozzle cleaning and inspection", 30, "MAN-FIL-350"),
            ("Piston seal and O-ring inspection", 30, "MAN-FIL-350"),
            ("Fill volume verification", 30, "SOP-MNT-007"),
            ("Drive gearbox lubrication", 60, "SOP-MNT-003"),
        ],
        failure_modes={"NOZZLE_CLOG": 12, "SEAL_LEAK": 12, "SENSOR_FAULT": 6, "GEARBOX": 5,
                       "PNEU_LEAK": 6, "OPERATOR_SETUP": 5, "VFD_FAULT": 3},
        baseline=dict(temp=36, vib=1.4, seal=None, speed=90),
    ),
    "TPR": dict(
        name="Rotary Tablet Compression Machine", category="Manufacturing",
        manufacturer="RotaPress Technologies", model="RP-45D", manual="MAN-TPR-600",
        pm_tasks=[
            ("Punch and die inspection", 30, "WI-TPR-001"),
            ("Turret and cam track lubrication", 30, "SOP-MNT-003"),
            ("Main motor and drive belt inspection", 60, "MAN-TPR-600"),
            ("Bearing inspection", 60, "SOP-MNT-004"),
            ("Vibration level review", 90, "SOP-MNT-005"),
            ("Force transducer calibration", 90, "SOP-MNT-007"),
        ],
        failure_modes={"PUNCH_WEAR": 16, "LUB_FAIL": 8, "BRG_WEAR": 8, "FEEDER_JAM": 6,
                       "MOTOR_OVERLOAD": 6, "BELT_WEAR": 4, "SENSOR_FAULT": 5, "PLC_FAULT": 3,
                       "SHAFT_MISALIGN": 3, "OPERATOR_SETUP": 4},
        baseline=dict(temp=44, vib=2.6, seal=None, speed=900),
    ),
    "CPF": dict(
        name="Automatic Capsule Filling Machine", category="Manufacturing",
        manufacturer="RotaPress Technologies", model="CF-650", manual="MAN-CPF-650",
        pm_tasks=[
            ("Dosing disc and tamping pin inspection", 30, "MAN-CPF-650"),
            ("Vacuum system and filter check", 30, "MAN-CPF-650"),
            ("Indexing gearbox lubrication", 60, "SOP-MNT-003"),
            ("Bearing inspection", 90, "SOP-MNT-004"),
        ],
        failure_modes={"FEEDER_JAM": 10, "PNEU_LEAK": 8, "GEARBOX": 6, "SENSOR_FAULT": 6,
                       "BRG_WEAR": 5, "OPERATOR_SETUP": 5, "FILTER_CLOG": 5},
        baseline=dict(temp=40, vib=1.9, seal=None, speed=600),
    ),
    "GRN": dict(
        name="Rapid Mixer Granulator", category="Manufacturing",
        manufacturer="MixMaster Process Equipment", model="RMG-600", manual="MAN-GRN-700",
        pm_tasks=[
            ("Impeller and chopper inspection", 30, "MAN-GRN-700"),
            ("Mechanical seal and gasket inspection", 30, "MAN-GRN-700"),
            ("Gearbox oil level check", 60, "SOP-MNT-003"),
            ("Motor bearing inspection", 90, "SOP-MNT-004"),
        ],
        failure_modes={"SEAL_LEAK": 10, "BRG_WEAR": 8, "MOTOR_OVERLOAD": 8, "GEARBOX": 6,
                       "VFD_FAULT": 4, "SHAFT_MISALIGN": 4},
        baseline=dict(temp=50, vib=3.0, seal=None, speed=120),
    ),
    "FBD": dict(
        name="Fluid Bed Dryer", category="Manufacturing",
        manufacturer="MixMaster Process Equipment", model="FBD-120", manual="MAN-FBD-750",
        pm_tasks=[
            ("Finger bag filter inspection and cleaning", 30, "MAN-FBD-750"),
            ("Inlet air heater and temperature sensor check", 60, "SOP-MNT-007"),
            ("Blower bearing lubrication", 60, "SOP-MNT-003"),
            ("Door gasket inspection", 30, "MAN-FBD-750"),
        ],
        failure_modes={"FILTER_CLOG": 12, "HEATER_FAIL": 6, "TC_DRIFT": 6, "BRG_WEAR": 6,
                       "SEAL_LEAK": 5, "MOTOR_OVERLOAD": 4},
        baseline=dict(temp=58, vib=2.4, seal=None, speed=None),
    ),
    "CTG": dict(
        name="Automatic Tablet Coating Machine", category="Manufacturing",
        manufacturer="MixMaster Process Equipment", model="AC-150", manual="MAN-CTG-800",
        pm_tasks=[
            ("Spray gun and nozzle cleaning", 30, "MAN-CTG-800"),
            ("Peristaltic pump tube inspection", 30, "MAN-CTG-800"),
            ("Pan drive gearbox lubrication", 60, "SOP-MNT-003"),
            ("Exhaust filter inspection", 60, "MAN-CTG-800"),
        ],
        failure_modes={"NOZZLE_CLOG": 14, "FILTER_CLOG": 6, "GEARBOX": 5, "TC_DRIFT": 5,
                       "MOTOR_OVERLOAD": 4, "OPERATOR_SETUP": 4},
        baseline=dict(temp=46, vib=1.7, seal=None, speed=None),
    ),
    "BLD": dict(
        name="Bin Blender", category="Manufacturing",
        manufacturer="MixMaster Process Equipment", model="BB-1000", manual="MAN-BLD-850",
        pm_tasks=[
            ("Drive chain and sprocket lubrication", 60, "SOP-MNT-003"),
            ("Bin clamp and safety interlock check", 30, "MAN-BLD-850"),
            ("Gearbox oil level check", 90, "SOP-MNT-003"),
        ],
        failure_modes={"GEARBOX": 8, "BRG_WEAR": 6, "SENSOR_FAULT": 6, "MOTOR_OVERLOAD": 4},
        baseline=dict(temp=42, vib=2.2, seal=None, speed=None),
    ),
    "CNV": dict(
        name="Packaging Line Conveyor", category="Packaging",
        manufacturer="ConveyCo Systems", model="MC-90", manual="MAN-CNV-900",
        pm_tasks=[
            ("Conveyor belt tracking and tension check", 30, "MAN-CNV-900"),
            ("Roller bearing lubrication", 60, "SOP-MNT-003"),
            ("Gear motor inspection", 90, "MAN-CNV-900"),
        ],
        failure_modes={"BELT_WEAR": 12, "BRG_WEAR": 8, "MOTOR_OVERLOAD": 5, "SENSOR_FAULT": 5},
        baseline=dict(temp=38, vib=1.5, seal=None, speed=None),
    ),
    "CMP": dict(
        name="Oil-Free Screw Air Compressor", category="Utilities",
        manufacturer="AeroComp Industries", model="OFS-75", manual="MAN-UTL-CMP",
        pm_tasks=[
            ("Air intake filter inspection", 30, "MAN-UTL-CMP"),
            ("Cooler cleaning and condensate drain check", 30, "MAN-UTL-CMP"),
            ("Motor bearing greasing", 90, "SOP-MNT-003"),
            ("Vibration level review", 90, "SOP-MNT-005"),
        ],
        failure_modes={"FILTER_CLOG": 10, "COOLING_FAN": 8, "BRG_WEAR": 8, "MOTOR_OVERLOAD": 6,
                       "VFD_FAULT": 4, "SENSOR_FAULT": 4},
        baseline=dict(temp=72, vib=2.8, seal=None, speed=None),
    ),
    "AHU": dict(
        name="Air Handling Unit (HVAC)", category="Utilities",
        manufacturer="CleanAir HVAC Systems", model="AHU-CR20", manual="MAN-UTL-AHU",
        pm_tasks=[
            ("Pre-filter and fine filter differential pressure check", 30, "MAN-UTL-AHU"),
            ("Blower belt tension check", 60, "MAN-UTL-AHU"),
            ("Blower bearing lubrication", 90, "SOP-MNT-003"),
        ],
        failure_modes={"FILTER_CLOG": 14, "BELT_WEAR": 8, "BRG_WEAR": 6, "SENSOR_FAULT": 5, "VFD_FAULT": 4},
        baseline=dict(temp=30, vib=1.9, seal=None, speed=None),
    ),
    "CHL": dict(
        name="Process Water Chiller", category="Utilities",
        manufacturer="CleanAir HVAC Systems", model="WC-120", manual="MAN-UTL-CHL",
        pm_tasks=[
            ("Condenser coil cleaning", 60, "MAN-UTL-CHL"),
            ("Refrigerant pressure check", 30, "MAN-UTL-CHL"),
            ("Pump mechanical seal inspection", 60, "MAN-UTL-CHL"),
        ],
        failure_modes={"REFRIG_LOW": 10, "COOLING_FAN": 8, "SEAL_LEAK": 6, "SENSOR_FAULT": 4},
        baseline=dict(temp=34, vib=2.0, seal=None, speed=None),
    ),
}

# machine_id, type, display name, line, install_date, criticality, status
MACHINES = [
    ("PKG-201", "FFS", "Sachet Packing Machine 1", "L-PKG-01", "2017-03-14", "A", "Running"),
    ("PKG-202", "FFS", "Sachet Packing Machine 2", "L-PKG-01", "2017-03-14", "A", "Running"),
    ("PKG-204", "FFS", "Sachet Packing Machine 4", "L-PKG-02", "2018-11-21", "A", "Running"),
    ("BLS-101", "BLS", "Blister Packing Machine 1", "L-BLS-01", "2016-01-20", "A", "Running"),
    ("CTN-301", "CTN", "Cartoning Machine 1", "L-BLS-01", "2016-01-25", "B", "Running"),
    ("TPR-601", "TPR", "Tablet Press 1", "L-CMP-01", "2015-10-12", "A", "Running"),
    ("CPF-651", "CPF", "Capsule Filling Machine 1", "L-CAP-01", "2018-02-27", "A", "Running"),
    ("CMP-01", "CMP", "Air Compressor 1", "L-UTL-01", "2015-08-01", "A", "Running"),
]

PM_INTERVAL = {"A": 30, "B": 45, "C": 90}

# part_no, description, category, applicable types, unit cost INR, typical life (h)
PARTS = [
    ("BRG-6205-2RS", "Deep groove ball bearing 6205-2RS (main drive)", "Bearing", "FFS,CNV,BLD", 850, 12000),
    ("BRG-6206-ZZ", "Deep groove ball bearing 6206-ZZ", "Bearing", "BLS,CTN,CPF,AHU", 980, 12000),
    ("BRG-6308-C3", "Deep groove ball bearing 6308-C3 (motor)", "Bearing", "GRN,FBD,CMP,TPR", 2400, 20000),
    ("BRG-NU210", "Cylindrical roller bearing NU210 (turret)", "Bearing", "TPR", 5200, 18000),
    ("HTR-FFS-250W", "Sealing jaw cartridge heater 250 W", "Heater", "FFS", 3200, 6000),
    ("HTR-BLS-1KW", "Sealing roller heater 1 kW", "Heater", "BLS", 7800, 8000),
    ("HTR-FBD-15KW", "Inlet air heater bank 15 kW", "Heater", "FBD", 42000, 30000),
    ("COIL-IND-450", "Induction sealing head coil assembly", "Heater", "IND", 68000, 25000),
    ("TC-K-150", "Type-K thermocouple 150 mm", "Sensor", "FFS,BLS,FBD,CTG", 1450, 8000),
    ("RTD-PT100", "PT100 RTD temperature probe", "Sensor", "FBD,CTG,CHL", 2600, 15000),
    ("JAW-FFS-H", "Horizontal sealing jaw set (serrated)", "Sealing", "FFS", 24500, 9000),
    ("JAW-FFS-V", "Vertical sealing jaw", "Sealing", "FFS", 16800, 9000),
    ("PTFE-TAPE-25", "PTFE coated tape 25 mm for sealing jaws", "Consumable", "FFS,BLS", 650, 500),
    ("BLT-HTD-8M", "HTD-8M timing belt (main drive)", "Belt", "FFS,TPR,CTN", 2100, 8000),
    ("BLT-V-B52", "V-belt B52", "Belt", "AHU,CNV", 540, 6000),
    ("BLT-CNV-PU", "PU conveyor belt 300 mm", "Belt", "CNV,CKW,LBL", 6800, 10000),
    ("CYL-PNU-32", "Pneumatic cylinder 32 mm bore (jaw actuation)", "Pneumatic", "FFS,BLS,CTN", 5400, 15000),
    ("VLV-SOL-5/2", "5/2 solenoid valve 24 VDC", "Pneumatic", "FFS,BLS,CTN,CPF,FIL", 3900, 15000),
    ("FRL-UNIT-1/2", "Filter regulator lubricator unit 1/2 inch", "Pneumatic", "FFS,BLS,CTN,CPF", 4600, 20000),
    ("SNS-PE-REG", "Photo-electric registration mark sensor", "Sensor", "FFS,BLS,LBL", 7200, 20000),
    ("SNS-PROX-M12", "Inductive proximity sensor M12", "Sensor", "CTN,CPF,BLD,CNV,CKW,TPR", 1800, 25000),
    ("LC-CKW-6KG", "Load cell 6 kg (weigh cell)", "Sensor", "CKW", 18500, 30000),
    ("MTR-FAN-120", "Panel cooling fan 120 mm", "Electrical", "FFS,BLS,IND,CMP,CHL", 950, 15000),
    ("MTR-AC-2.2KW", "AC induction motor 2.2 kW", "Electrical", "FFS,CNV,CTN,TPR", 18500, 40000),
    ("VFD-2.2KW", "Variable frequency drive 2.2 kW", "Electrical", "CTN,FIL,GRN,CMP,AHU", 26000, 50000),
    ("PLC-IO-16", "PLC digital input module 16 ch", "Electrical", "FFS,BLS,CTN,LBL,CKW,IND,TPR", 14500, 60000),
    ("GBX-OIL-320", "Gear oil ISO VG 320 (5 L)", "Lubricant", "BLS,CPF,FIL,GRN,BLD,CTG", 2200, None),
    ("GRS-EP2-FG", "Food-grade EP2 grease (400 g cartridge)", "Lubricant", "FFS,BLS,CTN,TPR,CPF,CNV,AHU,CMP,FBD", 780, None),
    ("SEAL-MECH-45", "Mechanical seal 45 mm", "Sealing", "GRN,CHL", 9800, 12000),
    ("ORING-VITON-K", "Viton O-ring kit", "Sealing", "FIL,FBD,GRN", 1250, 4000),
    ("PST-SEAL-FIL", "Piston seal set for filling pump", "Sealing", "FIL", 4300, 3000),
    ("NZL-FIL-6MM", "Filling nozzle 6 mm", "Nozzle", "FIL", 3100, 8000),
    ("NZL-SPRAY-1.2", "Spray gun nozzle 1.2 mm", "Nozzle", "CTG", 5600, 4000),
    ("FLT-BAG-FBD", "Finger bag filter (polyester)", "Filter", "FBD", 14500, 3000),
    ("FLT-PRE-G4", "G4 pre-filter panel", "Filter", "AHU,CMP", 1100, 2000),
    ("FLT-FINE-F9", "F9 fine filter bag", "Filter", "AHU", 4200, 4000),
    ("FLT-VAC-CPF", "Vacuum line filter element", "Filter", "CPF", 900, 2000),
    ("PNCH-D-SET", "D-tooling punch and die set (45 station)", "Tooling", "TPR", 185000, 5000),
    ("PNCH-UPPER", "Upper punch D-type (single)", "Tooling", "TPR", 3800, 5000),
    ("DSC-DOSING", "Dosing disc", "Tooling", "CPF", 46000, 10000),
    ("CPL-JAW-L100", "Jaw coupling L100 with spider", "Coupling", "FFS,GRN,CMP,TPR", 1900, 15000),
    ("CHN-ROLLER-08B", "Roller chain 08B (per metre)", "Drive", "CTN,BLD,LBL", 1300, 10000),
    ("GBX-SEAL-KIT", "Gearbox oil seal kit", "Sealing", "BLS,CPF,GRN,BLD,CTG,FIL", 2400, 10000),
    ("REF-R407C", "Refrigerant R407C (per kg)", "Consumable", "CHL", 1600, None),
    ("TUBE-PERI-SIL", "Peristaltic pump silicone tube", "Consumable", "CTG", 2900, 1500),
    ("BRUSH-FEED-BLS", "Feeder brush set", "Tooling", "BLS", 3600, 3000),
    ("PLATE-PEEL-LBL", "Label peel plate", "Tooling", "LBL", 2700, 10000),
    ("ROLLER-LBL-WIPE", "Label wipe-down roller", "Tooling", "LBL", 1850, 6000),
]

# product_code, name, dosage form, pack type (determines packaging route)
PRODUCTS = [
    ("PRD-ORS-21", "Oral Rehydration Salts 21 g Sachet", "Powder", "Sachet"),
    ("PRD-ORS-4", "Oral Rehydration Salts 4.2 g Sachet (Paediatric)", "Powder", "Sachet"),
    ("PRD-PAR-SP", "Paracetamol Granules 500 mg Sachet", "Granules", "Sachet"),
    ("PRD-ELC-SP", "Electrolyte Energy Powder 50 g Sachet", "Powder", "Sachet"),
    ("PRD-VTC-SP", "Vitamin C 1000 mg Effervescent Sachet", "Powder", "Sachet"),
    ("PRD-PAR-500", "Paracetamol 500 mg Tablets (10x10 Blister)", "Tablet", "Blister"),
    ("PRD-CET-10", "Cetirizine 10 mg Tablets (10x10 Blister)", "Tablet", "Blister"),
    ("PRD-AML-5", "Amlodipine 5 mg Tablets (3x10 Blister)", "Tablet", "Blister"),
    ("PRD-AMX-250", "Amoxicillin 250 mg Capsules (10x10 Blister)", "Capsule", "Blister"),
    ("PRD-OMP-20", "Omeprazole 20 mg Capsules (Alu-Alu)", "Capsule", "Blister"),
]

# tech_id, name, role, shift, specialization
TECHNICIANS = [
    ("T-001", "Ravi Kumar", "Maintenance Engineer", "General", "Packaging equipment"),
    ("T-002", "Suresh Reddy", "Senior Technician", "A", "Mechanical"),
    ("T-003", "Anil Sharma", "Technician", "B", "Mechanical"),
    ("T-004", "Priya Nair", "Maintenance Engineer", "General", "Instrumentation & calibration"),
    ("T-005", "Mahesh Rao", "Technician", "C", "Electrical"),
    ("T-006", "Venkatesh Babu", "Senior Technician", "A", "Electrical & PLC"),
    ("T-007", "Kiran Patil", "Technician", "B", "Pneumatics"),
    ("T-008", "Deepa Iyer", "Maintenance Engineer", "General", "Utilities & HVAC"),
    ("T-009", "Rajesh Goud", "Technician", "C", "Mechanical"),
    ("T-010", "Srinivas Murthy", "Maintenance Manager", "General", "Reliability engineering"),
    ("T-011", "Lakshmi Prasad", "Technician", "A", "Instrumentation"),
    ("T-012", "Arjun Varma", "Technician", "B", "Packaging equipment"),
    ("T-013", "Naveen Chandra", "Senior Technician", "C", "Process equipment"),
    ("T-014", "Farhan Ali", "Technician", "A", "Utilities"),
    ("T-015", "Sandeep Yadav", "Technician", "B", "Electrical"),
    ("T-016", "Kavya Menon", "Maintenance Engineer", "General", "Process equipment"),
    ("T-017", "Harish Naidu", "Technician", "C", "Packaging equipment"),
    ("T-018", "Gopal Krishna", "Senior Technician", "B", "Mechanical"),
]

# People who report incidents / handle complaints (operators, supervisors, QA)
OPERATORS = ["Ramesh (Operator)", "Sunita (Operator)", "Imran (Operator)", "Bhavani (Operator)",
             "Teja (Line Supervisor)", "Manoj (Line Supervisor)", "Swathi (Operator)",
             "Prakash (Production Officer)", "Nikhil (Operator)", "Rekha (Shift In-charge)"]
QA_STAFF = ["Ananya Rao (QA Executive)", "Vikram Shetty (QA Manager)", "Pooja Desai (QA Officer)",
            "Rahul Jain (Quality Engineer)", "Meera Krishnan (QA Executive)", "Sameer Khan (Quality Engineer)"]

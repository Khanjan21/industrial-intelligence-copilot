# Synthetic Plant Dataset

The customer is **XYZ Pharma Ltd.**, a fictitious pharmaceutical manufacturer with **2 plants**, **8 machines** and **3 years of history**. All names and records are invented.

The company name is set in one place: `COMPANY_NAME` in `copilot/config.py`, or the `COPILOT_COMPANY` environment variable. It flows into the `companies` table, the document headers, the chat and the reports.

The data is a snapshot. Its reference date ("data as of") is stored in the `meta` table, and the app uses it as "today", so relative answers stay correct whenever you run the app. To regenerate with a new date:

```
.venv\Scripts\python -m data_generation.build_dataset
.venv\Scripts\python -m copilot.indexing.build_index
```

## Machines

| ID | Name | Type | Line |
|---|---|---|---|
| PKG-201 | Sachet Packing Machine 1 | Form-fill-seal sachet packer | Sachet Packaging Line 1 |
| PKG-202 | Sachet Packing Machine 2 | Form-fill-seal sachet packer | Sachet Packaging Line 1 |
| **PKG-204** | **Sachet Packing Machine 4** | Form-fill-seal sachet packer | Sachet Packaging Line 2 (demo scenario) |
| BLS-101 | Blister Packing Machine 1 | Blister packer | Blister Packing Line 1 |
| CTN-301 | Cartoning Machine 1 | Cartoner (no sensors installed) | Blister Packing Line 1 |
| TPR-601 | Tablet Press 1 | Rotary tablet press | Compression Hall A |
| CPF-651 | Capsule Filling Machine 1 | Capsule filler | Capsule Filling Room |
| CMP-01 | Air Compressor 1 | Utility compressor | Utilities Block |

## Tables (SQLite: `data/copilot.db`; CSV copies in `data/csv/`)

| Table | Rows | Contents |
|---|---|---|
| machines, machine_types, production_lines, plants | 8 / 17 / 6 / 2 | Equipment master |
| maintenance_records / maintenance_activities | ~490 / ~2,000 | Work orders and task results, including tasks "Not performed" |
| parts_replaced, parts | ~620 / 48 | Parts used per work order; parts catalog |
| maintenance_schedule | 50 | PM plan per machine with last done, next due, overdue status |
| incidents / corrective_actions | ~210 / ~470 | Breakdowns with documented root causes (Confirmed / Probable / Not determined); actions with effectiveness and 90-day recurrence |
| condition_readings | ~5,000 | Daily temperature, vibration, sealing temperature and alarms (criticality-A machines) |
| products / batches / batch_equipment | 10 / ~2,400 / ~3,600 | Batches and the machines that made them (batch genealogy) |
| production_runs | ~19,700 | Shift-level output per machine: good and rejected units, planned, run and downtime minutes, ideal rate (OEE inputs). Consistent with incidents, PM work orders and the PKG-204 scenario |
| meta | 2 | Reference date of the snapshot |
| quality_complaints | ~230 | Complaints with investigation finding, root-cause category and linked incident |
| documents | 25 | Metadata for the PDFs in `data/documents/`: 8 equipment manuals, 14 SOPs, 5 work instructions |

## PKG-204 demo scenario

- **INC-062:** temperature-related sealing problem (thermocouple drift).
- **INC-087:** vibration caused by bearing wear.
- **INC-104:** overheating caused by a lubrication issue.
- **Recent incident:** a vibration incident about 62 days ago, fixed by replacing the bearing.
- **Last PM, 18 days ago:** bearing inspected, lubrication done, vibration 4.1 mm/s. **Heater/thermocouple calibration not performed, and now overdue.**
- **Sensors, last ~11 days:** temperature rising, vibration from about 2 to about 6 mm/s, sealing temperature unstable.
- **Production, last ~6 days:** reject rate about 4–5% (normal about 1%), output falling.
- **Complaints:** QC-021, QC-037 and QC-044 (sealing, leakage and packaging defects), plus open sealing complaints from this week.

## Medicines Inquiry database (`data/medicines.db`)

A separate SQLite database for the 💊 Medicines Inquiry assistant. It keeps a **rolling 30-day window** (from `meta.data_from` to the reference date) and is derived from the plant records, so the numbers match.

| Table | Contents |
|---|---|
| medicines | 10 medicines: brand, generic name, strength, form, pack, category, Rx/OTC, storage, shelf life |
| daily_production | Packs produced per medicine per packing machine per day, with target and achievement |
| monthly_plan | Target against actual for the months covered by the window |
| batches | Batches made in the window: manufacturing and expiry dates, yield, QC status, release date |
| meta | reference_date, data_from, window_days |

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from copilot import db, llm  # noqa: E402

SCENARIO = ("Packaging machine PKG-204 is overheating, producing unusual vibration, and some packages are coming out "
            "with incorrect sealing. The issue was observed during today's production shift.")

_TABLES = {"MR-": ("maintenance_records", "mr_id"), "INC-": ("incidents", "incident_id"),
           "QC-": ("quality_complaints", "complaint_id"), "CA-": ("corrective_actions", "ca_id"),
           "PMS-": ("maintenance_schedule", "schedule_id")}
_GENERIC = {"condition_readings", "incidents"}


def ref_exists(ref: str) -> bool:
    """Every reference shown to a user must resolve to a real record, document or table."""
    if ref in _GENERIC:
        return True
    ref = ref.split(" ")[0]                     # "SOP-MNT-005 §6.2" -> "SOP-MNT-005"
    for prefix, (table, col) in _TABLES.items():
        if ref.startswith(prefix):
            return db.scalar(f"SELECT COUNT(*) FROM {table} WHERE {col}=?", (ref,)) == 1
    for table, col in (("documents", "doc_id"), ("machines", "machine_id"), ("batches", "batch_no")):
        if db.scalar(f"SELECT COUNT(*) FROM {table} WHERE {col}=?", (ref,)):
            return True
    return False


def assert_refs_exist(facts):
    bad = [(f.label, r) for f in facts for r in f.refs if not ref_exists(r)]
    assert not bad, f"References that do not resolve to records: {bad[:10]}"


def numbers(text: str) -> list[str]:
    return re.findall(r"(?<![A-Za-z\-\d.])\d+(?:\.\d+)?", text)


def pytest_collection_modifyitems(config, items):
    if not llm.is_available()[0]:
        skip = pytest.mark.skip(reason="Ollama not running - LLM tests skipped")
        for item in items:
            if "llm" in item.keywords:
                item.add_marker(skip)

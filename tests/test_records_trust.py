"""Trust: machine & maintenance facts come from records, are traceable, and missing data is never invented."""
import pytest

from conftest import assert_refs_exist
from copilot import db
from copilot.evidence import Source
from copilot.services import machine_service as ms
from copilot.services import symptoms as sym


def test_unknown_machine_is_reported_missing_not_invented():
    facts = ms.machine_facts("XYZ-999")
    assert len(facts) == 1 and facts[0].source == Source.MISSING


def test_missing_sensor_data_is_reported_not_invented():
    facts = ms.machine_facts("CTN-301")          # criticality B: no condition monitoring installed
    cm = [f for f in facts if f.label == "Condition monitoring"]
    assert cm and cm[0].source == Source.MISSING
    assert not any(f.label in ("Vibration", "Temperature") for f in facts)


def test_last_maintenance_matches_database_exactly():
    last = ms.last_maintenance("PKG-204")
    assert last["date"] == db.scalar("SELECT MAX(date) FROM maintenance_records WHERE machine_id='PKG-204'")
    assert last["days_ago"] == 18  # scenario anchored to the dataset reference date (regenerate data before demo)


@pytest.mark.parametrize("mid", [m["machine_id"] for m in ms.all_machines()])
def test_every_fact_reference_resolves_to_a_record(mid):
    assert_refs_exist(ms.machine_facts(mid))


def test_overdue_status_is_recomputed_against_today():
    for s in ms.schedule("PKG-204"):
        if s["days_until_due"] is not None:
            assert (s["status"] == "Overdue") == (s["days_until_due"] < 0)


def test_deferred_tasks_are_reported_not_hidden():
    last = ms.last_maintenance("PKG-204")
    assert "Heater and thermocouple calibration" in last["deferred_tasks"]
    labels = {f.label for f in ms.machine_facts("PKG-204")}
    assert "Tasks NOT performed (last maintenance)" in labels


@pytest.mark.parametrize("text,expected", [
    ("pkg 204 overheating", ["PKG-204"]), ("PKG204 and cmp-01", ["PKG-204", "CMP-01"]),
    ("Sachet Packing Machine 4 is hot", ["PKG-204"]), ("sachet machine 2", ["PKG-202"]),
    ("the tablet press", ["TPR-601"]), ("compare sachet machine 1 and 2", ["PKG-201", "PKG-202"]),
    ("the sachet machine is leaking", []), ("the machine is noisy", []), ("PKG-2045 does not exist", [])])
def test_machine_id_resolution(text, expected):
    assert ms.resolve_machine_ids(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("machine running hot and shaking", {"overheating", "vibration"}),
    ("sealing temperature is fluctuating, weak seals", {"incorrect sealing", "temperature fluctuation"}),
    ("HMI screen frozen", set())])
def test_symptom_extraction(text, expected):
    assert set(sym.extract(text)) == expected

"""Check that every entity extracts the right value from the API responses.

The data set faithfully reproduces the responses observed on a real IQsoft
water softener, including its quirks: empty `last_maintenance`, `software`
with a leading space, empty `warnings`.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime

import pytest

from custom_components.erie_watertreatment.binary_sensor import BINARY_SENSORS
from custom_components.erie_watertreatment.coordinator import ErieData
from custom_components.erie_watertreatment.sensor import SENSORS

INFO = {
    "last_maintenance": "",
    "last_regeneration": "2026-08-27T13:59:39+00:00",
    "nr_regenerations": 175,
    "serial": "S00000000",
    "software": " 74360 A03 D02",
    "total_volume": "358476 L",
}

DASHBOARD = {
    "holiday_mode": False,
    "meta": {"mfg_regen": 2, "regen_time": "02:00 h", "units": 2},
    "status": {
        "code": 1,
        "days_remaining": 16,
        "extra": "2930 L",
        "percentage": 97,
        "title": "In Service",
    },
    "warnings": [],
}

SETTINGS = {
    "notifications": {"maintenance": True, "salt_alarm": True},
    "settings": {
        "hard_units": {"list": ["°f", "°d", "PPM"], "value": "°f"},
        "install_hardness": 36,
        "language": {"list": ["English", "French"], "value": "French"},
        "system_time": "0:11",
    },
}

REGENERATIONS = [
    {"datetime": "2025-10-26T23:48:13+00:00", "salt_used": 3125, "percentage": 100},
    {"datetime": "2025-11-05T23:47:28+00:00", "salt_used": 2654, "percentage": 84},
]


@pytest.fixture
def data() -> ErieData:
    # Deep copies: a shallow one would let a test mutating a nested value
    # (`dashboard["status"]["title"]`) leak into the following ones.
    return ErieData(
        info=deepcopy(INFO),
        dashboard=deepcopy(DASHBOARD),
        flow={"flow": 0},
        settings=deepcopy(SETTINGS),
        regenerations=deepcopy(REGENERATIONS),
        graph_day={"graph": [{"name": f"{hour:02d}", "y": 0} for hour in range(24)]},
        graph_month={"graph": [{"name": "01", "y": 209}, {"name": "02", "y": 350}]},
    )


def value_of(descriptions, key, data):
    """Evaluate the extractor of the named entity."""
    description = next(item for item in descriptions if item.key == key)
    return description.value_fn(data)


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("total_volume", 358476.0),
        ("water_flow", 0.0),
        ("remaining_capacity", 2930.0),
        ("capacity_percentage", 97),
        ("days_remaining", 16),
        ("status", "in_service"),
        ("regeneration_count", 175),
        ("salt_used_last_regeneration", 2654.0),
        ("last_regeneration_percentage", 84),
        ("consumption_today", 0.0),
        ("consumption_month", 559.0),
        ("water_hardness", 36.0),
        ("hardness_unit", "°f"),
        ("system_time", "0:11"),
        ("regeneration_time", "02:00 h"),
        ("device_language", "French"),
    ],
)
def test_sensor_values(data, key, expected):
    assert value_of(SENSORS, key, data) == expected


def test_last_regeneration_is_timezone_aware(data):
    result = value_of(SENSORS, "last_regeneration", data)
    assert result == datetime(2026, 8, 27, 13, 59, 39, tzinfo=UTC)


def test_missing_last_maintenance_is_none(data):
    """An empty string must read as "unknown", not as an empty value."""
    assert value_of(SENSORS, "last_maintenance", data) is None


def test_no_warnings(data):
    assert value_of(SENSORS, "warnings", data) is None


def test_no_problem_reported(data):
    assert value_of(BINARY_SENSORS, "problem", data) is False
    assert value_of(BINARY_SENSORS, "low_salt", data) is False
    assert value_of(BINARY_SENSORS, "maintenance_required", data) is False
    assert value_of(BINARY_SENSORS, "holiday_mode", data) is False


def test_alarms_enabled(data):
    assert value_of(BINARY_SENSORS, "salt_alarm_enabled", data) is True
    assert value_of(BINARY_SENSORS, "maintenance_alarm_enabled", data) is True


def test_salt_alert_detected_beyond_first_position(data):
    """Regression: only the first warning used to be inspected."""
    data.dashboard["warnings"] = [
        {"description": "Maintenance is due"},
        {"description": "Salt level is low"},
    ]
    assert value_of(BINARY_SENSORS, "low_salt", data) is True
    assert value_of(BINARY_SENSORS, "maintenance_required", data) is True
    assert value_of(BINARY_SENSORS, "problem", data) is True
    assert value_of(SENSORS, "warnings", data) == "Maintenance is due, Salt level is low"


def test_salt_alert_is_case_insensitive(data):
    data.dashboard["warnings"] = [{"description": "SALT alarm triggered"}]
    assert value_of(BINARY_SENSORS, "low_salt", data) is True


def test_empty_data_does_not_break_entities():
    """On the first cycle, the slow data has not been loaded yet."""
    empty = ErieData()
    for description in SENSORS:
        assert description.value_fn(empty) in (None, 0.0, 0) or isinstance(
            description.value_fn(empty), (str, float, int)
        )
    for description in BINARY_SENSORS:
        assert description.value_fn(empty) in (None, False)


# --- Normalised, translatable operating status --------------------------------


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("In Service", "in_service"),  # the only label observed so far
        ("in service", "in_service"),
        ("Regenerating", "regenerating"),
        ("Regeneration in progress", "regenerating"),
        ("Brine refill", "regenerating"),
        ("Standby", "standby"),
        ("Holiday mode", "holiday"),
        # "Out of service" holds "service" but means a fault: the error
        # keywords must be matched first.
        ("Out of service", "error"),
        ("Error 12", "error"),
        ("Something unexpected", "other"),
    ],
)
def test_normalised_operating_status(data, title, expected):
    data.dashboard["status"]["title"] = title
    assert value_of(SENSORS, "status", data) == expected


def test_status_keeps_the_raw_label(data):
    """The original label stays readable, whatever the classification."""
    description = next(item for item in SENSORS if item.key == "status")
    assert description.attributes_fn(data)["raw_status"] == "In Service"


def test_status_without_title_is_unknown():
    assert value_of(SENSORS, "status", ErieData()) is None


# --- Normalised, translatable warning ----------------------------------------


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        ([], "none"),
        (["Salt level is low"], "low_salt"),
        (["SALT alarm"], "low_salt"),
        (["Maintenance is due"], "maintenance_required"),
        (["Service required"], "maintenance_required"),
        (["Unknown condition"], "other"),
        # Salt wins when several warnings coexist.
        (["Maintenance is due", "Salt level is low"], "low_salt"),
    ],
)
def test_normalised_warning_state(data, labels, expected):
    data.dashboard["warnings"] = [{"description": label} for label in labels]
    assert value_of(SENSORS, "warning_state", data) == expected

"""Tests for the Erie Connect value converters.

The cases below come from responses actually observed on an IQsoft water
softener: the API mixes bare numbers, strings suffixed with their unit, and
empty strings to mean "never recorded".
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from custom_components.erie_watertreatment.api import (
    parse_int,
    parse_numeric,
    parse_timestamp,
    sum_graph_values,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("358476 L", 358476.0),  # info.total_volume
        ("2930 L", 2930.0),  # dashboard.status.extra
        ("0 L", 0.0),
        (175, 175.0),  # info.nr_regenerations
        (0, 0.0),
        (97, 97.0),  # dashboard.status.percentage
        ("36", 36.0),  # settings.install_hardness
        ("12,5 L", 12.5),  # French decimal separator
        ("", None),  # value never recorded
        (None, None),
        ("unknown", None),
        (True, None),  # a boolean is not a measurement
    ],
)
def test_parse_numeric(raw, expected):
    assert parse_numeric(raw) == expected


def test_parse_int_truncates():
    assert parse_int("358476 L") == 358476
    assert parse_int("12,5 L") == 12
    assert parse_int("") is None


def test_parse_timestamp_iso():
    result = parse_timestamp("2026-08-27T13:59:39+00:00")
    assert result == datetime(2026, 8, 27, 13, 59, 39, tzinfo=UTC)
    assert result.tzinfo is not None, "Home Assistant requires an aware timestamp"


def test_parse_timestamp_zulu_suffix():
    assert parse_timestamp("2026-08-27T13:59:39Z") == datetime(2026, 8, 27, 13, 59, 39, tzinfo=UTC)


@pytest.mark.parametrize("raw", ["", None, "not a date", 42])
def test_parse_timestamp_invalid_values(raw):
    """`last_maintenance` is "" until a first service is recorded."""
    assert parse_timestamp(raw) is None


def test_sum_graph_values_day():
    payload = {"graph": [{"name": f"{hour:02d}", "y": hour} for hour in range(24)]}
    assert sum_graph_values(payload) == sum(range(24))


def test_sum_graph_values_real_month():
    """Real excerpt from graphs/month: most days are zero."""
    payload = {
        "graph": [
            {"name": "01", "y": 209},
            {"name": "02", "y": 350},
            {"name": "03", "y": 310},
            {"name": "27", "y": 70},
            {"name": "28", "y": 0},
        ]
    }
    assert sum_graph_values(payload) == 939


@pytest.mark.parametrize("payload", [None, [], {}, {"graph": None}, "error"])
def test_sum_graph_values_invalid_payload(payload):
    assert sum_graph_values(payload) is None

"""Tests for the device naming produced by the config flow."""

from __future__ import annotations

import pytest

from custom_components.erie_watertreatment.config_flow import _device_display_name


@pytest.mark.parametrize(
    ("returned", "expected"),
    [
        ("home", "Erie home"),  # real case: generic label from the cloud
        ("Softener", "Erie Softener"),
        ("  garage  ", "Erie garage"),
        ("Erie home", "Erie home"),  # no duplicated prefix
        ("erie house", "erie house"),
        ("", "Erie IQsoft"),
        (None, "Erie IQsoft"),
    ],
)
def test_device_display_name(returned, expected):
    assert _device_display_name(returned) == expected

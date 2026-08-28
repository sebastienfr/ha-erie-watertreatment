"""Tests for the guard protecting diagnostic dumps.

A dump holds appliance data: it must not be able to land inside the tracked
tree, where a careless `git add` would pick it up.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from erie_diag import DUMP_DIR_NAME, unsafe_dump_destination

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "destination",
    [
        "erie.json",
        "custom_components/leak.json",
        "tests/dump.json",
    ],
)
def test_destination_inside_repository_refused(destination):
    refusal = unsafe_dump_destination(str(ROOT / destination))
    assert refusal is not None
    assert DUMP_DIR_NAME in refusal


@pytest.mark.parametrize(
    "destination",
    [
        "/tmp/erie.json",
        f"{DUMP_DIR_NAME}/erie.json",
        f"{DUMP_DIR_NAME}/2026/erie.json",
    ],
)
def test_safe_destination_accepted(destination):
    path = destination if destination.startswith("/") else str(ROOT / destination)
    assert unsafe_dump_destination(path) is None


def test_traversing_relative_path_still_refused():
    """A roundabout path must be resolved before being judged."""
    assert unsafe_dump_destination(str(ROOT / "tools" / ".." / "erie.json")) is not None

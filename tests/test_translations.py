"""Check the consistency of the language files.

An entity without a translation shows up under a technical name in Home
Assistant, and a key present in one language but not the other goes unnoticed
until a user switches their instance to that language.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.erie_watertreatment.binary_sensor import BINARY_SENSORS
from custom_components.erie_watertreatment.sensor import SENSORS

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "erie_watertreatment"
SOURCE = COMPONENT / "strings.json"
LANGUAGES = sorted((COMPONENT / "translations").glob("*.json"))


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def key_paths(value, prefix="") -> set[str]:
    """Enumerate the paths of every leaf in a document."""
    if not isinstance(value, dict):
        return {prefix}
    paths = set()
    for key, sub_value in value.items():
        paths |= key_paths(sub_value, f"{prefix}.{key}" if prefix else key)
    return paths


def test_at_least_two_languages():
    assert {path.stem for path in LANGUAGES} >= {"en", "fr"}


@pytest.mark.parametrize("translation", LANGUAGES, ids=lambda path: path.stem)
def test_same_structure_as_source(translation):
    """Every language must cover exactly the keys of strings.json."""
    expected = key_paths(load(SOURCE))
    provided = key_paths(load(translation))

    missing = expected - provided
    unknown = provided - expected
    assert not missing, f"{translation.stem}: missing keys {sorted(missing)}"
    assert not unknown, f"{translation.stem}: unknown keys {sorted(unknown)}"


@pytest.mark.parametrize("translation", LANGUAGES, ids=lambda path: path.stem)
def test_no_empty_translation(translation):
    content = load(translation)

    def leaves(value, prefix=""):
        if isinstance(value, dict):
            for key, sub in value.items():
                yield from leaves(sub, f"{prefix}.{key}" if prefix else key)
        else:
            yield prefix, value

    for path, text in leaves(content):
        assert isinstance(text, str) and text.strip(), f"{path} is empty"


@pytest.mark.parametrize("translation", [SOURCE, *LANGUAGES], ids=lambda p: p.stem)
def test_every_entity_is_named(translation):
    """Every declared entity must have a translated name."""
    entities = load(translation)["entity"]

    for description in SENSORS:
        assert description.translation_key in entities["sensor"], (
            f"{translation.stem}: sensor {description.key} has no translation"
        )
    for description in BINARY_SENSORS:
        assert description.translation_key in entities["binary_sensor"], (
            f"{translation.stem}: binary sensor {description.key} has no translation"
        )


@pytest.mark.parametrize("translation", [SOURCE, *LANGUAGES], ids=lambda p: p.stem)
def test_enum_states_are_translated(translation):
    """Every value of an `enum` sensor must have a label."""
    entities = load(translation)["entity"]["sensor"]

    for description in SENSORS:
        if not description.options:
            continue
        states = entities[description.translation_key].get("state", {})
        for option in description.options:
            assert option in states, (
                f"{translation.stem}: state “{option}” of {description.key} is not translated"
            )

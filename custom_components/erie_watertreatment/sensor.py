"""Sensors for the Erie Water Treatment integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfMass,
    UnitOfTime,
    UnitOfVolume,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

from .api import (
    local_day_total,
    local_month_total,
    parse_int,
    parse_numeric,
    parse_timestamp,
)
from .const import (
    ATTR_RAW_STATUS,
    ATTR_REGENERATION_HISTORY,
    ATTR_WARNING_COUNT,
    ATTR_WARNINGS,
    CONF_DEVICE_NAME,
    CONF_SERIAL,
    FEATURE_GRAPHS,
    FEATURE_HARDNESS,
    FEATURE_HARDNESS_UNITS,
    FEATURE_LANGUAGE,
    FEATURE_LAST_MAINTENANCE,
    FEATURE_LAST_REGEN_INFO,
    FEATURE_NUMBER_OF_REGENS,
    FEATURE_PROGRESS_BAR,
    FEATURE_REMAINING_CAPACITY,
    FEATURE_STATUS,
    FEATURE_SYSTEM_TIME,
    FEATURE_TOTAL_VOLUME,
    HARDNESS_UNIT_DEFAULT,
    KEY_DATETIME,
    KEY_DAYS_REMAINING,
    KEY_DESCRIPTION,
    KEY_EXTRA,
    KEY_FLOW,
    KEY_HARD_UNITS,
    KEY_INSTALL_HARDNESS,
    KEY_LANGUAGE,
    KEY_LAST_MAINTENANCE,
    KEY_LAST_REGENERATION,
    KEY_META,
    KEY_NR_REGENERATIONS,
    KEY_PERCENTAGE,
    KEY_REGEN_TIME,
    KEY_SALT_USED,
    KEY_SETTINGS,
    KEY_STATUS,
    KEY_SYSTEM_TIME,
    KEY_TITLE,
    KEY_TOTAL_VOLUME,
    KEY_VALUE,
    KEY_WARNINGS,
    SENSOR_CAPACITY_PERCENTAGE,
    SENSOR_CONSUMPTION_MONTH,
    SENSOR_CONSUMPTION_TODAY,
    SENSOR_DAYS_REMAINING,
    SENSOR_DEVICE_LANGUAGE,
    SENSOR_HARDNESS_UNIT,
    SENSOR_LAST_MAINTENANCE,
    SENSOR_LAST_REGEN_PERCENTAGE,
    SENSOR_LAST_REGENERATION,
    SENSOR_REGEN_TIME,
    SENSOR_REGENERATION_COUNT,
    SENSOR_REMAINING_CAPACITY,
    SENSOR_SALT_USED_LAST,
    SENSOR_STATUS,
    SENSOR_SYSTEM_TIME,
    SENSOR_TOTAL_VOLUME,
    SENSOR_WARNING_STATE,
    SENSOR_WARNINGS,
    SENSOR_WATER_FLOW,
    SENSOR_WATER_HARDNESS,
    STATUS_KEYWORDS,
    STATUS_STATE_OTHER,
    STATUS_STATES,
    WARNING_KEYWORDS_MAINTENANCE,
    WARNING_KEYWORDS_SALT,
    WARNING_STATE_LOW_SALT,
    WARNING_STATE_MAINTENANCE,
    WARNING_STATE_NONE,
    WARNING_STATE_OTHER,
    WARNING_STATES,
)
from .coordinator import ErieData, ErieDataUpdateCoordinator
from .entity import ErieEntity, is_feature_available

# Home Assistant rejects a state longer than 255 characters: the entity would
# go into an error state as soon as several warnings are active at once.
MAX_STATE_LENGTH = 255
ELLIPSIS = "..."

# Fallback timestamp used when comparing incomplete history entries.
_OLDEST_TIMESTAMP = datetime.min.replace(tzinfo=UTC)


# --- Access to the response sub-structures ------------------------------------


def _status(data: ErieData) -> dict[str, Any]:
    status = data.dashboard.get(KEY_STATUS)
    return status if isinstance(status, dict) else {}


def _settings(data: ErieData) -> dict[str, Any]:
    settings = data.settings.get(KEY_SETTINGS)
    return settings if isinstance(settings, dict) else {}


def _meta(data: ErieData) -> dict[str, Any]:
    meta = data.dashboard.get(KEY_META)
    return meta if isinstance(meta, dict) else {}


def _latest_regeneration(data: ErieData) -> dict[str, Any]:
    """Most recent regeneration of the history.

    The order of the list returned by the API is not guaranteed, so entries
    are compared on their timestamp rather than their position; otherwise a
    change of order server-side would pin the sensor to the oldest one.
    """
    entries = [entry for entry in data.regenerations if isinstance(entry, dict)]
    if not entries:
        return {}
    return max(
        entries,
        key=lambda entry: parse_timestamp(entry.get(KEY_DATETIME)) or _OLDEST_TIMESTAMP,
    )


def _warning_descriptions(data: ErieData) -> list[str]:
    """Labels of the active warnings."""
    warnings = data.dashboard.get(KEY_WARNINGS)
    if not isinstance(warnings, list):
        return []
    return [
        str(warning[KEY_DESCRIPTION])
        for warning in warnings
        if isinstance(warning, dict) and warning.get(KEY_DESCRIPTION)
    ]


def _warning_summary(data: ErieData) -> str | None:
    """Join the active warnings, honouring the state length limit.

    The full list stays available through the `warnings` attribute, which is
    not subject to that limit.
    """
    summary = ", ".join(_warning_descriptions(data))
    if not summary:
        return None
    if len(summary) <= MAX_STATE_LENGTH:
        return summary
    return summary[: MAX_STATE_LENGTH - len(ELLIPSIS)] + ELLIPSIS


def _operating_state(data: ErieData) -> str | None:
    """Reduce the operating status to a normalised, translatable state.

    `dashboard.status.title` is a free-form English label, which cannot be
    translated as such. It is classified by keyword; anything unrecognised
    falls back to "other" rather than being dropped, and the original label
    stays readable in the `raw_status` attribute.
    """
    title = _status(data).get(KEY_TITLE)
    if not title:
        return None
    lowered = str(title).lower()
    for state, keywords in STATUS_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return state
    return STATUS_STATE_OTHER


def _warning_state(data: ErieData) -> str:
    """Reduce the warnings to a normalised, translatable state.

    The API returns free-form English labels that cannot be translated
    directly. They are classified by keyword into a few known states, which
    Home Assistant then translates through the language files. The most
    important one wins when several warnings coexist; the full detail stays
    available on the `warnings` sensor.
    """
    labels = " ".join(_warning_descriptions(data)).lower()
    if not labels:
        return WARNING_STATE_NONE
    if any(keyword in labels for keyword in WARNING_KEYWORDS_SALT):
        return WARNING_STATE_LOW_SALT
    if any(keyword in labels for keyword in WARNING_KEYWORDS_MAINTENANCE):
        return WARNING_STATE_MAINTENANCE
    return WARNING_STATE_OTHER


def _dropdown_value(container: dict[str, Any], key: str) -> str | None:
    """Current value of a multiple-choice setting.

    The API returns either {"value": "French", "list": [...]} or the value
    itself for settings that have no list.
    """
    raw = container.get(key)
    if isinstance(raw, dict):
        value = raw.get(KEY_VALUE)
        return str(value) if value is not None else None
    return str(raw) if raw is not None else None


# --- Sensor descriptions ------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ErieSensorEntityDescription(SensorEntityDescription):
    """Describes a sensor and how to extract its value."""

    value_fn: Callable[[ErieData], StateType | datetime]
    attributes_fn: Callable[[ErieData], dict[str, Any]] | None = None
    # Unit resolved at runtime, when it depends on an appliance setting
    # rather than on a constant.
    unit_fn: Callable[[ErieData], str | None] | None = None
    feature_key: str | None = None


SENSORS: tuple[ErieSensorEntityDescription, ...] = (
    ErieSensorEntityDescription(
        key=SENSOR_TOTAL_VOLUME,
        translation_key=SENSOR_TOTAL_VOLUME,
        icon="mdi:water",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
        feature_key=FEATURE_TOTAL_VOLUME,
        value_fn=lambda data: parse_numeric(data.info.get(KEY_TOTAL_VOLUME)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_WATER_FLOW,
        translation_key=SENSOR_WATER_FLOW,
        icon="mdi:waves-arrow-right",
        native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        feature_key=KEY_FLOW,
        value_fn=lambda data: parse_numeric(data.flow.get(KEY_FLOW)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_REMAINING_CAPACITY,
        translation_key=SENSOR_REMAINING_CAPACITY,
        icon="mdi:water-percent",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        state_class=SensorStateClass.MEASUREMENT,
        feature_key=FEATURE_REMAINING_CAPACITY,
        value_fn=lambda data: parse_numeric(_status(data).get(KEY_EXTRA)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_CAPACITY_PERCENTAGE,
        translation_key=SENSOR_CAPACITY_PERCENTAGE,
        icon="mdi:gauge",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        feature_key=FEATURE_PROGRESS_BAR,
        value_fn=lambda data: parse_int(_status(data).get(KEY_PERCENTAGE)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_DAYS_REMAINING,
        translation_key=SENSOR_DAYS_REMAINING,
        icon="mdi:calendar-clock",
        native_unit_of_measurement=UnitOfTime.DAYS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: parse_int(_status(data).get(KEY_DAYS_REMAINING)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_STATUS,
        translation_key=SENSOR_STATUS,
        icon="mdi:state-machine",
        device_class=SensorDeviceClass.ENUM,
        options=list(STATUS_STATES),
        feature_key=FEATURE_STATUS,
        value_fn=_operating_state,
        attributes_fn=lambda data: {ATTR_RAW_STATUS: _status(data).get(KEY_TITLE)},
    ),
    ErieSensorEntityDescription(
        key=SENSOR_LAST_REGENERATION,
        translation_key=SENSOR_LAST_REGENERATION,
        icon="mdi:recycle",
        device_class=SensorDeviceClass.TIMESTAMP,
        feature_key=FEATURE_LAST_REGEN_INFO,
        value_fn=lambda data: parse_timestamp(data.info.get(KEY_LAST_REGENERATION)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_LAST_MAINTENANCE,
        translation_key=SENSOR_LAST_MAINTENANCE,
        icon="mdi:wrench-clock",
        device_class=SensorDeviceClass.TIMESTAMP,
        feature_key=FEATURE_LAST_MAINTENANCE,
        # Empty string when no maintenance has ever been recorded: the entity
        # must then read "unknown" rather than an empty value.
        value_fn=lambda data: parse_timestamp(data.info.get(KEY_LAST_MAINTENANCE)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_REGENERATION_COUNT,
        translation_key=SENSOR_REGENERATION_COUNT,
        icon="mdi:counter",
        state_class=SensorStateClass.TOTAL_INCREASING,
        feature_key=FEATURE_NUMBER_OF_REGENS,
        value_fn=lambda data: parse_int(data.info.get(KEY_NR_REGENERATIONS)),
        attributes_fn=lambda data: {
            ATTR_REGENERATION_HISTORY: [
                {
                    KEY_DATETIME: entry.get(KEY_DATETIME),
                    KEY_SALT_USED: entry.get(KEY_SALT_USED),
                    KEY_PERCENTAGE: entry.get(KEY_PERCENTAGE),
                }
                for entry in data.regenerations
                if isinstance(entry, dict)
            ]
        },
    ),
    ErieSensorEntityDescription(
        key=SENSOR_SALT_USED_LAST,
        translation_key=SENSOR_SALT_USED_LAST,
        icon="mdi:shaker-outline",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: parse_numeric(_latest_regeneration(data).get(KEY_SALT_USED)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_LAST_REGEN_PERCENTAGE,
        translation_key=SENSOR_LAST_REGEN_PERCENTAGE,
        icon="mdi:percent-outline",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: parse_int(_latest_regeneration(data).get(KEY_PERCENTAGE)),
    ),
    # Aggregated consumption: deliberately without a device class, so they are
    # not offered to the Energy dashboard where they would duplicate
    # `total_volume` and cause double counting.
    ErieSensorEntityDescription(
        key=SENSOR_CONSUMPTION_TODAY,
        translation_key=SENSOR_CONSUMPTION_TODAY,
        icon="mdi:water-check",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        state_class=SensorStateClass.TOTAL,
        feature_key=FEATURE_GRAPHS,
        value_fn=lambda data: local_day_total(
            data.graph_previous_day, data.graph_day, data.utc_offset_hours
        ),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_CONSUMPTION_MONTH,
        translation_key=SENSOR_CONSUMPTION_MONTH,
        icon="mdi:calendar-month",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        state_class=SensorStateClass.TOTAL,
        feature_key=FEATURE_GRAPHS,
        value_fn=lambda data: local_month_total(
            data.graph_month,
            data.graph_month_spill,
            data.graph_month_closing,
            data.utc_offset_hours,
        ),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_WARNING_STATE,
        translation_key=SENSOR_WARNING_STATE,
        icon="mdi:alert-decagram-outline",
        device_class=SensorDeviceClass.ENUM,
        options=list(WARNING_STATES),
        value_fn=_warning_state,
    ),
    ErieSensorEntityDescription(
        key=SENSOR_WARNINGS,
        translation_key=SENSOR_WARNINGS,
        icon="mdi:alert-circle-outline",
        value_fn=_warning_summary,
        attributes_fn=lambda data: {
            ATTR_WARNINGS: _warning_descriptions(data),
            ATTR_WARNING_COUNT: len(_warning_descriptions(data)),
        },
    ),
    ErieSensorEntityDescription(
        key=SENSOR_WATER_HARDNESS,
        translation_key=SENSOR_WATER_HARDNESS,
        icon="mdi:water-opacity",
        # The appliance may be set to French or German degrees, or to PPM:
        # pinning the unit would show a correct value with a wrong unit.
        native_unit_of_measurement=HARDNESS_UNIT_DEFAULT,
        unit_fn=lambda data: _dropdown_value(_settings(data), KEY_HARD_UNITS),
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        feature_key=FEATURE_HARDNESS,
        value_fn=lambda data: parse_numeric(_settings(data).get(KEY_INSTALL_HARDNESS)),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_HARDNESS_UNIT,
        translation_key=SENSOR_HARDNESS_UNIT,
        icon="mdi:ruler",
        entity_category=EntityCategory.DIAGNOSTIC,
        feature_key=FEATURE_HARDNESS_UNITS,
        value_fn=lambda data: _dropdown_value(_settings(data), KEY_HARD_UNITS),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_SYSTEM_TIME,
        translation_key=SENSOR_SYSTEM_TIME,
        icon="mdi:clock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        feature_key=FEATURE_SYSTEM_TIME,
        value_fn=lambda data: _settings(data).get(KEY_SYSTEM_TIME),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_REGEN_TIME,
        translation_key=SENSOR_REGEN_TIME,
        icon="mdi:clock-start",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _meta(data).get(KEY_REGEN_TIME),
    ),
    ErieSensorEntityDescription(
        key=SENSOR_DEVICE_LANGUAGE,
        translation_key=SENSOR_DEVICE_LANGUAGE,
        icon="mdi:translate",
        entity_category=EntityCategory.DIAGNOSTIC,
        feature_key=FEATURE_LANGUAGE,
        value_fn=lambda data: _dropdown_value(_settings(data), KEY_LANGUAGE),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create the sensors supported by the appliance."""
    coordinator: ErieDataUpdateCoordinator = entry.runtime_data
    serial = entry.data[CONF_SERIAL]
    device_name = entry.data[CONF_DEVICE_NAME]

    async_add_entities(
        ErieSensor(coordinator, description, serial, device_name)
        for description in SENSORS
        if is_feature_available(coordinator.features, description.feature_key)
    )


class ErieSensor(ErieEntity, SensorEntity):
    """Sensor fed by the Erie Connect coordinator."""

    entity_description: ErieSensorEntityDescription

    @property
    def native_value(self) -> StateType | datetime:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Sensor unit, possibly read from the appliance settings."""
        if self.entity_description.unit_fn is not None:
            unit = self.entity_description.unit_fn(self.coordinator.data)
            if unit:
                return unit
        return self.entity_description.native_unit_of_measurement

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator.data)

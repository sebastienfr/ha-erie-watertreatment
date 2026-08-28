"""Binary sensors for the Erie Water Treatment integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ATTR_WARNINGS,
    BINARY_SENSOR_HOLIDAY_MODE,
    BINARY_SENSOR_LOW_SALT,
    BINARY_SENSOR_MAINTENANCE_ALARM_ENABLED,
    BINARY_SENSOR_MAINTENANCE_REQUIRED,
    BINARY_SENSOR_PROBLEM,
    BINARY_SENSOR_SALT_ALARM_ENABLED,
    CONF_DEVICE_NAME,
    CONF_SERIAL,
    FEATURE_HOLIDAY_TOGGLE,
    FEATURE_MAINTENANCE_ALARM,
    FEATURE_SALT_ALARM,
    KEY_DESCRIPTION,
    KEY_HOLIDAY_MODE,
    KEY_NOTIFICATIONS,
    KEY_WARNINGS,
    WARNING_KEYWORDS_MAINTENANCE,
    WARNING_KEYWORDS_SALT,
)
from .coordinator import ErieData, ErieDataUpdateCoordinator
from .entity import ErieEntity, is_feature_available

NOTIFICATION_SALT_ALARM = "salt_alarm"
NOTIFICATION_MAINTENANCE = "maintenance"


def _warning_descriptions(data: ErieData) -> list[str]:
    warnings = data.dashboard.get(KEY_WARNINGS)
    if not isinstance(warnings, list):
        return []
    return [
        str(warning[KEY_DESCRIPTION])
        for warning in warnings
        if isinstance(warning, dict) and warning.get(KEY_DESCRIPTION)
    ]


def _has_warning(data: ErieData, keywords: tuple[str, ...]) -> bool:
    """Look for a keyword across every warning.

    The original implementation only inspected the first warning, so a salt
    alert arriving in second position went unnoticed.
    """
    descriptions = " ".join(_warning_descriptions(data)).lower()
    return any(keyword in descriptions for keyword in keywords)


def _notifications(data: ErieData) -> dict[str, Any]:
    notifications = data.settings.get(KEY_NOTIFICATIONS)
    return notifications if isinstance(notifications, dict) else {}


@dataclass(frozen=True, kw_only=True)
class ErieBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describes a binary sensor and how it is evaluated."""

    value_fn: Callable[[ErieData], bool | None]
    attributes_fn: Callable[[ErieData], dict[str, Any]] | None = None
    feature_key: str | None = None


BINARY_SENSORS: tuple[ErieBinarySensorEntityDescription, ...] = (
    ErieBinarySensorEntityDescription(
        key=BINARY_SENSOR_LOW_SALT,
        translation_key=BINARY_SENSOR_LOW_SALT,
        icon="mdi:shaker-outline",
        device_class=BinarySensorDeviceClass.PROBLEM,
        feature_key=FEATURE_SALT_ALARM,
        value_fn=lambda data: _has_warning(data, WARNING_KEYWORDS_SALT),
    ),
    ErieBinarySensorEntityDescription(
        key=BINARY_SENSOR_MAINTENANCE_REQUIRED,
        translation_key=BINARY_SENSOR_MAINTENANCE_REQUIRED,
        icon="mdi:wrench",
        device_class=BinarySensorDeviceClass.PROBLEM,
        feature_key=FEATURE_MAINTENANCE_ALARM,
        value_fn=lambda data: _has_warning(data, WARNING_KEYWORDS_MAINTENANCE),
    ),
    ErieBinarySensorEntityDescription(
        key=BINARY_SENSOR_PROBLEM,
        translation_key=BINARY_SENSOR_PROBLEM,
        icon="mdi:alert",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda data: bool(_warning_descriptions(data)),
        attributes_fn=lambda data: {ATTR_WARNINGS: _warning_descriptions(data)},
    ),
    ErieBinarySensorEntityDescription(
        key=BINARY_SENSOR_HOLIDAY_MODE,
        translation_key=BINARY_SENSOR_HOLIDAY_MODE,
        icon="mdi:beach",
        feature_key=FEATURE_HOLIDAY_TOGGLE,
        value_fn=lambda data: _as_bool(data.dashboard.get(KEY_HOLIDAY_MODE)),
    ),
    ErieBinarySensorEntityDescription(
        key=BINARY_SENSOR_SALT_ALARM_ENABLED,
        translation_key=BINARY_SENSOR_SALT_ALARM_ENABLED,
        icon="mdi:bell-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        feature_key=FEATURE_SALT_ALARM,
        value_fn=lambda data: _as_bool(_notifications(data).get(NOTIFICATION_SALT_ALARM)),
    ),
    ErieBinarySensorEntityDescription(
        key=BINARY_SENSOR_MAINTENANCE_ALARM_ENABLED,
        translation_key=BINARY_SENSOR_MAINTENANCE_ALARM_ENABLED,
        icon="mdi:bell-ring-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        feature_key=FEATURE_MAINTENANCE_ALARM,
        value_fn=lambda data: _as_bool(_notifications(data).get(NOTIFICATION_MAINTENANCE)),
    ),
)


def _as_bool(value: Any) -> bool | None:
    """Convert an API value into a boolean, None when absent."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes", "on")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create the binary sensors supported by the appliance."""
    coordinator: ErieDataUpdateCoordinator = entry.runtime_data
    serial = entry.data[CONF_SERIAL]
    device_name = entry.data[CONF_DEVICE_NAME]

    async_add_entities(
        ErieBinarySensor(coordinator, description, serial, device_name)
        for description in BINARY_SENSORS
        if is_feature_available(coordinator.features, description.feature_key)
    )


class ErieBinarySensor(ErieEntity, BinarySensorEntity):
    """Binary sensor fed by the Erie Connect coordinator."""

    entity_description: ErieBinarySensorEntityDescription

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator.data)

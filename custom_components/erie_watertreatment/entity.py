"""Base class shared by all Erie Water Treatment entities."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DEFAULT_MODEL,
    DOMAIN,
    FEATURE_AVAILABLE_KEY,
    KEY_FEATURE,
    KEY_SOFTWARE,
    MANUFACTURER,
)
from .coordinator import ErieDataUpdateCoordinator


class ErieEntity(CoordinatorEntity[ErieDataUpdateCoordinator]):
    """Entity bound to the water softener, carrying its device identity."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ErieDataUpdateCoordinator,
        description: EntityDescription,
        serial: str,
        device_name: str,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._serial = serial
        self._attr_unique_id = f"{serial}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            manufacturer=MANUFACTURER,
            model=DEFAULT_MODEL,
            name=device_name,
            serial_number=serial,
            sw_version=self._software_version(),
        )

    def _software_version(self) -> str | None:
        """Firmware version as exposed by the API.

        The field arrives with a leading space (" 74360 A03 D02"); it is
        trimmed so it reads correctly on the device page.
        """
        software = self.coordinator.data.info.get(KEY_SOFTWARE)
        return software.strip() if isinstance(software, str) and software.strip() else None

    @property
    def available(self) -> bool:
        """Entity availability follows the coordinator."""
        return super().available and self.coordinator.data is not None


def is_feature_available(features: dict[str, Any], feature_key: str | None) -> bool:
    """Tell whether the appliance advertises support for a capability.

    The `features` endpoint returns {"feature": {"flow": "available", ...}}.
    When no usable response is available, every entity is created: a spurious
    entity is preferable to a missing reading.
    """
    if not feature_key or not features:
        return True
    declared = features.get(KEY_FEATURE)
    if not isinstance(declared, dict) or feature_key not in declared:
        return True
    return declared.get(feature_key) == FEATURE_AVAILABLE_KEY

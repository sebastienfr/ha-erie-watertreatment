"""Minimal stand-ins for the Home Assistant modules.

They make it possible to import and exercise the integration outside a Home
Assistant instance: the unit tests and `erie_selftest.py` can check the client
and the value extractors without installing the Home Assistant core (several
hundred megabytes of dependencies).

Only the symbols the integration actually uses are provided. A missing symbol
raises an explicit import error, which signals that the integration started
depending on an additional API.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import datetime
from types import ModuleType
from typing import Any

PERCENTAGE = "%"


class _Subscriptable:
    """Base accepting the generic notation `Class[TypeParam]`."""

    def __class_getitem__(cls, _item: Any) -> type:
        return cls


class SensorDeviceClass:
    WATER = "water"
    VOLUME_FLOW_RATE = "volume_flow_rate"
    DURATION = "duration"
    TIMESTAMP = "timestamp"
    WEIGHT = "weight"
    ENUM = "enum"


class SensorStateClass:
    MEASUREMENT = "measurement"
    TOTAL = "total"
    TOTAL_INCREASING = "total_increasing"


class BinarySensorDeviceClass:
    PROBLEM = "problem"


class EntityCategory:
    DIAGNOSTIC = "diagnostic"
    CONFIG = "config"


class UnitOfVolume:
    LITERS = "L"


class UnitOfVolumeFlowRate:
    LITERS_PER_MINUTE = "L/min"


class UnitOfMass:
    GRAMS = "g"


class UnitOfTime:
    DAYS = "d"


class Platform:
    SENSOR = "sensor"
    BINARY_SENSOR = "binary_sensor"


CONF_EMAIL = "email"
CONF_PASSWORD = "password"


@dataclass(frozen=True, kw_only=True)
class EntityDescription:
    """Mirrors the description fields used by the integration."""

    key: str
    translation_key: str | None = None
    icon: str | None = None
    name: Any = None
    device_class: str | None = None
    entity_category: str | None = None
    entity_registry_enabled_default: bool = True


@dataclass(frozen=True, kw_only=True)
class SensorEntityDescription(EntityDescription):
    native_unit_of_measurement: str | None = None
    state_class: str | None = None
    suggested_display_precision: int | None = None
    options: list[str] | None = None


@dataclass(frozen=True, kw_only=True)
class BinarySensorEntityDescription(EntityDescription):
    pass


class _Entity:
    """Minimal entity: carries its description and identity."""

    entity_description: EntityDescription
    _attr_has_entity_name = False
    _attr_unique_id: str | None = None
    _attr_device_info: Any = None

    @property
    def available(self) -> bool:
        return True


class SensorEntity(_Entity):
    pass


class BinarySensorEntity(_Entity):
    pass


class DataUpdateCoordinator(_Subscriptable):
    """Dummy coordinator holding the latest data set."""

    def __init__(self, hass: Any, logger: Any, **kwargs: Any) -> None:
        self.hass = hass
        self.logger = logger
        self.name = kwargs.get("name")
        self.update_interval = kwargs.get("update_interval")
        self.config_entry = kwargs.get("config_entry")
        self.data: Any = None

    async def async_config_entry_first_refresh(self) -> None:
        self.data = await self._async_update_data()

    async def async_refresh(self) -> None:
        self.data = await self._async_update_data()

    async def _async_update_data(self) -> Any:
        raise NotImplementedError


class CoordinatorEntity(_Entity, _Subscriptable):
    def __init__(self, coordinator: Any) -> None:
        self.coordinator = coordinator


class UpdateFailed(Exception):
    pass


class ConfigEntryAuthFailed(Exception):
    pass


class ConfigEntryNotReady(Exception):
    pass


class ConfigEntryError(Exception):
    pass


class ConfigEntry(_Subscriptable):
    def __init__(self, data: dict[str, Any] | None = None) -> None:
        self.data = data or {}
        self.runtime_data: Any = None


class ConfigFlow(_Subscriptable):
    def __init_subclass__(cls, **kwargs: Any) -> None:
        # Home Assistant passes `domain=`; it is simply ignored here.
        super().__init_subclass__()


class ConfigFlowResult(dict):
    pass


class DeviceInfo(dict):
    pass


class HomeAssistant:
    pass


class SelectSelectorMode:
    DROPDOWN = "dropdown"
    LIST = "list"


class SelectOptionDict(dict):
    def __init__(self, value: str, label: str) -> None:
        super().__init__(value=value, label=label)


class SelectSelectorConfig:
    def __init__(self, **kwargs: Any) -> None:
        self.config = kwargs


class SelectSelector:
    def __init__(self, config: Any = None) -> None:
        self.config = config

    def __call__(self, value: Any) -> Any:
        return value


class TextSelectorType:
    EMAIL = "email"
    PASSWORD = "password"


class TextSelectorConfig:
    def __init__(self, **kwargs: Any) -> None:
        self.config = kwargs


class TextSelector:
    def __init__(self, config: Any = None) -> None:
        self.config = config

    def __call__(self, value: Any) -> Any:
        return value


def async_get_clientsession(_hass: Any) -> Any:
    raise RuntimeError("No aiohttp session outside Home Assistant")


def _dt_now() -> datetime:
    return datetime.now().astimezone()


def _module(name: str, **symbols: Any) -> ModuleType:
    module = ModuleType(name)
    for key, value in symbols.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def install() -> None:
    """Register the stand-ins in sys.modules, only when needed."""
    if "homeassistant" in sys.modules:
        return

    _module("homeassistant")
    _module("homeassistant.components")
    _module(
        "homeassistant.components.sensor",
        SensorDeviceClass=SensorDeviceClass,
        SensorEntity=SensorEntity,
        SensorEntityDescription=SensorEntityDescription,
        SensorStateClass=SensorStateClass,
    )
    _module(
        "homeassistant.components.binary_sensor",
        BinarySensorDeviceClass=BinarySensorDeviceClass,
        BinarySensorEntity=BinarySensorEntity,
        BinarySensorEntityDescription=BinarySensorEntityDescription,
    )
    _module(
        "homeassistant.config_entries",
        ConfigEntry=ConfigEntry,
        ConfigFlow=ConfigFlow,
        ConfigFlowResult=ConfigFlowResult,
    )
    _module(
        "homeassistant.const",
        PERCENTAGE=PERCENTAGE,
        CONF_EMAIL=CONF_EMAIL,
        CONF_PASSWORD=CONF_PASSWORD,
        EntityCategory=EntityCategory,
        Platform=Platform,
        UnitOfMass=UnitOfMass,
        UnitOfTime=UnitOfTime,
        UnitOfVolume=UnitOfVolume,
        UnitOfVolumeFlowRate=UnitOfVolumeFlowRate,
    )
    _module("homeassistant.core", HomeAssistant=HomeAssistant, callback=lambda func: func)
    _module(
        "homeassistant.exceptions",
        ConfigEntryAuthFailed=ConfigEntryAuthFailed,
        ConfigEntryError=ConfigEntryError,
        ConfigEntryNotReady=ConfigEntryNotReady,
    )
    _module("homeassistant.helpers")
    _module(
        "homeassistant.helpers.aiohttp_client",
        async_get_clientsession=async_get_clientsession,
    )
    _module("homeassistant.helpers.device_registry", DeviceInfo=DeviceInfo)
    _module("homeassistant.helpers.entity", EntityDescription=EntityDescription)
    _module("homeassistant.helpers.entity_platform", AddEntitiesCallback=object)
    _module(
        "homeassistant.helpers.selector",
        SelectOptionDict=SelectOptionDict,
        SelectSelector=SelectSelector,
        SelectSelectorConfig=SelectSelectorConfig,
        SelectSelectorMode=SelectSelectorMode,
        TextSelector=TextSelector,
        TextSelectorConfig=TextSelectorConfig,
        TextSelectorType=TextSelectorType,
    )
    _module("homeassistant.helpers.typing", StateType=Any)
    _module(
        "homeassistant.helpers.update_coordinator",
        CoordinatorEntity=CoordinatorEntity,
        DataUpdateCoordinator=DataUpdateCoordinator,
        UpdateFailed=UpdateFailed,
    )
    _module("homeassistant.util")
    _module("homeassistant.util.dt", now=_dt_now)

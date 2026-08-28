"""Home Assistant integration for Erie IQsoft water softeners (Erie Connect)."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ErieAuthError, ErieConnectClient, ErieDevice, ErieError
from .const import CONF_DEVICE_ID, CONF_DEVICE_NAME, CONF_SERIAL
from .coordinator import ErieDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

type ErieConfigEntry = ConfigEntry[ErieDataUpdateCoordinator]

# Version 1.x stored credentials under prefixed keys (`_conf_email`,
# `_conf_device_id`...). Since the domain has not changed, a HACS upgrade keeps
# the existing entry: it is detected here so a clear instruction is shown
# instead of a raw traceback.
REQUIRED_KEYS = (CONF_EMAIL, CONF_PASSWORD, CONF_DEVICE_ID, CONF_SERIAL)


async def async_setup_entry(hass: HomeAssistant, entry: ErieConfigEntry) -> bool:
    """Set up the integration from a config entry."""
    if any(key not in entry.data for key in REQUIRED_KEYS):
        raise ConfigEntryError(
            "This entry was created by an earlier version of the integration. "
            "Remove it and add “Erie Water Treatment” again to re-enter your "
            "credentials."
        )

    client = ErieConnectClient(
        session=async_get_clientsession(hass),
        email=entry.data[CONF_EMAIL],
        password=entry.data[CONF_PASSWORD],
        device=ErieDevice(
            id=entry.data[CONF_DEVICE_ID],
            name=entry.data.get(CONF_DEVICE_NAME, ""),
        ),
    )

    coordinator = ErieDataUpdateCoordinator(hass, entry, client)

    try:
        await coordinator.async_load_features()
    except ErieAuthError as error:
        raise ConfigEntryAuthFailed(str(error)) from error
    except ErieError as error:
        raise ConfigEntryNotReady(str(error)) from error

    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    # Platforms are forwarded in a single call: iterating over them while
    # passing the full list would create every entity twice.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ErieConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.client.async_logout()
    return unloaded


async def _async_update_listener(hass: HomeAssistant, entry: ErieConfigEntry) -> None:
    """Reload the integration when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)

"""Config flow for the Erie Water Treatment integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    ENDPOINT_INFO,
    ErieApiError,
    ErieAuthError,
    ErieConnectClient,
    ErieConnectionError,
    ErieDevice,
)
from .const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_SERIAL,
    DEVICE_NAME_FALLBACK,
    DEVICE_NAME_PREFIX,
    DOMAIN,
    KEY_SERIAL,
)

_LOGGER = logging.getLogger(__name__)

ERROR_INVALID_AUTH = "invalid_auth"
ERROR_CANNOT_CONNECT = "cannot_connect"
ERROR_NO_DEVICE = "no_device"
ERROR_UNKNOWN = "unknown"

ABORT_NO_NEW_DEVICE = "no_new_device"

STEP_USER = "user"
STEP_SELECT_DEVICE = "select_device"
STEP_REAUTH_CONFIRM = "reauth_confirm"

CREDENTIALS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
        ),
    }
)


class ErieConfigFlow(ConfigFlow, domain=DOMAIN):
    """Walk the user through setting up their water softener."""

    VERSION = 1

    def __init__(self) -> None:
        self._client: ErieConnectClient | None = None
        self._credentials: dict[str, str] = {}
        self._devices: list[ErieDevice] = []

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the Erie Connect credentials and validate the connection."""
        errors: dict[str, str] = {}

        if user_input is not None:
            error = await self._async_connect(user_input[CONF_EMAIL], user_input[CONF_PASSWORD])
            if error is None:
                self._credentials = dict(user_input)
                return await self._async_continue_with_devices()
            errors["base"] = error

        return self.async_show_form(
            step_id=STEP_USER, data_schema=CREDENTIALS_SCHEMA, errors=errors
        )

    async def async_step_select_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick a softener when the account drives several.

        Each appliance gets its own config entry, so the integration can be
        added as many times as there are premises.
        """
        if user_input is not None:
            device_id = int(user_input[CONF_DEVICE_ID])
            chosen = next((device for device in self._devices if device.id == device_id), None)
            if chosen is not None:
                return await self._async_create_entry_for(chosen)

        options = [
            SelectOptionDict(
                value=str(device.id),
                label=device.name or f"{DEVICE_NAME_FALLBACK} ({device.id})",
            )
            for device in self._devices
        ]

        return self.async_show_form(
            step_id=STEP_SELECT_DEVICE,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE_ID): SelectSelector(
                        SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                    )
                }
            ),
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start re-authentication when the cloud rejects the session."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for fresh credentials for an existing entry."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()

        if user_input is not None:
            error = await self._async_connect(user_input[CONF_EMAIL], user_input[CONF_PASSWORD])
            if error is None:
                identity, error = await self._async_identify(reauth_entry.data.get(CONF_DEVICE_ID))
                if error is None and identity is not None:
                    # Without this check, signing back in with a different
                    # account would replace the serial number without changing
                    # the unique_id: entities would be recreated and the old
                    # ones left orphaned.
                    await self.async_set_unique_id(identity[CONF_SERIAL])
                    self._abort_if_unique_id_mismatch()
                    return self.async_update_reload_and_abort(
                        reauth_entry, data_updates={**user_input, **identity}
                    )
            errors["base"] = error or ERROR_UNKNOWN

        return self.async_show_form(
            step_id=STEP_REAUTH_CONFIRM,
            data_schema=self.add_suggested_values_to_schema(
                CREDENTIALS_SCHEMA, {CONF_EMAIL: reauth_entry.data.get(CONF_EMAIL)}
            ),
            errors=errors,
        )

    # --- Internal steps -------------------------------------------------------

    async def _async_connect(self, email: str, password: str) -> str | None:
        """Authenticate the account and remember its water softeners."""
        client = ErieConnectClient(
            session=async_get_clientsession(self.hass), email=email, password=password
        )
        try:
            await client.async_login()
            self._devices = await client.async_get_devices()
        except ErieAuthError:
            return ERROR_INVALID_AUTH
        except ErieConnectionError:
            return ERROR_CANNOT_CONNECT
        except ErieApiError:
            return ERROR_NO_DEVICE
        except Exception:
            _LOGGER.exception("Unexpected error during setup")
            return ERROR_UNKNOWN

        self._client = client
        return None

    async def _async_continue_with_devices(self) -> ConfigFlowResult:
        """Configure straight away, or offer a choice when several exist."""
        configured = {entry.data.get(CONF_DEVICE_ID) for entry in self._async_current_entries()}
        available = [device for device in self._devices if device.id not in configured]

        if not available:
            return self.async_abort(reason=ABORT_NO_NEW_DEVICE)

        self._devices = available
        if len(available) == 1:
            return await self._async_create_entry_for(available[0])
        return await self.async_step_select_device()

    async def _async_create_entry_for(self, device: ErieDevice) -> ConfigFlowResult:
        """Create the config entry matching one water softener."""
        identity, error = await self._async_identify(device.id)
        if error is not None or identity is None:
            return self.async_show_form(
                step_id=STEP_USER,
                data_schema=CREDENTIALS_SCHEMA,
                errors={"base": error or ERROR_UNKNOWN},
            )

        # The serial number identifies the hardware more reliably than the
        # device id handed out by the cloud.
        await self.async_set_unique_id(identity[CONF_SERIAL])
        self._abort_if_unique_id_configured()

        return self.async_create_entry(
            title=identity[CONF_DEVICE_NAME], data={**self._credentials, **identity}
        )

    async def _async_identify(
        self, device_id: int | None
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Read the serial number of the designated appliance."""
        if self._client is None:
            return None, ERROR_UNKNOWN

        device = next((candidate for candidate in self._devices if candidate.id == device_id), None)
        if device is None:
            if not self._devices:
                return None, ERROR_NO_DEVICE
            device = self._devices[0]

        self._client.select_device(device)
        try:
            info = await self._client.async_get_endpoint(ENDPOINT_INFO)
        except ErieAuthError:
            return None, ERROR_INVALID_AUTH
        except ErieConnectionError:
            return None, ERROR_CANNOT_CONNECT
        except ErieApiError:
            return None, ERROR_NO_DEVICE

        serial = info.get(KEY_SERIAL) if isinstance(info, dict) else None
        return {
            CONF_DEVICE_ID: device.id,
            CONF_DEVICE_NAME: _device_display_name(device.name),
            # Without a serial number, the cloud device id is the fallback.
            CONF_SERIAL: str(serial or device.id),
        }, None


def _device_display_name(name: str | None) -> str:
    """Build a device name that stands out in Home Assistant.

    The cloud returns the label chosen in the mobile application, often a
    generic one ("home"). The prefix marks where the device comes from and
    avoids `sensor.home_*` entities, indistinguishable from other integrations.
    """
    label = (name or "").strip()
    if not label:
        return DEVICE_NAME_FALLBACK
    if label.lower().startswith(DEVICE_NAME_PREFIX.lower()):
        return label
    return f"{DEVICE_NAME_PREFIX} {label}"

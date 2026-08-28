#!/usr/bin/env python3
"""End-to-end check of the integration, without installing Home Assistant.

The script drives the real client and the real coordinator against the Erie
Connect cloud, then prints the exact list of entities Home Assistant will
create, with their value, unit and classes. It validates a change before
anything is deployed to a live instance.

Usage: make selftest   (or python3 tools/erie_selftest.py)
Requires a .env file holding ERIE_EMAIL and ERIE_PASSWORD.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import ha_stubs

ha_stubs.install()

import aiohttp
from erie_diag import (
    BLUE,
    DIM,
    GREEN,
    RED,
    RESET,
    YELLOW,
    fail,
    ok,
    resolve_credentials,
    step,
)

from custom_components.erie_watertreatment.api import (
    ENDPOINT_INFO,
    ErieConnectClient,
    ErieError,
)
from custom_components.erie_watertreatment.binary_sensor import BINARY_SENSORS
from custom_components.erie_watertreatment.const import KEY_SERIAL
from custom_components.erie_watertreatment.coordinator import (
    ErieDataUpdateCoordinator,
)
from custom_components.erie_watertreatment.entity import is_feature_available
from custom_components.erie_watertreatment.sensor import SENSORS

ENV_FILE = str(ROOT / ".env")
ENTITY_COLUMN = 34
VALUE_COLUMN = 26


def render(value) -> str:
    if value is None:
        return f"{DIM}unknown{RESET}"
    if isinstance(value, bool):
        return f"{GREEN}on{RESET}" if value else "off"
    return str(value)


def print_platform(descriptions, data, features, platform):
    """Print one platform's entities, flagging those left out."""
    created = skipped = 0
    for description in descriptions:
        if not is_feature_available(features, description.feature_key):
            skipped += 1
            print(
                f"  {DIM}{platform}.{description.key:<{ENTITY_COLUMN}} "
                f"not supported by the appliance{RESET}"
            )
            continue

        created += 1
        value = description.value_fn(data)
        unit = getattr(description, "native_unit_of_measurement", None) or ""
        classes = " ".join(
            item
            for item in (
                getattr(description, "device_class", None),
                getattr(description, "state_class", None),
                getattr(description, "entity_category", None),
            )
            if item
        )
        name = f"{platform}.{description.key}"
        shown = f"{render(value)} {unit}".strip()
        print(f"  {name:<{ENTITY_COLUMN}} {shown:<{VALUE_COLUMN}} {DIM}{classes}{RESET}")
    return created, skipped


async def run() -> int:
    email, password = resolve_credentials(ENV_FILE)

    async with aiohttp.ClientSession() as session:
        client = ErieConnectClient(session=session, email=email, password=password)

        step("Signing in and selecting the appliance")
        try:
            await client.async_login()
            device = await client.async_select_first_device()
            info = await client.async_get_endpoint(ENDPOINT_INFO)
        except ErieError as error:
            fail(f"Failed: {error}")
            return 1

        serial = (info or {}).get(KEY_SERIAL) or str(device.id)
        ok(f"Appliance “{device.name}” (serial {serial})")

        step("Full coordinator cycle")
        coordinator = ErieDataUpdateCoordinator(hass=None, entry=None, client=client)
        try:
            features = await coordinator.async_load_features()
            await coordinator.async_config_entry_first_refresh()
        except Exception as error:
            fail(f"The coordinator failed: {error}")
            return 1

        data = coordinator.data
        declared = len((features or {}).get("feature", {}))
        ok(f"Data retrieved ({declared} capabilities advertised by the appliance)")

        print(f"\n{BLUE}=== Entities Home Assistant will create ==={RESET}")
        sensors, skipped_sensors = print_platform(SENSORS, data, features, "sensor")
        print()
        binaries, skipped_binaries = print_platform(BINARY_SENSORS, data, features, "binary_sensor")

        total = sensors + binaries
        skipped = skipped_sensors + skipped_binaries

        print()
        ok(f"{total} entities will be created ({sensors} sensors, {binaries} binary)")
        if skipped:
            print(f"{YELLOW}[!]{RESET}  {skipped} entity(ies) skipped by advertised capabilities")

        without_value = [
            f"{'sensor' if description in SENSORS else 'binary_sensor'}.{description.key}"
            for description in (*SENSORS, *BINARY_SENSORS)
            if is_feature_available(features, description.feature_key)
            and description.value_fn(data) is None
        ]
        if without_value:
            print(f"{YELLOW}[!]{RESET}  No value yet: {', '.join(without_value)}")

        await client.async_logout()

    return 0


def main() -> int:
    try:
        return asyncio.run(run())
    except KeyboardInterrupt:
        print(f"\n{RED}Interrupted{RESET}")
        return 130


if __name__ == "__main__":
    sys.exit(main())

"""Data update coordinator for Erie Connect."""

from __future__ import annotations

import asyncio
import logging
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    ENDPOINT_DASHBOARD,
    ENDPOINT_FEATURES,
    ENDPOINT_FLOW,
    ENDPOINT_INFO,
    ENDPOINT_REGENERATIONS,
    ENDPOINT_SETTINGS,
    ErieApiError,
    ErieAuthError,
    ErieConnectClient,
    ErieError,
)
from .const import DOMAIN, SCAN_INTERVAL, SLOW_UPDATE_CYCLES

_LOGGER = logging.getLogger(__name__)


@dataclass
class ErieData:
    """Snapshot of the water softener data.

    The `info`, `dashboard`, `flow` and day graph fields are refreshed on every
    cycle — the day graph feeds `consumption_today`, which has to keep up with
    the counter `info` carries. The others are refreshed periodically (see
    SLOW_UPDATE_CYCLES).
    """

    info: dict[str, Any] = field(default_factory=dict)
    dashboard: dict[str, Any] = field(default_factory=dict)
    flow: dict[str, Any] = field(default_factory=dict)
    settings: dict[str, Any] = field(default_factory=dict)
    regenerations: list[dict[str, Any]] = field(default_factory=list)
    graph_day: dict[str, Any] = field(default_factory=dict)
    # The previous UTC day, needed to rebuild the local day: the API buckets
    # consumption by UTC hour, so the first hours of the local day sit at the
    # end of the previous UTC day.
    graph_previous_day: dict[str, Any] = field(default_factory=dict)
    graph_month: dict[str, Any] = field(default_factory=dict)
    # Last day of the previous month, whose closing hours open the local month.
    graph_month_spill: dict[str, Any] = field(default_factory=dict)
    # Set only on the last day of the month, when today's closing hours already
    # belong to the next local month.
    graph_month_closing: dict[str, Any] | None = None
    utc_offset_hours: int = 0


class ErieDataUpdateCoordinator(DataUpdateCoordinator[ErieData]):
    """Aggregate the Erie Connect endpoints into a single data set."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: ErieConnectClient,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
            config_entry=entry,
        )
        self.client = client
        self.features: dict[str, Any] = {}
        self._slow_countdown = 0
        self._data = ErieData()
        # The last day of the previous month only changes once a month; there
        # is no point fetching it on every slow cycle.
        self._spill_cache: tuple[date, dict[str, Any]] | None = None
        # Yesterday's graph is frozen once the day is over: fetch it once a day.
        self._previous_day_cache: tuple[date, dict[str, Any]] | None = None

    async def async_load_features(self) -> dict[str, Any]:
        """Read the capabilities advertised by the appliance, once.

        They decide which entities are worth creating; since the hardware does
        not change, a single read at start-up is enough.
        """
        try:
            payload = await self.client.async_get_endpoint(ENDPOINT_FEATURES)
        except ErieApiError as error:
            # Only a missing endpoint is tolerated, in which case every entity
            # is created. Authentication and network errors must propagate so
            # Home Assistant can offer a reconnection or retry the set-up.
            _LOGGER.debug("Features unavailable, creating every entity: %s", error)
            return {}
        self.features = payload if isinstance(payload, dict) else {}
        return self.features

    async def _async_update_data(self) -> ErieData:
        """Fetch the data, running the calls of a cycle concurrently."""
        refresh_slow = self._slow_countdown <= 0

        try:
            results = await asyncio.gather(
                self.client.async_get_endpoint(ENDPOINT_INFO),
                self.client.async_get_endpoint(ENDPOINT_DASHBOARD),
                self.client.async_get_endpoint(ENDPOINT_FLOW),
                self._async_refresh_day_graphs(),
            )
            self._data.info = _as_dict(results[0])
            self._data.dashboard = _as_dict(results[1])
            self._data.flow = _as_dict(results[2])

            if refresh_slow:
                await self._async_update_slow_data()
                self._slow_countdown = SLOW_UPDATE_CYCLES
            else:
                self._slow_countdown -= 1

        except ErieAuthError as error:
            # Triggers the re-authentication flow in the user interface.
            raise ConfigEntryAuthFailed(str(error)) from error
        except ErieError as error:
            raise UpdateFailed(str(error)) from error

        return self._data

    async def _async_refresh_day_graphs(self) -> None:
        """Refresh the hourly graphs the current local day is built from.

        This runs on every cycle, unlike the rest of the graphs: `total_volume`
        is read at that pace too, and reading `consumption_today` any slower
        left it several litres behind the counter on the dashboard.

        Yesterday's graph no longer moves, so it is fetched once a day; the
        day in progress is the only one worth polling.
        """
        now = dt_util.now()
        today = now.date()
        yesterday = today - timedelta(days=1)

        offset = now.utcoffset()
        self._data.utc_offset_hours = round(offset.total_seconds() / 3600) if offset else 0

        try:
            if self._previous_day_cache is None or self._previous_day_cache[0] != yesterday:
                payload = await self.client.async_get_daily_graph(
                    yesterday.day, yesterday.month, yesterday.year
                )
                self._previous_day_cache = (yesterday, _as_dict(payload))

            graph_day = await self.client.async_get_daily_graph(today.day, today.month, today.year)
        except ErieError as error:
            # Secondary data: the previous values stay on display rather than
            # failing the cycle.
            _LOGGER.debug("Day graphs not refreshed: %s", error)
            return

        self._data.graph_day = _as_dict(graph_day)
        if self._previous_day_cache is not None:
            self._data.graph_previous_day = self._previous_day_cache[1]

        # The closing spill is today's own graph, and only matters on the last
        # day of the month; it is set here so it never points at a stale copy.
        days_in_month = monthrange(today.year, today.month)[1]
        self._data.graph_month_closing = (
            self._data.graph_day if today.day == days_in_month else None
        )

    async def _async_update_slow_data(self) -> None:
        """Refresh settings, history and the monthly consumption graph."""
        today = dt_util.now().date()

        results = await asyncio.gather(
            self.client.async_get_endpoint(ENDPOINT_SETTINGS),
            self.client.async_get_endpoint(ENDPOINT_REGENERATIONS),
            self.client.async_get_monthly_graph(today.month, today.year),
            return_exceptions=True,
        )

        settings, regenerations, graph_month = results
        await self._async_update_month_spill(today)

        # This data is secondary: a failure must not invalidate the whole
        # cycle, and the previous values stay on display.
        if not isinstance(settings, BaseException):
            self._data.settings = _as_dict(settings)
        if not isinstance(regenerations, BaseException) and isinstance(regenerations, list):
            self._data.regenerations = regenerations
        if not isinstance(graph_month, BaseException):
            self._data.graph_month = _as_dict(graph_month)

        for result in results:
            if isinstance(result, BaseException):
                _LOGGER.debug("Secondary data not refreshed: %s", result)

    async def _async_update_month_spill(self, today: date) -> None:
        """Fetch the hours that open the local month.

        They live at the end of the last day of the previous month, which is
        cached: it only changes when the month does.
        """
        last_day_previous = today.replace(day=1) - timedelta(days=1)

        if self._spill_cache is None or self._spill_cache[0] != last_day_previous:
            try:
                payload = await self.client.async_get_daily_graph(
                    last_day_previous.day, last_day_previous.month, last_day_previous.year
                )
            except ErieError as error:
                _LOGGER.debug("Month opening spill unavailable: %s", error)
            else:
                self._spill_cache = (last_day_previous, _as_dict(payload))

        if self._spill_cache is not None:
            self._data.graph_month_spill = self._spill_cache[1]


def _as_dict(payload: Any) -> dict[str, Any]:
    """Normalise a response into a usable mapping."""
    return payload if isinstance(payload, dict) else {}


def is_today(value: date | None) -> bool:
    """Tell whether a date is the current day, in Home Assistant's timezone."""
    return value is not None and value == dt_util.now().date()

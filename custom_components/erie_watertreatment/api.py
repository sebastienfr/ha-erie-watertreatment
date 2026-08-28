"""Asynchronous client for the Erie Connect cloud (Pentair).

This module replaces the external `erie-connect` library, whose protocol it
reuses. The original code, published under the MIT licence, is:

    Copyright (c) Tomasz Gebarowski <gebarowski@gmail.com>
    https://github.com/tgebarowski/erie-connect

It has been rewritten on top of aiohttp so it is natively asynchronous (the
original was synchronous and had to run in a thread), validates TLS
certificates and raises typed exceptions.

The API is not publicly documented: it was reconstructed by observing the
mobile application's traffic. The headers mimicking that application are
mandatory, otherwise the server rejects the requests.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

API_BASE_URL = "https://connectmysoftenerapi.pentair.eu/api/erieapp"
API_VERSION = "v1"

PATH_SIGN_IN = "auth/sign_in"
PATH_SIGN_OUT = "auth/sign_out"
PATH_WATER_SOFTENERS = "water_softeners"

ENDPOINT_INFO = "info"
ENDPOINT_DASHBOARD = "dashboard"
ENDPOINT_FLOW = "flow"
ENDPOINT_SETTINGS = "settings"
ENDPOINT_FEATURES = "features"
ENDPOINT_REGENERATIONS = "regenerations"
ENDPOINT_GRAPH_DAY = "graphs/day"
ENDPOINT_GRAPH_MONTH = "graphs/month"

# Headers mimicking the official mobile application: the API rejects clients
# it does not recognise.
APP_VERSION = "3.5.1"
USER_AGENT = f"App/{APP_VERSION} (iPhone; iOS 15.1.1; Scale/2.0.0)"
# Pinned to English so warning labels stay recognisable whatever language the
# appliance itself is set to; they are translated by the integration.
API_LANGUAGE = "en"

HEADER_ACCESS_TOKEN = "Access-Token"
HEADER_CLIENT = "Client"
HEADER_UID = "uid"
HEADER_EXPIRY = "Expiry"

FIELD_EMAIL = "email"
FIELD_PASSWORD = "password"
FIELD_PROFILE = "profile"
FIELD_ID = "id"
FIELD_NAME = "name"
FIELD_GRAPH = "graph"
FIELD_GRAPH_NAME = "name"
FIELD_GRAPH_VALUE = "y"

REQUEST_TIMEOUT_SECONDS = 30

# Numeric values sometimes arrive suffixed with their unit ("358476 L").
_NUMERIC_PATTERN = re.compile(r"-?\d+(?:[.,]\d+)?")


class ErieError(Exception):
    """Generic Erie Connect client error."""


class ErieAuthError(ErieError):
    """Credentials rejected, or session expired."""


class ErieConnectionError(ErieError):
    """The Erie Connect cloud cannot be reached."""


class ErieApiError(ErieError):
    """Unexpected response from the Erie Connect cloud."""


@dataclass(slots=True)
class ErieAuth:
    """Session token returned by the API."""

    access_token: str
    client: str
    uid: str
    expiry: str


@dataclass(slots=True)
class ErieResponse:
    """An HTTP response whose body has already been read in full."""

    status: int
    headers: dict[str, str]
    payload: Any

    def header(self, name: str) -> str | None:
        """Read a header regardless of case.

        HTTP declares headers case-insensitive, and the server does not echo
        the spelling used on the way out: the session identifier is sent as
        `uid` but returned as `Uid`. An exact match would leave it empty and
        make every authenticated request fail with a 401.
        """
        wanted = name.lower()
        for key, value in self.headers.items():
            if key.lower() == wanted:
                return value
        return None


@dataclass(slots=True)
class ErieDevice:
    """A water softener attached to the account."""

    id: int
    name: str


def parse_numeric(value: Any) -> float | None:
    """Extract the numeric value of a field, with or without its unit.

    The API mixes shapes: `358476 L` (suffixed string), `175` (integer) or
    `""` when the value has never been recorded.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    # Thousands may be separated by a space, ordinary or non-breaking. The
    # separator is removed rather than replaced: the regular expression would
    # stop at the space and only read the leading digits ("358 476" -> 358).
    normalised = str(value).replace("\u00a0", "").replace(" ", "")
    match = _NUMERIC_PATTERN.search(normalised)
    if match is None:
        return None
    return float(match.group().replace(",", "."))


def parse_int(value: Any) -> int | None:
    """Same as `parse_numeric`, as an integer."""
    numeric = parse_numeric(value)
    return None if numeric is None else int(numeric)


def parse_timestamp(value: Any) -> datetime | None:
    """Convert an ISO 8601 timestamp into a timezone-aware datetime.

    Returns None for an empty string: that is how the API represents a value
    that was never recorded (`last_maintenance` on a new appliance).
    """
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _LOGGER.debug("Unreadable timestamp: %s", value)
        return None


def graph_points(payload: Any) -> dict[int, float]:
    """Index a consumption graph by hour.

    The `graphs/day` endpoint returns `{"graph": [{"name": "00", "y": 12}, ...]}`
    where `y` is a volume in litres and `name` an hour — expressed in **UTC**,
    as the mobile application shifts them to local time before plotting.
    """
    if not isinstance(payload, dict):
        return {}
    points = payload.get(FIELD_GRAPH)
    if not isinstance(points, list):
        return {}

    hourly: dict[int, float] = {}
    for point in points:
        if not isinstance(point, dict):
            continue
        hour = parse_int(point.get(FIELD_GRAPH_NAME))
        value = parse_numeric(point.get(FIELD_GRAPH_VALUE))
        if hour is not None and value is not None:
            hourly[hour] = value
    return hourly


def sum_graph_values(payload: Any) -> float | None:
    """Total every point of a consumption graph."""
    if not isinstance(payload, dict) or not isinstance(payload.get(FIELD_GRAPH), list):
        return None
    return float(sum(graph_points(payload).values()))


def _spill(day_payload: Any, utc_offset_hours: int) -> float:
    """Volume of a UTC day that already belongs to the next local day."""
    if utc_offset_hours <= 0:
        return 0.0
    threshold = 24 - utc_offset_hours
    return float(
        sum(value for hour, value in graph_points(day_payload).items() if hour >= threshold)
    )


def local_day_total(
    previous_utc_day: Any, current_utc_day: Any, utc_offset_hours: int
) -> float | None:
    """Consumption of the *local* day, rebuilt from UTC days.

    The API buckets consumption by UTC hour. East of Greenwich, the first
    hours of the local day therefore sit at the end of the previous UTC day:
    with a +2 offset, water drawn at 00:30 local is filed under 22:00 UTC of
    the day before. Summing a single UTC day silently drops them — 17 L out of
    55 on the day this was found.

    West of Greenwich the shift goes the other way, and the missing hours
    belong to the next UTC day; for the day in progress those hours are still
    in the future, so leaving them out is correct.
    """
    current = graph_points(current_utc_day)
    if not current and not graph_points(previous_utc_day):
        return None

    if utc_offset_hours > 0:
        total = _spill(previous_utc_day, utc_offset_hours)
        total += sum(value for hour, value in current.items() if hour <= 23 - utc_offset_hours)
    else:
        total = sum(value for hour, value in current.items() if hour >= -utc_offset_hours)

    return float(total)


def local_month_total(
    month_utc: Any,
    previous_month_last_day: Any,
    closing_day: Any,
    utc_offset_hours: int,
) -> float | None:
    """Consumption of the *local* month, rebuilt from UTC days.

    `graphs/month` returns daily totals bucketed on UTC days, so the local
    month is shifted at both ends. East of Greenwich it starts a couple of
    hours before the UTC month — those hours live at the end of the last day of
    the previous month — and ends just as early, the final hours of the last
    UTC day already belonging to the next local month.

    `closing_day` is that last day, and is only relevant on the final day of
    the month; pass None otherwise. The correction is small — two hours out of
    roughly 720 — but free once the daily graphs are being fetched anyway.
    """
    total = sum_graph_values(month_utc)
    if total is None:
        return None

    total += _spill(previous_month_last_day, utc_offset_hours)
    if closing_day is not None:
        total -= _spill(closing_day, utc_offset_hours)
    return float(total)


class ErieConnectClient:
    """Access to the Erie Connect cloud for a given account."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        password: str,
        device: ErieDevice | None = None,
    ) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._device = device
        self._auth: ErieAuth | None = None
        # The coordinator issues several requests at once: without a lock, an
        # expired token would trigger as many parallel sign-ins.
        self._auth_lock = asyncio.Lock()

    @property
    def device(self) -> ErieDevice | None:
        return self._device

    @property
    def is_authenticated(self) -> bool:
        return self._auth is not None

    async def async_login(self) -> ErieAuth:
        """Authenticate and store the session token."""
        async with self._auth_lock:
            return await self._async_login_locked()

    async def async_logout(self) -> None:
        """Close the server-side session, without failing the caller."""
        if self._auth is None:
            return
        try:
            await self._request(aiohttp.hdrs.METH_DELETE, PATH_SIGN_OUT, allow_retry=False)
        except ErieError as error:
            _LOGGER.debug("Ignoring sign-out failure: %s", error)
        finally:
            self._auth = None

    async def async_list_devices(self) -> list[dict[str, Any]]:
        """List the raw water softener entries attached to the account."""
        payload = await self._request_json(aiohttp.hdrs.METH_GET, PATH_WATER_SOFTENERS)
        if not isinstance(payload, list):
            raise ErieApiError("Unexpected device list")
        return payload

    async def async_get_devices(self) -> list[ErieDevice]:
        """Water softeners of the account, in a usable form.

        A single account may drive several appliances — a main residence and a
        holiday home, for instance.
        """
        devices = []
        for entry in await self.async_list_devices():
            profile = entry.get(FIELD_PROFILE) or {}
            device_id = profile.get(FIELD_ID)
            if device_id is None:
                continue
            devices.append(ErieDevice(id=int(device_id), name=profile.get(FIELD_NAME) or ""))
        if not devices:
            raise ErieApiError("No water softener attached to this account")
        return devices

    def select_device(self, device: ErieDevice) -> None:
        """Choose the appliance that subsequent requests will target."""
        self._device = device

    async def async_select_first_device(self) -> ErieDevice:
        """Keep the first water softener of the account as the current one."""
        self._device = (await self.async_get_devices())[0]
        return self._device

    async def async_get_endpoint(self, endpoint: str) -> Any:
        """Query an endpoint attached to the current appliance."""
        if self._device is None:
            await self.async_select_first_device()
        assert self._device is not None
        path = f"{PATH_WATER_SOFTENERS}/{self._device.id}/{endpoint}"
        return await self._request_json(aiohttp.hdrs.METH_GET, path)

    async def async_get_daily_graph(self, day: int, month: int, year: int) -> Any:
        """Hourly consumption for one day."""
        return await self.async_get_endpoint(
            f"{ENDPOINT_GRAPH_DAY}?day={day}&month={month}&year={year}"
        )

    async def async_get_monthly_graph(self, month: int, year: int) -> Any:
        """Daily consumption for one month."""
        return await self.async_get_endpoint(f"{ENDPOINT_GRAPH_MONTH}?month={month}&year={year}")

    # --- Transport layer ------------------------------------------------------

    async def _async_login_locked(self) -> ErieAuth:
        """Authenticate the account. Only call while holding the lock."""
        response = await self._execute(
            aiohttp.hdrs.METH_POST,
            PATH_SIGN_IN,
            data={FIELD_EMAIL: self._email, FIELD_PASSWORD: self._password},
            authenticated=False,
        )

        if response.status == HTTPStatus.UNAUTHORIZED:
            raise ErieAuthError("Erie Connect credentials rejected")
        if response.status >= HTTPStatus.BAD_REQUEST:
            raise ErieApiError(f"HTTP {response.status} while signing in")

        token = response.header(HEADER_ACCESS_TOKEN)
        if not token:
            raise ErieAuthError("The cloud returned no access token")

        self._auth = ErieAuth(
            access_token=token,
            client=response.header(HEADER_CLIENT) or "",
            uid=response.header(HEADER_UID) or "",
            expiry=response.header(HEADER_EXPIRY) or "",
        )
        return self._auth

    async def _async_ensure_auth(self, expired: ErieAuth | None) -> None:
        """Renew the token once, even across simultaneous callers.

        `expired` is the token whose expiry the caller observed. If another
        call already replaced it while waiting for the lock, there is nothing
        left to do: without this check, every request of a cycle would open
        its own session and invalidate the others'.
        """
        async with self._auth_lock:
            if self._auth is not None and self._auth is not expired:
                return
            await self._async_login_locked()

    async def _request_json(self, method: str, path: str) -> Any:
        response = await self._request(method, path)
        if response.payload is None:
            raise ErieApiError(f"Unreadable JSON response on {path}")
        return response.payload

    async def _request(
        self,
        method: str,
        path: str,
        data: dict[str, str] | None = None,
        authenticated: bool = True,
        allow_retry: bool = True,
    ) -> ErieResponse:
        """Issue a request, renewing the session if the token has expired."""
        if authenticated and self._auth is None:
            await self._async_ensure_auth(None)

        used = self._auth
        response = await self._execute(method, path, data, authenticated)

        if response.status == HTTPStatus.UNAUTHORIZED:
            if not allow_retry:
                self._auth = None
                raise ErieAuthError("Erie Connect credentials rejected")
            _LOGGER.debug("Token expired, signing in again before retrying")
            await self._async_ensure_auth(used)
            return await self._request(method, path, data, authenticated, allow_retry=False)

        if response.status >= HTTPStatus.BAD_REQUEST:
            raise ErieApiError(f"HTTP {response.status} on {path}")

        return response

    async def _execute(
        self,
        method: str,
        path: str,
        data: dict[str, str] | None,
        authenticated: bool,
    ) -> ErieResponse:
        """Run the request and consume the response entirely.

        The body is read inside the context manager: a response left open
        would only return its connection to Home Assistant's shared pool when
        the garbage collector gets to it.
        """
        url = f"{API_BASE_URL}/{API_VERSION}/{path.lstrip('/')}"
        headers = {
            aiohttp.hdrs.USER_AGENT: USER_AGENT,
            "app_version": APP_VERSION,
            "language": API_LANGUAGE,
        }
        if authenticated and self._auth is not None:
            headers[HEADER_CLIENT] = self._auth.client
            headers[HEADER_ACCESS_TOKEN] = self._auth.access_token
            headers[HEADER_UID] = self._auth.uid

        try:
            async with self._session.request(
                method,
                url,
                data=data,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS),
            ) as response:
                return ErieResponse(
                    status=response.status,
                    headers=dict(response.headers),
                    payload=await self._read_payload(response),
                )
        except TimeoutError as error:
            raise ErieConnectionError(f"Timed out on {path}") from error
        except aiohttp.ClientError as error:
            raise ErieConnectionError(f"Cloud unreachable on {path}: {error}") from error

    @staticmethod
    async def _read_payload(response: aiohttp.ClientResponse) -> Any:
        """Decode the JSON body, or None when absent or unreadable."""
        try:
            return await response.json(content_type=None)
        except (ValueError, aiohttp.ClientError):
            return None

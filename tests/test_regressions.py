"""Regression tests for the defects found during code review."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from homeassistant.util import dt as dt_util

from custom_components.erie_watertreatment.api import ErieConnectClient, parse_numeric
from custom_components.erie_watertreatment.coordinator import ErieData
from custom_components.erie_watertreatment.sensor import SENSORS

PATH_SIGN_IN = "sign_in"


def description(key):
    return next(item for item in SENSORS if item.key == key)


# --- Thousands separator ------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "358476 L",  # shape observed on the appliance
        "358\u00a0476 L",  # non-breaking space
        "358 476 L",  # ordinary space
    ],
)
def test_thousands_separator_ignored(raw):
    """The separator must be removed: replacing it with a space truncated the
    value to its leading digits ("358 476" was read as 358)."""
    assert parse_numeric(raw) == 358476.0


# --- Warnings and the state length limit --------------------------------------


def test_warning_state_capped_at_255_characters():
    """Home Assistant rejects a state longer than 255 characters."""
    data = ErieData(
        dashboard={"warnings": [{"description": "Warning " + "very long " * 12} for _ in range(6)]}
    )
    state = description("warnings").value_fn(data)
    assert state is not None
    assert len(state) <= 255
    assert state.endswith("...")


def test_short_warning_state_not_truncated():
    data = ErieData(dashboard={"warnings": [{"description": "Salt level is low"}]})
    assert description("warnings").value_fn(data) == "Salt level is low"


# --- Regeneration history -----------------------------------------------------


def test_latest_regeneration_independent_of_order():
    """The API guarantees no ordering: the most recent entry must win."""
    recent = {"datetime": "2026-08-27T13:59:39+00:00", "salt_used": 1250, "percentage": 40}
    older = {"datetime": "2024-05-10T23:59:31+00:00", "salt_used": 2108, "percentage": 67}

    for history in ([older, recent], [recent, older]):
        data = ErieData(regenerations=list(history))
        assert description("salt_used_last_regeneration").value_fn(data) == 1250.0
        assert description("last_regeneration_percentage").value_fn(data) == 40


def test_history_without_timestamp_does_not_raise():
    data = ErieData(regenerations=[{"salt_used": 10}, {"salt_used": 20}])
    assert description("salt_used_last_regeneration").value_fn(data) is not None


# --- Hardness unit ------------------------------------------------------------


@pytest.mark.parametrize("unit", ["°f", "°d", "PPM"])
def test_hardness_unit_follows_the_setting(unit):
    """Pinning the unit showed a correct value with a wrong unit."""
    data = ErieData(settings={"settings": {"hard_units": {"value": unit}, "install_hardness": 36}})
    assert description("water_hardness").unit_fn(data) == unit


def test_hardness_unit_falls_back_without_settings():
    entry = description("water_hardness")
    assert entry.unit_fn(ErieData()) is None
    assert entry.native_unit_of_measurement == "°f"


# --- Concurrent re-authentication ---------------------------------------------


class FakeResponse:
    def __init__(self, status, headers=None, payload=None):
        self.status = status
        self.headers = headers or {}
        self._payload = payload

    async def json(self, content_type=None):
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


class FakeContext:
    def __init__(self, response):
        self._response = response

    async def __aenter__(self):
        # Yield control, so requests started together interleave the way they
        # would over the network.
        await asyncio.sleep(0)
        return self._response

    async def __aexit__(self, *_):
        return False


class FakeSession:
    """Simulated cloud where a token can expire, as the real API does."""

    def __init__(self):
        self.sign_ins = 0
        self.valid_token: str | None = None
        self.refusals = 0

    def expire_token(self):
        """Simulate the server-side expiry of the current token."""
        self.valid_token = None

    def request(self, method, url, **kwargs):
        if PATH_SIGN_IN in url:
            self.sign_ins += 1
            self.valid_token = f"token-{self.sign_ins}"
            return FakeContext(
                FakeResponse(
                    200,
                    {"Access-Token": self.valid_token, "Client": "c", "Uid": "u"},
                    {},
                )
            )

        presented = kwargs["headers"].get("Access-Token")
        if self.valid_token is None or presented != self.valid_token:
            self.refusals += 1
            return FakeContext(FakeResponse(401))
        return FakeContext(FakeResponse(200, {}, {"ok": True}))


def test_single_re_authentication_for_simultaneous_calls():
    """Without a lock, three simultaneous 401s triggered three concurrent
    sign-ins, each invalidating the token obtained by the others."""
    from custom_components.erie_watertreatment.api import ErieDevice

    session = FakeSession()
    client = ErieConnectClient(
        session=session,
        email="a@b.c",
        password="secret",
        device=ErieDevice(id=1234, name="home"),
    )

    async def scenario():
        await client.async_login()
        assert session.sign_ins == 1
        session.expire_token()

        # The coordinator queries three endpoints in one asyncio.gather.
        return await asyncio.gather(
            *(client.async_get_endpoint(name) for name in ("info", "dashboard", "flow"))
        )

    results = asyncio.run(scenario())

    assert results == [{"ok": True}] * 3, "every request must succeed"
    assert session.sign_ins == 2, (
        f"{session.sign_ins} sign-ins instead of 2: the lock does not serialise the recovery"
    )


def test_rejected_credentials_do_not_loop():
    """An invalid password must raise, without endless retries."""
    from custom_components.erie_watertreatment.api import ErieAuthError, ErieDevice

    class RefusingSession(FakeSession):
        def request(self, method, url, **kwargs):
            if PATH_SIGN_IN in url:
                self.sign_ins += 1
            return FakeContext(FakeResponse(401))

    session = RefusingSession()
    client = ErieConnectClient(
        session=session,
        email="a@b.c",
        password="wrong",
        device=ErieDevice(id=1, name="x"),
    )

    with pytest.raises(ErieAuthError):
        asyncio.run(client.async_login())
    assert session.sign_ins == 1


# --- Case of the authentication headers ---------------------------------------


def test_token_read_whatever_the_header_case():
    """The cloud returns `Uid` while the client sends `uid`.

    A case-sensitive read left the identifier empty, which made every
    subsequent authenticated request fail with a 401.
    """
    from custom_components.erie_watertreatment.api import ErieDevice

    class MixedCaseSession(FakeSession):
        def request(self, method, url, **kwargs):
            if PATH_SIGN_IN in url:
                self.sign_ins += 1
                self.valid_token = "token-1"
                # Spelling actually returned by the API.
                return FakeContext(
                    FakeResponse(
                        200,
                        {
                            "access-token": "token-1",
                            "client": "client-1",
                            "Uid": "account@example.com",
                            "expiry": "1793999433",
                        },
                        {},
                    )
                )
            headers = kwargs["headers"]
            if not headers.get("uid"):
                self.refusals += 1
                return FakeContext(FakeResponse(401))
            return FakeContext(FakeResponse(200, {}, {"ok": True}))

    session = MixedCaseSession()
    client = ErieConnectClient(
        session=session,
        email="a@b.c",
        password="secret",
        device=ErieDevice(id=1, name="x"),
    )

    async def scenario():
        auth = await client.async_login()
        assert auth.uid == "account@example.com"
        assert auth.access_token == "token-1"
        assert auth.client == "client-1"
        return await client.async_get_endpoint("info")

    assert asyncio.run(scenario()) == {"ok": True}
    assert session.refusals == 0, "the identifier sent was empty"


# --- Local day rebuilt from UTC buckets ---------------------------------------


def _graph(hours):
    return {"graph": [{"name": f"{hour:02d}", "y": value} for hour, value in hours.items()]}


# Real capture, 28 August 2026, Europe/Paris (UTC+2). The mobile application
# plotted these at 08:00, 09:00, 10:00 and 11:00 local.
DAY_28_UTC = _graph({6: 11, 7: 15, 8: 4, 9: 8})
# The previous UTC day ends with the first two hours of the local 28th.
DAY_27_UTC = _graph({17: 19, 18: 11, 19: 22, 20: 8, 21: 3, 22: 14, 23: 3})


def test_local_day_includes_the_hours_spilling_from_the_previous_utc_day():
    """The 17 L drawn after local midnight are filed under the previous UTC day.

    Summing a single UTC day dropped them: 38 L reported instead of 55.
    """
    from custom_components.erie_watertreatment.api import local_day_total

    assert local_day_total(DAY_27_UTC, DAY_28_UTC, 2) == 55.0


def test_local_day_without_offset_matches_the_utc_day():
    from custom_components.erie_watertreatment.api import local_day_total, sum_graph_values

    assert local_day_total(DAY_27_UTC, DAY_28_UTC, 0) == sum_graph_values(DAY_28_UTC)


def test_local_day_west_of_greenwich_skips_the_early_utc_hours():
    """A negative offset shifts the day the other way; the hours that complete
    it belong to the next UTC day and are still in the future."""
    from custom_components.erie_watertreatment.api import local_day_total

    # UTC-5: the local day starts at 05:00 UTC, so 06h..09h all count.
    assert local_day_total(DAY_27_UTC, DAY_28_UTC, -5) == 38.0
    # UTC-8: the local day starts at 08:00 UTC, dropping the 06h and 07h buckets.
    assert local_day_total(DAY_27_UTC, DAY_28_UTC, -8) == 12.0


def test_local_day_winter_offset():
    """Central Europe drops to UTC+1 in winter: one hour spills, not two."""
    from custom_components.erie_watertreatment.api import local_day_total

    assert local_day_total(DAY_27_UTC, DAY_28_UTC, 1) == 3 + 38.0


@pytest.mark.parametrize("payload", [None, {}, {"graph": None}, "error"])
def test_local_day_without_data(payload):
    from custom_components.erie_watertreatment.api import local_day_total

    assert local_day_total(payload, payload, 2) is None


def test_monthly_total_still_sums_the_whole_payload():
    """The month keeps a plain sum: two hours out of 720 are negligible."""
    from custom_components.erie_watertreatment.api import sum_graph_values

    assert sum_graph_values(_graph({1: 209, 2: 350, 3: 310})) == 869.0


# --- Local month rebuilt from UTC days ----------------------------------------

MONTH_UTC = _graph({1: 209, 2: 350, 3: 310})
# Last day of the previous month: 12 L drawn after local midnight, so already
# part of the new local month.
PREVIOUS_MONTH_LAST_DAY = _graph({20: 40, 22: 9, 23: 3})


def test_local_month_adds_the_opening_spill():
    """The local month starts before the UTC month east of Greenwich."""
    from custom_components.erie_watertreatment.api import local_month_total

    assert local_month_total(MONTH_UTC, PREVIOUS_MONTH_LAST_DAY, None, 2) == 869 + 12


def test_local_month_removes_the_closing_spill_on_the_last_day():
    """On the final day, its last hours already belong to the next month."""
    from custom_components.erie_watertreatment.api import local_month_total

    closing = _graph({21: 5, 22: 7, 23: 4})
    total = local_month_total(MONTH_UTC, PREVIOUS_MONTH_LAST_DAY, closing, 2)
    assert total == 869 + 12 - 11


def test_local_month_without_offset_is_a_plain_sum():
    from custom_components.erie_watertreatment.api import local_month_total, sum_graph_values

    assert local_month_total(MONTH_UTC, PREVIOUS_MONTH_LAST_DAY, None, 0) == sum_graph_values(
        MONTH_UTC
    )


def test_local_month_tolerates_a_missing_spill():
    """A failed boundary fetch must not void the month."""
    from custom_components.erie_watertreatment.api import local_month_total

    assert local_month_total(MONTH_UTC, {}, None, 2) == 869.0


@pytest.mark.parametrize("payload", [None, {}, "error"])
def test_local_month_without_data(payload):
    from custom_components.erie_watertreatment.api import local_month_total

    assert local_month_total(payload, PREVIOUS_MONTH_LAST_DAY, None, 2) is None


# --- Freshness of the day graph -----------------------------------------------


class _GraphRecordingClient:
    """Client stand-in that records which graphs each cycle asks for."""

    def __init__(self):
        self.daily_graphs = []
        self.monthly_graphs = 0

    async def async_get_endpoint(self, endpoint):
        return {}

    async def async_get_daily_graph(self, day, month, year):
        self.daily_graphs.append(date(year, month, day))
        return _graph({6: 11})

    async def async_get_monthly_graph(self, month, year):
        self.monthly_graphs += 1
        return _graph({1: 209})


def _run_cycles(count):
    from custom_components.erie_watertreatment.coordinator import ErieDataUpdateCoordinator

    client = _GraphRecordingClient()
    coordinator = ErieDataUpdateCoordinator(None, None, client)
    data = None
    for _ in range(count):
        data = asyncio.run(coordinator._async_update_data())
    return client, data


def test_day_graph_is_refreshed_on_every_cycle():
    """`consumption_today` trailed the total counter by several litres.

    The counter is read every cycle, the day graph only on the slow one: the
    two tiles of the dashboard were up to fifteen minutes apart.
    """
    client, _ = _run_cycles(3)

    assert client.daily_graphs.count(dt_util.now().date()) == 3


def test_frozen_graphs_are_only_fetched_once():
    """Past days no longer move: polling them every cycle would be wasted."""
    client, _ = _run_cycles(3)

    past = [day for day in client.daily_graphs if day != dt_util.now().date()]
    assert len(past) == len(set(past))
    assert client.monthly_graphs == 1


def test_previous_day_survives_the_cached_cycles():
    """The spilled hours must stay available once yesterday is served from the
    cache, otherwise the local day would lose its first hours."""
    _, data = _run_cycles(3)

    assert data.graph_previous_day == _graph({6: 11})

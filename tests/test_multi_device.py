"""Tests for handling several water softeners on one account.

An Erie Connect account may drive several appliances: a main residence and a
holiday home, for instance. Each must be able to get its own config entry.
"""

from __future__ import annotations

import asyncio

import pytest

from custom_components.erie_watertreatment.api import ErieApiError, ErieConnectClient
from custom_components.erie_watertreatment.config_flow import _device_display_name

PATH_SIGN_IN = "sign_in"
TOKEN = "token-1"

TWO_DEVICES = [
    {"profile": {"id": 1234, "name": "house"}},
    {"profile": {"id": 4417, "name": "cottage"}},
]


class Response:
    def __init__(self, status, headers=None, payload=None):
        self.status = status
        self.headers = headers or {}
        self._payload = payload

    async def json(self, content_type=None):
        if self._payload is None:
            raise ValueError("no body")
        return self._payload


class Context:
    def __init__(self, response):
        self._response = response

    async def __aenter__(self):
        await asyncio.sleep(0)
        return self._response

    async def __aexit__(self, *_):
        return False


class MultiDeviceSession:
    def __init__(self, devices=None):
        self.devices = TWO_DEVICES if devices is None else devices
        self.urls = []

    def request(self, method, url, **kwargs):
        self.urls.append(url)
        if PATH_SIGN_IN in url:
            return Context(Response(200, {"Access-Token": TOKEN, "Client": "c", "Uid": "u"}, {}))
        if url.rstrip("/").endswith("water_softeners"):
            return Context(Response(200, {}, self.devices))
        # Per-device responses echo the identifier that was queried.
        return Context(Response(200, {}, {"url": url}))


def client_for(session):
    return ErieConnectClient(session=session, email="a@b.c", password="secret")


async def _list_devices(client):
    await client.async_login()
    return await client.async_get_devices()


def test_lists_the_account_devices():
    session = MultiDeviceSession()
    devices = asyncio.run(_list_devices(client_for(session)))

    assert [device.id for device in devices] == [1234, 4417]
    assert [device.name for device in devices] == ["house", "cottage"]


def test_requests_target_the_selected_device():
    """Picking the cottage must route the calls to its identifier."""
    session = MultiDeviceSession()
    client = client_for(session)

    async def scenario():
        devices = await _list_devices(client)
        client.select_device(devices[1])
        return await client.async_get_endpoint("info")

    assert "/water_softeners/4417/info" in asyncio.run(scenario())["url"]


def test_account_without_device_is_rejected():
    with pytest.raises(ErieApiError):
        asyncio.run(_list_devices(client_for(MultiDeviceSession(devices=[]))))


def test_incomplete_profile_is_skipped():
    """An entry without an identifier must not break the listing."""
    session = MultiDeviceSession(devices=[{"profile": {"name": "no id"}}, TWO_DEVICES[0]])
    devices = asyncio.run(_list_devices(client_for(session)))
    assert [device.id for device in devices] == [1234]


@pytest.mark.parametrize(
    ("returned", "expected"),
    [
        ("house", "Erie house"),
        ("cottage", "Erie cottage"),
        ("", "Erie IQsoft"),
    ],
)
def test_each_device_gets_a_distinct_name(returned, expected):
    assert _device_display_name(returned) == expected

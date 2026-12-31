"""F4/F5/F7 — scheduler, ACK routing and payload resilience (H2)."""
import asyncio
import time
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from tests.catalog_signature import sign_catalog
from helpers import catalog_entry, wait_for

from custom_components.meross_local_cloud.broker_adapter import BrokerProfileAdapter
from custom_components.meross_local_cloud.vendor.merossclient import DeviceDescriptor
from custom_components.meross_local_cloud.vendor.merossclient.protocol.message import (
    MerossResponse,
)

TOGGLE = "Appliance.Control.ToggleX"
ELECTRICITY = "Appliance.Control.Electricity"

MSS310_PAYLOAD = {
    "all": {
        "system": {
            "hardware": {
                "type": "mss310", "subType": "un", "version": "1.0.0",
                "uuid": "u1", "macAddress": "AA:BB:CC:DD:EE:FF",
            },
            "firmware": {"version": "3.0.0"},
            "online": {"status": 1},
        },
        "digest": {"togglex": [{"channel": 0, "onoff": 1}]},
    },
    "ability": {"Appliance.Control.ToggleX": {}},
}


class FunctionalTransport:
    connected = True

    def __init__(self):
        self.requests = []
        self.multiples = []

    async def async_connect(self):
        return None

    async def async_stop(self):
        return None

    async def async_describe(self, device_uuid, *, timeout=None):
        return DeviceDescriptor(MSS310_PAYLOAD)

    def _body(self, namespace):
        if namespace == TOGGLE:
            return {"channel": 0, "togglex": [{"channel": 0, "onoff": 1}]}
        if namespace == ELECTRICITY:
            return {"channel": 0,
                    "electricity": {"power": 10, "voltage": 2300,
                                    "current": 50}}
        return {}

    async def async_request(self, uuid, namespace, method, payload):
        self.requests.append((uuid, namespace, method, payload))
        return SimpleNamespace(
            uuid=uuid,
            namespace=namespace,
            method="SETACK" if method == "SET" else "GETACK",
            payload=payload)

    async def async_request_multiple(self, uuid, requests):
        requests = list(requests)
        self.multiples.append(requests)
        return SimpleNamespace(
            namespace="Appliance.Control.Multiple", method="SETACK",
            payload={"multiple": [{
                "header": {"namespace": namespace, "method": "GETACK"},
                "payload": self._body(namespace),
            } for namespace, _, _ in requests]})


def message(payload, uuid="u1", namespace=TOGGLE, method="PUSH"):
    return MerossResponse(json.dumps({
        "header": {"messageId": "m1", "namespace": namespace,
                   "method": method, "from": f"/appliance/{uuid}/publish"},
        "payload": payload,
    }))


async def start_adapter(hass):
    transport = FunctionalTransport()
    coordinator = SimpleNamespace(
        credentials=SimpleNamespace(user_id="1", key="key", token="t"),
        mqtt_address=("localhost", 2001),
        mqtt_ssl_context=object(),
        http_api_endpoint="https://broker:2004",
    )
    with patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "BrokerMqttTransport", return_value=transport), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_list_devices", AsyncMock(return_value=[
                    SimpleNamespace(uuid="u1")])), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_revision", AsyncMock(return_value={
                    "revision": "rev1", "count": 1})), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_catalog", AsyncMock(return_value=sign_catalog({
                    "schema_version": 1, "revision": "rev1",
                    "profiles": [catalog_entry("mss310")]}))):
        adapter = BrokerProfileAdapter(hass, coordinator)
        await adapter.async_start()
    return adapter, transport


async def test_f4_initial_sensor_poll_and_push_suppression(hass):
    adapter, transport = await start_adapter(hass)
    try:
        assert await wait_for(lambda: transport.requests)
        assert not transport.multiples
        assert [request[1] for request in transport.requests] == [
            ELECTRICITY]

        adapter._dispatch_message(message(
            {"channel": 0, "togglex": [{"channel": 0, "onoff": 1}]}))
        assert adapter.runtimes["u1"].entities["switch"].values["onoff"] == 1
    finally:
        await adapter.async_stop()


async def test_engine_version_is_reported_by_the_adapter(hass):
    adapter, _ = await start_adapter(hass)
    try:
        assert adapter.summary()["engine_version"] == "3.4.0"
    finally:
        await adapter.async_stop()


async def test_sensor_fast_profile_uses_five_second_period(hass):
    adapter, _ = await start_adapter(hass)
    try:
        scheduler = adapter.schedulers["u1"]
        assert scheduler._plan[ELECTRICITY].period_s == 5
    finally:
        await adapter.async_stop()


async def test_f4b_sensor_fast_namespace_is_polled_again(hass):
    adapter, transport = await start_adapter(hass)
    scheduler = adapter.schedulers["u1"]
    scheduler._rate_limit = 0
    scheduler._plan[ELECTRICITY].period_s = 0.02
    try:
        assert await wait_for(
            lambda: any(request[1] == ELECTRICITY
                        for request in transport.requests))
        scheduler.request_refresh(ELECTRICITY)
        assert await wait_for(
            lambda: len([request for request in transport.requests
                         if request[1] == ELECTRICITY]) >= 2)
    finally:
        await adapter.async_stop()


async def test_f8_clock_diagnostics_do_not_trigger_active_sync(hass):
    adapter, transport = await start_adapter(hass)
    try:
        adapter._observe_clock_message(SimpleNamespace(
            uuid="u1",
            header={"timestamp": int(time.time()) + 3, "timestampMs": 0}))
        clock = adapter.clock_diagnostics("u1")
        assert clock["sync_owner"] == "broker"
        assert clock["state"] == "warning"
        assert not any(
            request[1] == "Appliance.System.Clock"
            for request in transport.requests)
    finally:
        await adapter.async_stop()


async def test_f5_set_updates_state(hass):
    adapter, transport = await start_adapter(hass)
    try:
        assert await wait_for(lambda: transport.requests)
        adapter._dispatch_message(message(
            {"channel": 0, "togglex": [{"channel": 0, "onoff": 1}]}))

        await adapter.async_send("u1", TOGGLE, "SET", {
            "togglex": {"channel": 0, "onoff": 0}})
        adapter._dispatch_message(message(
            {"channel": 0, "togglex": [{"channel": 0, "onoff": 0}]}))

        assert adapter.runtimes["u1"].entities["switch"].values["onoff"] == 0
    finally:
        await adapter.async_stop()


async def test_f7_malformed_and_foreign_payloads_are_isolated(hass):
    adapter, transport = await start_adapter(hass)
    try:
        assert await wait_for(lambda: transport.requests)
        adapter._dispatch_message(message(
            {"channel": 0, "togglex": [{"channel": 0, "onoff": 1}]}))
        before = adapter.summary()

        adapter._dispatch_message(
            MerossResponse(json.dumps({"payload": {}})))
        adapter._dispatch_message(message([]))
        adapter._dispatch_message(message(
            {"channel": 0, "togglex": [{"channel": 0, "onoff": 1}]},
            uuid="foreign"))

        assert adapter.runtimes["u1"].entities["switch"].values["onoff"] == 1
        assert adapter.summary()["runtime_messages"] >= \
            before["runtime_messages"]
    finally:
        await adapter.async_stop()

"""Functional tests for additive describe diagnostics (C-S4-3 B1)."""
import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from tests.catalog_signature import sign_catalog
from custom_components.meross_local_cloud.broker_adapter import (
    BrokerProfileAdapter,
)
from custom_components.meross_local_cloud.broker_devices import BrokerDeviceInfo
from custom_components.meross_local_cloud.common import (
    BROKER_ADAPTER,
    CONF_CA_PEM,
    CONF_HTTP_ENDPOINT,
    CONF_STORED_CREDS,
    DEVICE_LIST_COORDINATOR,
    DOMAIN,
)
from custom_components.meross_local_cloud.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.meross_local_cloud.vendor.merossclient import (
    DeviceDescriptor,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


PAYLOAD = {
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


def signed_catalog():
    return sign_catalog({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [{
            "id": "test.describe",
            "version": "1",
            "hash": "describe-fixture",
            "profile": {
                "schema_version": 3,
                "profile": {
                    "id": "test.describe",
                    "version": "1",
                    "requires_engine": ">=2.6",
                },
                "match": {
                    "type": ["mss310"],
                    "abilities": {"all": ["Appliance.Control.ToggleX"]},
                },
                "payloads": {},
                "entities": [],
            },
        }],
    })


class StaticTransport:
    connected = True

    def __init__(self, payload, error=None, descriptor=None):
        self.payload = payload
        self.error = error
        self.descriptor = descriptor
        self.calls = 0
        self.internal_frames = 0
        self.timeouts = []

    async def async_connect(self):
        return None

    async def async_stop(self):
        return None

    async def async_describe(self, device_uuid, *, timeout=None):
        self.calls += 1
        self.internal_frames += 2
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error
        if self.descriptor is not None:
            return self.descriptor
        return DeviceDescriptor(copy.deepcopy(self.payload))


def device(device_uuid):
    return SimpleNamespace(
        uuid=device_uuid, dev_name=device_uuid, online=True,
        hardware="7.0.0")


def coordinator():
    return SimpleNamespace(
        credentials=SimpleNamespace(user_id="1", key="key", token="t"),
        mqtt_address=("localhost", 2001),
        mqtt_ssl_context=object(),
        http_api_endpoint="https://broker:2004",
        config_entry_id=None,
        async_request_refresh=AsyncMock(),
        data={},
    )


async def probe(adapter, transport, devices, start):
    with (
        patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "async_list_devices",
            AsyncMock(return_value=devices),
        ),
        patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "BrokerMqttTransport",
            return_value=transport,
        ),
        patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "async_fetch_revision",
            AsyncMock(return_value={"revision": "abc", "count": 1}),
        ),
        patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "async_fetch_catalog",
            AsyncMock(return_value=signed_catalog()),
        ),
    ):
        if start:
            await adapter.async_start()
        else:
            await adapter._async_probe()


async def start_adapter(hass, transport, devices):
    coord = coordinator()
    adapter = BrokerProfileAdapter(hass, coord)
    adapter._state_store = SimpleNamespace(
        async_load=AsyncMock(return_value=None),
        async_save=AsyncMock(),
    )
    await probe(adapter, transport, devices, start=True)
    assert adapter.state == "connected"
    return adapter, coord


async def export_diagnostics(hass, ca_pem, adapter, coord, devices):
    coord.data = {
        item.uuid: BrokerDeviceInfo(
            uuid=item.uuid,
            name=item.dev_name,
            device_type="mss310",
            online=item.online,
            firmware="3.0.0",
            hardware="7.0.0",
        )
        for item in devices
    }
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coord,
        BROKER_ADAPTER: adapter,
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://broker:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    return await async_get_config_entry_diagnostics(hass, entry)


@pytest.mark.parametrize(
    (
        "name", "ability", "error", "expected_state", "expected_source",
        "expected_category", "expected_matched", "expect_profile",
    ),
    [
        (
            "ok", {"Appliance.Control.ToggleX": {}}, None,
            "abilities_ok", "ability", None, 1, True,
        ),
        (
            "empty", {}, None,
            "abilities_empty", "ability", None, 0, False,
        ),
        (
            "missing", None, None,
            "abilities_failed", None, "ability_missing", 0, False,
        ),
        (
            "invalid", [], None,
            "abilities_failed", None, "ability_invalid", 0, False,
        ),
        (
            "timeout", None, TimeoutError("secret-timeout"),
            "abilities_failed", None, "timeout", 0, False,
        ),
    ],
)
async def test_describe_functional_export_matches_current_behavior(
        hass, ca_pem, name, ability, error, expected_state, expected_source,
        expected_category, expected_matched, expect_profile):
    body = copy.deepcopy(PAYLOAD)
    if error is None:
        if ability is None:
            body.pop("ability", None)
        else:
            body["ability"] = ability
    transport = StaticTransport(payload=body, error=error)
    from custom_components.meross_local_cloud import broker_adapter as module

    with patch.object(module, "_describe_sleep", AsyncMock()):
        adapter, coord = await start_adapter(hass, transport, [device("u1")])

    result = await export_diagnostics(
        hass, ca_pem, adapter, coord, [device("u1")])
    assert result["profile_backend"]["generation_published"] is True
    assert "secret-timeout" not in str(result)
    exported = result["devices"][0]
    report = exported["describe"]

    assert report["abilities_state"] == expected_state, name
    assert report["source"] == expected_source, name
    assert report["error_category"] == expected_category, name
    expected_attempts = 4 if isinstance(error, TimeoutError) else 1
    assert report["attempts"] == expected_attempts, name
    assert isinstance(report["latency_ms"], int), name
    assert report["latency_ms"] >= 0, name
    assert transport.calls == expected_attempts, name
    assert transport.internal_frames == 2 * expected_attempts, name
    assert transport.timeouts == [
        timeout for timeout in (15.0, 30.0, 30.0, 30.0)[
            :expected_attempts]], name
    assert adapter.summary()["devices_matched"] == expected_matched, name
    assert ("profile" in exported) is expect_profile, name
    if expect_profile:
        assert exported["profile"]["abilities"] == [
            "Appliance.Control.ToggleX"]
        assert exported["profile"]["effective_abilities"] == [
            "Appliance.Control.ToggleX"]
        assert exported["profile"]["abilities_unknown"] is False
    else:
        assert adapter.runtimes == {}, name
    assert "secret-timeout" not in str(report), name

    await adapter.async_stop()
    assert adapter.describe_diagnostics("u1") is None


async def test_describe_functional_reconnect_and_reprobe_lifecycle(hass):
    from custom_components.meross_local_cloud import broker_adapter as module

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(module, "RECONNECT_REFRESH_DELAYS", (0.0,))
    try:
        transport = StaticTransport(payload=copy.deepcopy(PAYLOAD))
        adapter, coord = await start_adapter(hass, transport, [device("u1")])
        first_report = adapter.describe_diagnostics("u1")

        await adapter._async_reconnect_burst()

        assert adapter.describe_diagnostics("u1") == first_report
        assert transport.calls == 1
        coord.async_request_refresh.assert_awaited_once()

        descriptors = dict(adapter.descriptors)
        await adapter.async_start()
        assert adapter.state == "connected"
        assert adapter._generation_published is True
        assert adapter.describe_diagnostics("u1") == first_report
        assert adapter.descriptors == descriptors
        assert transport.calls == 1

        await adapter.async_stop()
        assert adapter.describe_diagnostics("u1") is None
    finally:
        monkeypatch.undo()


async def test_describe_functional_success_after_retry_is_exported(hass, ca_pem):
    from custom_components.meross_local_cloud import broker_adapter as module

    class RetryOnceTransport(StaticTransport):
        async def async_describe(self, device_uuid, *, timeout=None):
            self.error = TimeoutError("secret-retry") if self.calls == 0 else None
            return await super().async_describe(device_uuid, timeout=timeout)

    transport = RetryOnceTransport(payload=copy.deepcopy(PAYLOAD))
    with patch.object(module, "_describe_sleep", AsyncMock()) as sleep:
        adapter, coord = await start_adapter(hass, transport, [device("u1")])

    result = await export_diagnostics(
        hass, ca_pem, adapter, coord, [device("u1")])
    report = result["devices"][0]["describe"]

    assert transport.calls == 2
    assert transport.timeouts == [15.0, 30.0]
    sleep.assert_awaited_once()
    assert report["abilities_state"] == "abilities_ok"
    assert report["attempts"] == 2
    assert report["error_category"] is None
    assert result["profile_backend"]["generation_published"] is True
    assert "secret-retry" not in str(result)

    await adapter.async_stop()


@pytest.mark.parametrize("ability", [123, None])
async def test_describe_functional_non_iterable_returned_ability_is_invalid(
        hass, ca_pem, ability):
    payload = copy.deepcopy(PAYLOAD)
    payload["ability"] = ability
    descriptor = SimpleNamespace(
        payload=payload, ability=ability,
        type="mss310", subType="un", fw_version="3.0.0",
        macAddress="AA:BB:CC:DD:EE:FF", is_hub=False,
        channels=(0,), digest={},
    )
    transport = StaticTransport(
        payload=copy.deepcopy(PAYLOAD), descriptor=descriptor)

    adapter, coord = await start_adapter(hass, transport, [device("u1")])
    result = await export_diagnostics(
        hass, ca_pem, adapter, coord, [device("u1")])

    exported = result["devices"][0]
    report = exported["describe"]
    assert report["abilities_state"] == "abilities_failed"
    assert report["source"] is None
    assert report["attempts"] == 1
    assert isinstance(report["latency_ms"], int)
    assert report["error_category"] == "ability_invalid"
    assert "profile" not in exported
    assert adapter._undescribed == {"u1"}
    assert adapter.descriptors == {}
    assert transport.calls == 1
    assert transport.internal_frames == 2
    assert transport.timeouts == [15.0]

    await adapter.async_stop()

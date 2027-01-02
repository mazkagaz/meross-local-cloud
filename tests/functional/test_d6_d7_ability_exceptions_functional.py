"""End-to-end D6/D7 ability exceptions through startup, HA and diagnostics.

The unmatched raw descriptor remains intentionally unexported in this
increment. These tests prove the current adapter fact and the describe/profile
boundary; they do not specify a future raw descriptor export.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from pytest_homeassistant.common import MockConfigEntry

from helpers import entry, setup_entities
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
    HA_CLIMATE,
)
from custom_components.meross_local_cloud.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.meross_local_cloud.profiles.thermostat import (
    ThermostatRuntime,
)
from custom_components.meross_local_cloud.vendor.merossclient import (
    DeviceDescriptor,
)

MODE = "Appliance.Control.Thermostat.Mode"
TOGGLE = "Appliance.Control.ToggleX"
LIGHT = "Appliance.Control.Light"
FIXTURE = (
    Path(__file__).parent.parent / "fixtures" / "diagnostics" /
    "mts200_v4s_optional_exceptions.yaml"
)
PAYLOAD = {
    "all": {
        "system": {
            "hardware": {
                "type": "mts2", "subType": "un", "version": "1.0.0",
                "uuid": "u1", "macAddress": "AA:BB:CC:DD:EE:FF",
            },
            "firmware": {"version": "7.7.0"},
            "online": {"status": 1},
        },
        "digest": {},
    },
    "ability": {},
}


@dataclass(frozen=True)
class Case:
    name: str
    ability: Any
    state: str
    source: Optional[str]
    category: Optional[str]
    attempts: int
    require_toggle: bool = False
    expect_runtime: bool = False
    omit_ability: bool = False
    error: Optional[Exception] = None
    raw: Optional[tuple[str, ...]] = None
    effective: Optional[tuple[str, ...]] = None
    stored: Optional[list[str]] = None
    secret: Optional[str] = None


CASES = [
    Case(
        "empty_matched", {}, "abilities_empty", "ability", None, 1,
        expect_runtime=True, raw=(), effective=(MODE,), stored=[],
    ),
    Case(
        "missing_matched", None, "abilities_failed", None,
        "ability_missing", 1, expect_runtime=True, omit_ability=True,
        raw=(), effective=(MODE,), stored=[],
    ),
    Case(
        "invalid_iterable_matched", [TOGGLE], "abilities_failed", None,
        "ability_invalid", 1, expect_runtime=True, raw=(TOGGLE,),
        effective=(MODE, TOGGLE), stored=[TOGGLE],
    ),
    Case(
        "non_iterable_vendor", 123, "abilities_failed", None,
        "describe_error", 1,
    ),
    Case(
        "timeout", {}, "abilities_failed", None, "timeout", 4,
        error=TimeoutError("secret-timeout"), secret="secret-timeout",
    ),
    Case(
        "call_error", {}, "abilities_failed", None, "describe_error", 1,
        error=RuntimeError("secret-runtime"), secret="secret-runtime",
    ),
    Case(
        "empty_unmatched", {}, "abilities_empty", "ability", None, 1,
        require_toggle=True, stored=[],
    ),
    Case(
        "missing_unmatched", None, "abilities_failed", None,
        "ability_missing", 1, require_toggle=True, omit_ability=True,
        stored=[],
    ),
    Case(
        "invalid_unmatched", [LIGHT], "abilities_failed", None,
        "ability_invalid", 1, require_toggle=True, stored=[LIGHT],
    ),
]


class StaticTransport:
    connected = True

    def __init__(self, payload, error=None):
        self.payload = payload
        self.error = error
        self.calls = 0
        self.timeouts = []

    async def async_connect(self):
        return None

    async def async_stop(self):
        self.connected = False

    async def async_describe(self, device_uuid, *, timeout=None):
        self.calls += 1
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error
        return DeviceDescriptor(copy.deepcopy(self.payload))


def _device():
    return SimpleNamespace(
        uuid="u1", dev_name="thermostat", online=True, hardware="7.0.0")


def _coordinator():
    return SimpleNamespace(
        credentials=SimpleNamespace(user_id="1", key="key", token="t"),
        mqtt_address=("localhost", 2001),
        mqtt_ssl_context=object(),
        http_api_endpoint="https://broker:2004",
        config_entry_id=None,
        async_request_refresh=AsyncMock(),
        data={},
    )


def _payload(case):
    payload = copy.deepcopy(PAYLOAD)
    if case.omit_ability:
        payload.pop("ability", None)
    else:
        payload["ability"] = copy.deepcopy(case.ability)
    return payload


def _catalog(require_toggle):
    data = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    if require_toggle:
        data["match"]["abilities"] = {"all": [TOGGLE]}
    return sign_catalog({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [{
            "id": data["profile"]["id"],
            "version": data["profile"]["version"],
            "hash": "d6-d7-functional",
            "profile": data,
        }],
    })


async def _export_diagnostics(hass, ca_pem, adapter, coordinator):
    coordinator.data = {
        "u1": BrokerDeviceInfo(
            uuid="u1",
            name="thermostat",
            device_type="mts2",
            online=True,
            firmware="7.7.0",
            hardware="7.0.0",
        )
    }
    hass.data[DOMAIN][DEVICE_LIST_COORDINATOR] = coordinator
    hass.data[DOMAIN][BROKER_ADAPTER] = adapter
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://broker:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    config_entry.add_to_hass(hass)
    return await async_get_config_entry_diagnostics(hass, config_entry)


def _assert_no_deferred_descriptor_field(value):
    if isinstance(value, dict):
        assert "descriptor_abilities" not in value
        for item in value.values():
            _assert_no_deferred_descriptor_field(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_deferred_descriptor_field(item)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_d6_d7_ability_exceptions_end_to_end(hass, ca_pem, case):
    previous_domain_data = hass.data.get(DOMAIN)
    coordinator = _coordinator()
    adapter = BrokerProfileAdapter(hass, coordinator)
    adapter._state_store = SimpleNamespace(
        async_load=AsyncMock(return_value=None),
        async_save=AsyncMock(),
    )
    transport = StaticTransport(_payload(case), case.error)

    try:
        with (
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "BrokerMqttTransport",
                return_value=transport,
            ),
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_list_devices",
                AsyncMock(return_value=[_device()]),
            ),
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_revision",
                AsyncMock(return_value={"revision": "abc", "count": 1}),
            ),
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_catalog",
                AsyncMock(return_value=_catalog(case.require_toggle)),
            ),
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "_describe_sleep",
                new=AsyncMock(),
            ) as sleep,
        ):
            # Mount the real EntityComponent before startup fills runtimes.
            component = await setup_entities(
                hass, adapter, HA_CLIMATE, entry())
            assert list(component.entities) == []
            assert len(adapter._ready_listeners) == 1

            await adapter.async_start()
            await hass.async_block_till_done()

            assert adapter.state == "connected"
            assert adapter._generation_published is True
            assert adapter.signature_status == "valid"
            assert adapter.profile_count == 1
            assert adapter.registry is not None
            assert adapter.registry.errors == []
            assert adapter.registry.skipped == []
            assert set(adapter.registry.profiles) == {"meross.mts200.v4s"}
            assert adapter.compile_errors == []
            assert adapter._ready_listeners == []
            assert transport.calls == case.attempts
            assert transport.timeouts == (
                [15.0] + [30.0] * (case.attempts - 1))
            assert sleep.await_count == case.attempts - 1

            # Export before async_stop(), which clears describe reports.
            result = await _export_diagnostics(
                hass, ca_pem, adapter, coordinator)
            _assert_no_deferred_descriptor_field(result)
            serialized = json.dumps(result, sort_keys=True)
            assert len(result["devices"]) == 1
            exported = result["devices"][0]
            assert exported["uuid"] == "u1"
            describe = exported["describe"]
            assert set(describe) == {
                "abilities_state", "source", "attempts", "latency_ms",
                "error_category",
            }
            assert describe["abilities_state"] == case.state
            assert describe["source"] == case.source
            assert describe["attempts"] == case.attempts
            assert isinstance(describe["latency_ms"], int)
            assert describe["latency_ms"] >= 0
            assert describe["error_category"] == case.category
            if case.secret is not None:
                assert case.secret not in serialized

            if case.stored is None:
                assert "u1" not in adapter.descriptors
            else:
                # The raw fact stays in the adapter; exporting it is deferred.
                assert adapter.descriptors["u1"]["abilities"] == case.stored

            if not case.expect_runtime:
                assert adapter.runtimes == {}
                assert adapter.devices_matched == 0
                assert list(component.entities) == []
                assert set(exported) == {
                    "name", "uuid", "type", "firmware_version",
                    "hardware_version", "online", "describe",
                }
                assert "profile" not in exported
                if case.require_toggle:
                    assert adapter.devices_unmatched == 1
                    assert "u1" in adapter._unmatched
                    for ability in case.stored or []:
                        assert ability not in serialized
                else:
                    assert adapter.devices_unmatched == 0
                    assert "u1" in adapter._undescribed
                return

            assert adapter.devices_matched == 1
            runtime = adapter.runtimes["u1"]
            profile = exported["profile"]
            assert set(profile) == {
                "abilities", "effective_abilities", "abilities_unknown",
                "exceptions", "modules", "entities",
            }
            assert profile["abilities"] == list(case.raw)
            assert profile["effective_abilities"] == list(case.effective)
            assert profile["abilities_unknown"] is False
            assert profile["modules"] == ["meross.thermostat@3"]
            assert len(profile["exceptions"]) == 1
            record = profile["exceptions"][0]
            assert record["target"] == MODE
            assert record["action"] == "add"
            assert record["applied"] is True
            assert record["record_version"] == 2
            assert record["firmware"] is None
            assert record["activate"] is None
            assert record["entities"] is None
            assert record["reason"] == (
                "diagnostics fixture: optional thermostat end-to-end")
            assert record["evidence"] == {"kind": "test", "id": "diagnostics"}
            assert "used_by" not in record
            assert "module_validation" not in record

            assert runtime.profile.abilities == case.raw
            assert runtime.profile.effective_abilities == case.effective
            assert runtime.profile.abilities_unknown is False
            assert runtime.profile.modules == ("meross.thermostat@3",)
            assert len(runtime.profile.module_behaviors) == 1
            assert len(runtime.module_runtimes) == 1
            assert runtime.errors == []
            assert runtime.profile.errors == []
            assert "climate" in runtime.profile.entities
            module_runtime = runtime.module_runtimes[0]
            assert isinstance(module_runtime, ThermostatRuntime)
            assert module_runtime.context.abilities == case.effective
            assert module_runtime.context.compiled is runtime.profile
            assert [entity.unique_id for entity in component.entities] == [
                "climate:#BASE:u1:0"]
    finally:
        try:
            await adapter.async_stop()
        finally:
            if previous_domain_data is None:
                hass.data.pop(DOMAIN, None)
            else:
                hass.data[DOMAIN] = previous_domain_data

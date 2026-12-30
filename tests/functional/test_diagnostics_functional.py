"""Functional tests for the compiled-profile diagnostics export (A2-full).

These exercise the real compilation path (compile_profile on a schema-4
profile carrying an ability exception) wrapped in a real DeviceRuntime, then
call async_get_config_entry_diagnostics end to end.
"""
from types import SimpleNamespace

import pytest
from pytest_homeassistant.common import MockConfigEntry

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
from custom_components.meross_local_cloud.profiles.compiler import (
    compile_profile,
)
from custom_components.meross_local_cloud.profiles.models import ProfileMeta
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _compiled_runtime(uuid="uuid-1", abilities=("Appliance.Control.ToggleX",)):
    """Compile a real schema-4 profile (with an ability exception) and wrap it."""
    profile = ProfileMeta(
        id="test.diag", version="1", source="test", digest=None,
        requires_engine=">=3.3",
        data={
            "schema_version": 4,
            "profile": {"id": "test.diag", "version": "1",
                        "requires_engine": ">=3.3"},
            "match": {"type": ["mss310"]},
            "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
            "modules": [{"name": "meross.toggle", "version": "2",
                         "options": {"entity": "switch"}}],
            "exceptions": {"abilities": {"add": [{
                "ability": "Appliance.Control.ElectricityX",
                "reason": "fixture",
                "evidence": {"kind": "test", "id": "x"},
                "firmware": ">=7.6.20 <8.0",
            }]}},
        })
    compiled = compile_profile(profile, abilities, firmware="7.7.0")
    assert compiled.errors == [], compiled.errors
    return DeviceRuntime(uuid, compiled)


async def test_diagnostics_exports_real_compiled_profile(hass, ca_pem):
    """End-to-end: a real compiled runtime is exported in the diagnostics."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    runtime = _compiled_runtime("uuid-1")
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.7.0", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    adapter = SimpleNamespace(
        runtimes={"uuid-1": runtime},
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    profile = result["devices"][0]["profile"]
    # abilities = the raw compile-start snapshot (device-reported), as a list.
    # The exception added ElectricityX: the raw snapshot is unchanged...
    assert isinstance(profile["abilities"], list)
    assert profile["abilities"] == ["Appliance.Control.ToggleX"]
    # ...while the effective set used for compilation includes it.
    assert profile["effective_abilities"] == [
        "Appliance.Control.ElectricityX", "Appliance.Control.ToggleX"]
    assert profile["abilities_unknown"] is False
    # exceptions = the compiled records, as a list of dicts.
    assert isinstance(profile["exceptions"], list)
    assert len(profile["exceptions"]) == 1
    record = profile["exceptions"][0]
    assert isinstance(record, dict)
    assert record["target"] == "Appliance.Control.ElectricityX"
    assert record["applied"] is True


async def test_diagnostics_exports_unknown_abilities(hass, ca_pem):
    """End-to-end: abilities=None exports empty raw + unknown flag + effective."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    runtime = _compiled_runtime("uuid-1", abilities=None)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.7.0", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    adapter = SimpleNamespace(
        runtimes={"uuid-1": runtime},
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    profile = result["devices"][0]["profile"]
    assert profile["abilities"] == []
    assert profile["abilities_unknown"] is True
    assert "Appliance.Control.ElectricityX" in profile["effective_abilities"]

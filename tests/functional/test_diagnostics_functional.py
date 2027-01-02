"""Functional tests for the compiled-profile diagnostics export (A2-full).

These exercise the real compilation path (compile_profile on a schema-4
profile carrying an ability exception) wrapped in a real DeviceRuntime, then
call async_get_config_entry_diagnostics. The covered chain is compilation →
DeviceRuntime → diagnostics export, not describe → adapter startup.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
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


def _compiled_runtime(uuid="uuid-1", abilities=("Appliance.Control.ToggleX",),
                      activate=False):
    """Compile a real schema-4 profile (with an ability exception) and wrap it."""
    exception = {
        "ability": "Appliance.Control.ElectricityX",
        "reason": "fixture",
        "evidence": {"kind": "test", "id": "x"},
        "firmware": ">=7.6.20 <8.0",
    }
    if activate:
        exception.update({
            "activate": "meross.toggle", "entities": ["switch"]})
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
            "exceptions": {"abilities": {"add": [exception]}},
        })
    compiled = compile_profile(profile, abilities, firmware="7.7.0")
    assert compiled.errors == [], compiled.errors
    return DeviceRuntime(uuid, compiled)


async def test_diagnostics_exports_real_compiled_profile(hass, ca_pem):
    """Compilation → DeviceRuntime → diagnostics export of a real runtime."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    runtime = _compiled_runtime("uuid-1", activate=True)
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
    # abilities = the raw caller-supplied compiler input, exported as a list.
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
    assert record == {
        "kind": "ability",
        "target": "Appliance.Control.ElectricityX",
        "action": "add",
        "firmware": ">=7.6.20 <8.0",
        "evidence": {"kind": "test", "id": "x"},
        "activate": "meross.toggle",
        "entities": ["switch"],
        "reason": "fixture",
        "applied": True,
        "record_version": 2,
        "module_validation": {
            "status": "valid",
            "reason": None,
            "entities": [{"key": "switch", "status": "present"}],
        },
    }
    assert "used_by" not in record
    assert profile["modules"] == ["meross.toggle@2"]


async def test_diagnostics_exports_unknown_abilities(hass, ca_pem):
    """Direct compiler input None: compilation → runtime → diagnostics export."""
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


FIXTURES = Path(__file__).parent.parent / "fixtures" / "diagnostics"


def _m3_compiled(fixture_name, firmware="7.7.0", unknown=False):
    """Compile a real M3 family fixture from tests/fixtures/diagnostics."""
    data = yaml.safe_load((FIXTURES / fixture_name).read_text())
    meta = ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None,
        requires_engine=data["profile"].get("requires_engine"), data=data)
    abilities = None if unknown else set((data.get("payloads") or {}).keys())
    compiled = compile_profile(meta, abilities, firmware=firmware)
    assert compiled.errors == [], compiled.errors
    return compiled


async def _exported_m3_profile(hass, ca_pem, compiled, uuid="uuid-1"):
    """Run the real diagnostics flow and return the exported "profile"."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    runtime = DeviceRuntime(uuid, compiled)
    device = BrokerDeviceInfo(
        uuid=uuid, name="prise", device_type="mss310",
        online=True, firmware="7.7.0", hardware="7.0.0")
    coordinator = SimpleNamespace(data={uuid: device})
    adapter = SimpleNamespace(
        runtimes={uuid: runtime},
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }
    result = await async_get_config_entry_diagnostics(hass, entry)
    return result["devices"][0]["profile"]


async def test_diagnostics_exports_m3_light_modules_and_exceptions(
        hass, ca_pem):
    compiled = _m3_compiled("msl610_light_exceptions.yaml")
    profile = await _exported_m3_profile(hass, ca_pem, compiled)

    assert profile["modules"] == ["meross.light@2"]
    # Aucune entité riche sur ce profil (mesuré) : conteneurs omis.
    assert "entities" not in profile
    assert "subdevices" not in profile
    records = profile["exceptions"]
    assert len(records) == 5
    assert all(record["record_version"] == 2 for record in records)
    assert all("used_by" not in record for record in records)
    assert all("module_validation" not in record for record in records)
    dummy_x = next(
        r for r in records if r["target"] == "Appliance.Control.DummyX")
    assert dummy_x["applied"] is True
    assert dummy_x["reason"] == "diagnostics fixture: firmware-gated add"
    assert dummy_x["evidence"] == {"kind": "test", "id": "diagnostics"}
    assert dummy_x["firmware"] == ">=7.6.20 <8.0"
    assert "Appliance.Control.DummyX" in profile["effective_abilities"]
    assert "Appliance.Control.DummyX" not in profile["abilities"]
    assert profile["abilities_unknown"] is False
    json.dumps(profile)  # export complet JSON-sérialisable


async def test_diagnostics_exports_m3_cover_quirks(hass, ca_pem):
    compiled = _m3_compiled("mrs100_cover_exceptions.yaml")
    profile = await _exported_m3_profile(hass, ca_pem, compiled)

    assert profile["modules"] == ["meross.cover@2"]
    entities = profile["entities"]
    assert set(entities) == {
        "cover", "open_duration", "close_duration", "start_calibration"}
    for details in entities.values():
        assert len(details["quirks"]) == 1
        assert "capabilities" not in details


async def test_diagnostics_exports_m3_garage_quirks(hass, ca_pem):
    compiled = _m3_compiled("garage_exceptions.yaml")
    profile = await _exported_m3_profile(hass, ca_pem, compiled)

    assert profile["modules"] == ["meross.garage@2"]
    assert len(profile["entities"]["door"]["quirks"]) == 1


async def test_diagnostics_exports_m3_thermostat_capabilities(hass, ca_pem):
    compiled = _m3_compiled("mts200_thermostat_exceptions.yaml")
    profile = await _exported_m3_profile(hass, ca_pem, compiled)

    assert profile["modules"] == ["meross.thermostat@2"]
    assert profile["entities"]["climate"]["capabilities"]


async def test_diagnostics_exports_m3_hub_subdevices(hass, ca_pem):
    compiled = _m3_compiled("msh300_hub_exceptions.yaml")
    profile = await _exported_m3_profile(hass, ca_pem, compiled)

    assert profile["modules"] == ["meross.hub@2"]
    # Entité top-level "online" sans quirks/capabilities : omise (mesuré).
    assert "entities" not in profile
    subdevices = profile["subdevices"]
    # Seul mts100/climate a des données riches sur ce profil (mesuré).
    assert set(subdevices) == {"subdevice:2"}
    assert subdevices["subdevice:2"]["name"] == "mts100"
    assert subdevices["subdevice:2"]["entities"]["climate"]["capabilities"]


async def test_diagnostics_m3_exception_firmware_gating(hass, ca_pem):
    matched = _m3_compiled("msl610_light_exceptions.yaml", firmware="7.7.0")
    unmatched = _m3_compiled("msl610_light_exceptions.yaml", firmware=None)

    matched_profile = await _exported_m3_profile(
        hass, ca_pem, matched, uuid="uuid-1")
    unmatched_profile = await _exported_m3_profile(
        hass, ca_pem, unmatched, uuid="uuid-2")

    def dummy_x(profile):
        return next(r for r in profile["exceptions"]
                    if r["target"] == "Appliance.Control.DummyX")

    assert dummy_x(matched_profile)["applied"] is True
    assert "Appliance.Control.DummyX" in matched_profile["effective_abilities"]
    assert dummy_x(unmatched_profile)["applied"] is False
    assert "Appliance.Control.DummyX" not in unmatched_profile[
        "effective_abilities"]


async def test_diagnostics_exports_m3_unknown_abilities(hass, ca_pem):
    compiled = _m3_compiled("mts200_thermostat_exceptions.yaml", unknown=True)
    profile = await _exported_m3_profile(hass, ca_pem, compiled)

    assert profile["abilities"] == []
    assert profile["abilities_unknown"] is True
    assert profile["modules"] == ["meross.thermostat@2"]


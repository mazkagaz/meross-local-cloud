"""Frame-driven schema 3 / schema 4 parity for the activated M3 profiles."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import yaml

from device_simulator import MSL610Simulator, MRS100Simulator
from helpers import start_adapter_with_bus
from mqtt_bus import InMemoryMqttBus

from custom_components.meross_local_cloud.common import calculate_id
from custom_components.meross_local_cloud.profiles import (
    ENGINE_VERSION,
    DeviceRuntime,
    ProfileMeta,
    compile_profile,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "profiles"
UUID = "00000000-0000-0000-0000-000000000001"


def _entry(name, requires=None, source=None):
    data = yaml.safe_load((FIXTURES / name).read_text(encoding="utf-8"))
    return {
        "id": data["profile"]["id"],
        "version": data["profile"]["version"],
        "requires_engine": requires,
        "hash": "functional",
        **({"source": source} if source else {}),
        "profile": data,
    }


def _compile(name, abilities):
    data = yaml.safe_load((FIXTURES / name).read_text(encoding="utf-8"))
    meta = ProfileMeta(
        id=data["profile"]["id"], version=data["profile"]["version"],
        source="test", digest=None,
        requires_engine=data["profile"].get("requires_engine"), data=data)
    return compile_profile(meta, abilities)


def _normalized(compiled):
    result = {}
    for key, entity in compiled.entities.items():
        item = asdict(entity)
        for field in ("uid", "capabilities", "requires"):
            item.pop(field, None)
        result[key] = item
    return result


def _unique_ids(compiled):
    return {
        key: calculate_id(entity.platform, UUID, entity.channel or 0,
                          list(entity.legacy_classifiers))
        for key, entity in compiled.entities.items()
    }


async def _assert_migration(hass, simulator, v3_name, v4_name, v4_id,
                            abilities):
    bus = InMemoryMqttBus()
    bus.add(simulator)
    catalog = {
        "schema_version": 1,
        "revision": "rev1",
        "engine": {"version": ENGINE_VERSION, "modules": []},
        "profiles": [
            _entry(v3_name),
            _entry(v4_name, requires=">=3.2"),
        ],
    }
    adapter = await start_adapter_with_bus(
        hass, bus, [], [simulator.uuid], catalog)
    runtime = adapter.runtimes[simulator.uuid]
    try:
        assert runtime.profile.profile_id == v4_id
        v3 = _compile(v3_name, abilities)
        assert _normalized(v3) == _normalized(runtime.profile)
        assert _unique_ids(v3) == _unique_ids(runtime.profile)
    finally:
        await adapter.async_stop()


async def test_msl610_schema3_schema4_parity(hass):
    await _assert_migration(
        hass, MSL610Simulator(), "msl610.yaml", "msl610_v4.yaml",
        "meross.msl610.v4",
        ["Appliance.Control.Light", "Appliance.Control.ToggleX"])


async def test_mrs100_schema3_schema4_parity(hass):
    await _assert_migration(
        hass, MRS100Simulator(), "mrs100.yaml", "mrs100_v4.yaml",
        "meross.mrs100.v4",
        ["Appliance.RollerShutter.State", "Appliance.RollerShutter.Position",
         "Appliance.RollerShutter.Config", "Appliance.RollerShutter.Adjust",
         "Appliance.Control.Light"])


async def test_msl610_v4_commands_are_applied(hass):
    simulator = MSL610Simulator()
    bus = InMemoryMqttBus()
    bus.add(simulator)
    catalog = {
        "schema_version": 1, "revision": "rev1",
        "engine": {"version": ENGINE_VERSION, "modules": []},
        "profiles": [_entry("msl610.yaml"),
                     _entry("msl610_v4.yaml", requires=">=3.2")],
    }
    adapter = await start_adapter_with_bus(
        hass, bus, [], [simulator.uuid], catalog)
    runtime = adapter.runtimes[simulator.uuid]
    light = runtime.entities["light"].values
    try:
        simulator.emit_light()
        simulator.emit_toggle()
        from helpers import wait_for
        assert await wait_for(lambda: light.get("brightness") == 50)
        await adapter.async_send(
            simulator.uuid, "Appliance.Control.Light", "SET",
            {"channel": 0, "light": {"capacity": 4, "luminance": 30}})
        assert simulator.light["luminance"] == 30
        assert light["brightness"] == 30
    finally:
        await adapter.async_stop()


async def test_mrs100_v4_position_is_applied(hass):
    simulator = MRS100Simulator()
    bus = InMemoryMqttBus()
    bus.add(simulator)
    catalog = {
        "schema_version": 1, "revision": "rev1",
        "engine": {"version": ENGINE_VERSION, "modules": []},
        "profiles": [_entry("mrs100.yaml"),
                     _entry("mrs100_v4.yaml", requires=">=3.2")],
    }
    adapter = await start_adapter_with_bus(
        hass, bus, [], [simulator.uuid], catalog)
    cover = adapter.runtimes[simulator.uuid].entities["cover"]
    try:
        await adapter.async_send(
            simulator.uuid, "Appliance.RollerShutter.Position", "SET",
            {"position": {"channel": 0, "position": 65}})
        assert simulator.position == 65
        assert cover.values["position"] == 65
    finally:
        await adapter.async_stop()


async def test_override_profile_wins_over_bundled_v4(hass):
    simulator = MSL610Simulator()
    bus = InMemoryMqttBus()
    bus.add(simulator)
    catalog = {
        "schema_version": 1, "revision": "rev1",
        "engine": {"version": ENGINE_VERSION, "modules": []},
        "profiles": [
            _entry("msl610_v4.yaml", requires=">=3.2"),
            _entry("msl610.yaml", source="override"),
        ],
    }
    adapter = await start_adapter_with_bus(
        hass, bus, [], [simulator.uuid], catalog)
    try:
        assert adapter.runtimes[simulator.uuid].profile.profile_id == (
            "meross.msl610")
    finally:
        await adapter.async_stop()


async def test_msl610_slim_schema4_parity(hass):
    await _assert_migration(
        hass, MSL610Simulator(), "msl610.yaml", "msl610_v4s.yaml",
        "meross.msl610.v4s",
        ["Appliance.Control.Light", "Appliance.Control.ToggleX"])


async def test_mrs100_slim_schema4_parity(hass):
    await _assert_migration(
        hass, MRS100Simulator(), "mrs100.yaml", "mrs100_v4s.yaml",
        "meross.mrs100.v4s",
        ["Appliance.RollerShutter.State", "Appliance.RollerShutter.Position",
         "Appliance.RollerShutter.Config", "Appliance.RollerShutter.Adjust",
         "Appliance.Control.Light"])


async def test_documented_overlap_compiles_in_ha_context(hass):
    data = yaml.safe_load(
        (FIXTURES / "mrs100_v4s.yaml").read_text(encoding="utf-8"))
    data["payloads"] = {
        "Appliance.RollerShutter.Position": {
            "x-allow-overlap": "MRS100 firmware reports a signed position",
            "methods": ["GETACK", "PUSH"],
            "content": "control",
            "fields": {"position": {"type": "integer"}},
        },
    }
    compiled = compile_profile(ProfileMeta(
        id="test.overlap-functional", version="1", source="test",
        digest=None, requires_engine=">=3.3", data=data), [
            "Appliance.RollerShutter.State",
            "Appliance.RollerShutter.Position",
            "Appliance.RollerShutter.Config",
            "Appliance.RollerShutter.Adjust", "Appliance.Control.Light",
        ])
    assert compiled.errors == []
    assert compiled.namespaces[
        "Appliance.RollerShutter.Position"].fields["position"] == {
            "type": "integer"}


async def test_m3_2_b_capabilities_own_payloads_in_ha_context(hass):
    from custom_components.meross_local_cloud.profiles import (
        DEFAULT_CAPABILITIES,
    )

    for name, namespace in (
            ("meross.cap.energy.electricity", "Appliance.Control.Electricity"),
            ("meross.cap.energy.electricityx", "Appliance.Control.ElectricityX"),
            ("meross.cap.energy.consumptionx", "Appliance.Control.ConsumptionX"),
            ("meross.cap.energy.consumptionh", "Appliance.Control.ConsumptionH"),
            ("meross.cap.thermostat.mode",
             "Appliance.Control.Thermostat.Mode"),
            ("meross.cap.thermostat.schedule",
             "Appliance.Control.Thermostat.Schedule"),
            ("meross.cap.garage.door", "Appliance.GarageDoor.State"),
            ("meross.cap.garage.config",
             "Appliance.GarageDoor.MultipleConfig"),
            ("meross.cap.hub.online", "Appliance.System.Online")):
        capability = DEFAULT_CAPABILITIES.find(name, "^2")
        assert capability is not None, name
        assert namespace in capability.payloads, name


async def test_entity_plan_provenance_in_ha_context(hass):
    compiled = _compile("msl610_v4s.yaml", [
        "Appliance.Control.Light", "Appliance.Control.ToggleX"])
    assert compiled.errors == []
    plan = compiled.plans["light"]
    assert plan.field_provenance("brightness").source == "capability"
    assert plan.field_provenance("brightness").name == (
        "meross.cap.light.light")
    assert plan.command_provenance("turn_on").name == (
        "meross.cap.light.light")


async def test_toggle_and_energy_v3_modules_in_ha_context(hass):
    data = yaml.safe_load(
        (FIXTURES / "mss305_v4.yaml").read_text(encoding="utf-8"))
    data["modules"] = [
        {**module, "version": "3"}
        if module["name"] in ("meross.toggle", "meross.energy")
        else module
        for module in data["modules"]
    ]
    compiled = compile_profile(ProfileMeta(
        id="test.mss305.v3", version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data),
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])
    assert compiled.errors == []
    assert "power" in compiled.plans
    assert compiled.plans["switch"].command_provenance("turn_on").name == (
        "meross.cap.onoff.togglex")


async def test_thermostat_garage_hub_v3_in_ha_context(hass):
    cases = (
        ("mts200_v4.yaml", {"meross.thermostat": "3"},
         ["Appliance.Control.Thermostat.Mode"]),
        ("garage_v4.yaml", {"meross.garage": "3"},
         ["Appliance.GarageDoor.State"]),
        ("msh300_v4.yaml", {"meross.hub": "3"},
         ["Appliance.System.Online"]),
    )
    for name, versions, abilities in cases:
        data = yaml.safe_load((FIXTURES / name).read_text(encoding="utf-8"))
        data["modules"] = [
            {**module, "version": versions.get(
                module["name"], module["version"])}
            for module in data["modules"]
        ]
        compiled = compile_profile(ProfileMeta(
            id=data["profile"]["id"], version="1", source="test",
            digest=None, requires_engine=">=3.3", data=data), abilities)
        assert compiled.errors == [], name
        assert compiled.plans, name


async def test_activated_slim_profiles_in_ha_context(hass):
    cases = (
        ("mss110_v4s.yaml", ["Appliance.Control.ToggleX"]),
        ("mss305_v4s.yaml", ["Appliance.Control.ToggleX",
                             "Appliance.Control.Electricity"]),
        ("mss310_v4s.yaml", ["Appliance.Control.ToggleX",
                             "Appliance.Control.Electricity"]),
        ("mts200_v4s.yaml", ["Appliance.Control.Thermostat.Mode"]),
        ("mts300_v4s.yaml", ["Appliance.Control.Thermostat.Mode"]),
        ("garage_v4s.yaml", ["Appliance.GarageDoor.State"]),
        ("msh300_v4s.yaml", ["Appliance.System.Online"]),
    )
    for name, abilities in cases:
        compiled = _compile(name, abilities)
        assert compiled.errors == [], name
        assert compiled.plans, name

    mss = _compile(
        "mss310_v4s.yaml",
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])
    runtime = DeviceRuntime("u1", mss)
    runtime.dispatch("Appliance.Control.ToggleX", "PUSH", {
        "togglex": [{"channel": 0, "onoff": 1}]})
    runtime.dispatch("Appliance.Control.Electricity", "PUSH", {
        "channel": 0,
        "electricity": {"power": 1234, "voltage": 2301,
                        "current": 536, "consumption": 5000},
    })
    assert runtime.entities["switch"].values["onoff"] == 1
    assert runtime.entities["power"].values["value"] == 1.234


async def test_builder_entities_keep_entity_plans(hass):
    compiled = _compile("garage_v4.yaml", ["Appliance.GarageDoor.State"])
    assert compiled.errors == []
    assert compiled.entities
    assert set(compiled.entities) <= set(compiled.plans)

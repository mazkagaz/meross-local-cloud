"""Tests for M3 family capabilities, builders, runtimes and subdevices."""
from __future__ import annotations

from pathlib import Path

import yaml

from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime
from custom_components.meross_local_cloud.profiles import (
    DEFAULT_CAPABILITIES,
    DEFAULT_ENTITY_MODULES,
    ProfileMeta,
    compile_profile,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "profiles"


def _compile(name, abilities):
    data = yaml.safe_load((FIXTURES / name).read_text(encoding="utf-8"))
    meta = ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None,
        requires_engine=data["profile"].get("requires_engine"), data=data)
    return compile_profile(meta, abilities)


def test_m3_capabilities_and_modules_are_registered():
    for name in (
            "meross.cap.light.light", "meross.cap.cover.rollershutter",
            "meross.cap.thermostat.mode", "meross.cap.garage.door",
            "meross.cap.hub.online"):
        assert DEFAULT_CAPABILITIES.find(name, "^1") is not None
    for name in ("meross.light", "meross.cover", "meross.thermostat",
                 "meross.garage", "meross.hub"):
        assert DEFAULT_ENTITY_MODULES.get(name, "2") is not None


def test_light_entity_combines_state_and_movement():
    compiled = _compile(
        "msl610_v4.yaml",
        ["Appliance.Control.Light", "Appliance.Control.ToggleX"])
    light = compiled.entities["light"]
    assert light.state.fields["brightness"].path == "light.luminance"
    assert light.movement.fields["onoff"].path == "onoff"
    assert light.movement.select_path == "togglex"
    assert light.commands["set_color_temp"].payload["light"]["luminance"] == (
        "$brightness")


def test_thermostat_runtime_and_dormant_fixture():
    compiled = _compile(
        "mts200_v4.yaml", ["Appliance.Control.Thermostat.Mode"])
    assert compiled.errors == []
    assert compiled.entities["climate"].platform == "climate"
    assert compiled.module_behaviors
    assert compiled.subdevices == ()


def test_hub_subdevices_compile_with_templates():
    compiled = _compile("msh300_v4.yaml", ["Appliance.System.Online"])
    assert compiled.errors == []
    assert compiled.entities["online"].channel is None
    assert compiled.subdevices
    assert all(template.entities for template in compiled.subdevices)


def test_thermostat_runtime_dispatch_updates_climate():
    compiled = _compile(
        "mts200_v4.yaml", ["Appliance.Control.Thermostat.Mode"])
    runtime = DeviceRuntime("t1", compiled)
    changed = runtime.dispatch(
        "Appliance.Control.Thermostat.Mode", "PUSH",
        {"mode": [{"channel": 0, "currentTemp": 215, "targetTemp": 220,
                   "mode": 1, "onoff": 1, "state": 1,
                   "min": 50, "max": 350}]})
    assert changed
    values = runtime.entities["climate"].values
    assert values["current_temperature"] == 21.5
    assert values["target_temperature"] == 22.0


def test_hub_runtime_discovers_declared_subdevice_only():
    compiled = _compile("msh300_v4.yaml", ["Appliance.System.Online"])
    runtime = DeviceRuntime("h1", compiled)
    runtime.dispatch(
        "Appliance.Hub.Sensor.All", "PUSH",
        {"all": [{"id": "sub1", "ms100": {}},
                 {"id": "unknown", "notATemplate": {}}]})
    assert "sub1" in runtime.subdevices
    assert "unknown" not in runtime.subdevices


def test_family_builder_compiles_without_abilities():
    compiled = _compile("mrs100_v4.yaml", [])
    assert compiled.errors == []
    assert "cover" in compiled.entities


def test_m3_2_v2_capabilities_are_registered():
    for name, namespace in (
            ("meross.cap.thermostat.mode",
             "Appliance.Control.Thermostat.Mode"),
            ("meross.cap.thermostat.schedule",
             "Appliance.Control.Thermostat.Schedule"),
            ("meross.cap.garage.door", "Appliance.GarageDoor.State"),
            ("meross.cap.garage.config",
             "Appliance.GarageDoor.MultipleConfig"),
            ("meross.cap.hub.online", "Appliance.System.Online")):
        capability = DEFAULT_CAPABILITIES.find(name, "^2")
        assert capability is not None
        assert namespace in capability.payloads


def test_m3_2_f_v3_modules_use_v2_capabilities():
    for name, capability in (
            ("meross.thermostat", "meross.cap.thermostat.mode"),
            ("meross.garage", "meross.cap.garage.door"),
            ("meross.hub", "meross.cap.hub.online")):
        module = DEFAULT_ENTITY_MODULES.get(name, "3")
        assert module is not None, name
        assert any(
            candidate.name == capability and candidate.range == "^2"
            for compose in module.composes
            for candidate in getattr(compose, "candidates", ()))


def _compile_v3(name, versions, abilities):
    data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text(
        encoding="utf-8"))
    data["modules"] = [
        {**module, "version": versions.get(module["name"], module["version"])}
        for module in data["modules"]
    ]
    return compile_profile(ProfileMeta(
        id=data["profile"]["id"], version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data), abilities)


def test_thermostat_v3_runtime_keeps_the_schedule():
    from datetime import datetime, timezone

    compiled = _compile_v3(
        "mts200_v4", {"meross.thermostat": "3"},
        ["Appliance.Control.Thermostat.Mode"])
    assert compiled.errors == []
    runtime = DeviceRuntime("u1", compiled)
    assert runtime.dispatch("Appliance.Control.Thermostat.Schedule", "PUSH", {
        "mon": [[60, 210]]}) > 0
    thermostat = next(
        item for item in runtime.module_runtimes
        if hasattr(item, "calendar_events"))
    start = datetime(2026, 1, 5, tzinfo=timezone.utc)
    events = thermostat.calendar_events(start, start.replace(hour=23))
    assert events[0].summary == "21 °C"


def test_hub_v3_runtime_discovers_declared_subdevices():
    compiled = _compile_v3(
        "msh300_v4", {"meross.hub": "3"},
        ["Appliance.System.Online"])
    assert compiled.errors == []
    runtime = DeviceRuntime("h1", compiled)
    runtime.dispatch(
        "Appliance.Hub.Sensor.All", "PUSH",
        {"all": [{"id": "sub1", "ms100": {}},
                 {"id": "unknown", "notATemplate": {}}]})
    assert "sub1" in runtime.subdevices
    assert "unknown" not in runtime.subdevices


def test_mts300_v3_schedule_uses_the_family_scale():
    from datetime import datetime, timezone

    compiled = _compile_v3(
        "mts300_v4", {"meross.thermostat": "3"},
        ["Appliance.Control.Thermostat.Mode"])
    assert compiled.errors == []
    runtime = DeviceRuntime("u1", compiled)
    assert runtime.dispatch(
        "Appliance.Control.Thermostat.ScheduleB", "PUSH", {
            "mon": [[60, 2100]]}) > 0
    thermostat = next(
        item for item in runtime.module_runtimes
        if hasattr(item, "calendar_events"))
    start = datetime(2026, 1, 5, tzinfo=timezone.utc)
    events = thermostat.calendar_events(start, start.replace(hour=23))
    assert events[0].summary == "21 °C"


def test_module_manifests_have_explicit_quirks():
    from custom_components.meross_local_cloud.profiles import DEFAULT_ENTITY_MODULES
    for module in DEFAULT_ENTITY_MODULES.manifest():
        assert isinstance(module["quirks"], list)


def test_optional_energy_module_is_gated_by_electricity_ability():
    from copy import deepcopy
    data = {
        "schema_version": 4,
        "profile": {"id": "test.mss.optional", "version": "1",
                    "requires_engine": ">=3.4.0"},
        "match": {"type": ["mss"]},
        "entities": [
            {"key": "switch", "platform": "switch", "channel": 0},
            {"key": "power", "platform": "sensor", "channel": 0},
            {"key": "voltage", "platform": "sensor", "channel": 0},
            {"key": "current", "platform": "sensor", "channel": 0},
            {"key": "consumption", "platform": "sensor", "channel": 0},
        ],
        "modules": [
            {"name": "meross.toggle", "version": "3", "options": {
                "entity": "switch",
                "capabilities": {"onoff": {
                    "select": "meross.cap.onoff.togglex",
                    "options": {"payload_shape": "object"},
                }},
            }},
            {"name": "meross.energy", "version": "3", "optional": True,
             "options": {"source": "power", "capabilities": {
                 "electricity": {
                     "select": "meross.cap.energy.electricity",
                 },
             }}},
        ],
    }
    meta = ProfileMeta(
        id="test.mss.optional", version="1", source="test", digest=None,
        requires_engine=">=3.4.0", data=deepcopy(data))
    without = compile_profile(meta, ["Appliance.Control.ToggleX"])
    with_electricity = compile_profile(
        meta, ["Appliance.Control.ToggleX",
               "Appliance.Control.Electricity"])
    assert without.errors == []
    assert set(without.entities) == {"switch"}
    assert without.energy is None
    assert with_electricity.errors == []
    assert "energy_total" in with_electricity.entities
    assert with_electricity.energy is not None

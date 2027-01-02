"""Spec alignment tests for schema 4 modules and capabilities."""
from __future__ import annotations

from dataclasses import asdict

import pytest
from pathlib import Path

import yaml

from custom_components.meross_local_cloud.profiles import (
    DEFAULT_CAPABILITIES,
    DEFAULT_ENTITY_MODULES,
    DeviceRuntime,
    ProfileMeta,
    compile_profile,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "profiles"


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
        for field in ("capabilities", "requires"):
            item.pop(field, None)
        result[key] = item
    return result


def test_capability_v2_owns_payloads():
    capability = DEFAULT_CAPABILITIES.find("meross.cap.cover.rollershutter", "^2")
    assert capability is not None
    assert set(capability.payloads) == {
        "Appliance.RollerShutter.State",
        "Appliance.RollerShutter.Position",
    }
    assert "payloads" in capability.contract()


def test_module_manifest_exposes_entity_defaults():
    modules = {
        item["name"]: item
        for item in DEFAULT_ENTITY_MODULES.manifest()
        if item["version"] == "3"
    }
    cover = modules["meross.cover"]["provides"]["entities"]
    position = next(item for item in cover if item["key"] == "position")
    assert position["defaults"]["unit"] == "%"
    assert position["defaults"]["min_value"] == 0


def test_profile_cannot_declare_capability_payload_namespace():
    data = yaml.safe_load(
        (FIXTURES / "mrs100_v4s.yaml").read_text(encoding="utf-8"))
    data["payloads"] = {
        "Appliance.RollerShutter.Position": {
            "methods": ["GETACK", "PUSH"],
            "content": "control",
            "fields": {},
        },
    }
    meta = ProfileMeta(
        id="test.overlap", version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data)
    compiled = compile_profile(meta, [
        "Appliance.RollerShutter.State", "Appliance.RollerShutter.Position",
        "Appliance.RollerShutter.Config", "Appliance.RollerShutter.Adjust",
        "Appliance.Control.Light",
    ])
    assert any("cannot be declared in profile payloads" in error
               for error in compiled.errors)


def test_slim_profiles_match_schema3_entities():
    cases = (
        ("msl610.yaml", "msl610_v4s.yaml",
         ["Appliance.Control.Light", "Appliance.Control.ToggleX"]),
        ("mrs100.yaml", "mrs100_v4s.yaml",
         ["Appliance.RollerShutter.State", "Appliance.RollerShutter.Position",
          "Appliance.RollerShutter.Config", "Appliance.RollerShutter.Adjust",
          "Appliance.Control.Light"]),
    )
    for v3_name, v4_name, abilities in cases:
        v3 = _compile(v3_name, abilities)
        v4 = _compile(v4_name, abilities)
        assert v4.errors == []
        assert _normalized(v3) == _normalized(v4)


def test_every_module_entity_exposes_defaults():
    for module in DEFAULT_ENTITY_MODULES.manifest():
        for entity in module["provides"]["entities"]:
            assert isinstance(entity.get("defaults"), dict), (
                module["name"], module["version"], entity["key"])


def test_dormant_module_defaults_match_schema3_metadata():
    modules = {
        (item["name"], item["version"]): item
        for item in DEFAULT_ENTITY_MODULES.manifest()
    }
    garage = modules[("meross.garage", "2")]["provides"]["entities"][0]
    assert garage["defaults"] == {
        "name": "Garage door", "device_class": "garage"}
    hub = modules[("meross.hub", "2")]["provides"]["entities"][0]
    assert hub["defaults"]["device_class"] == "connectivity"
    assert hub["defaults"]["entity_category"] == "diagnostic"
    thermostat = modules[("meross.thermostat", "2")]["provides"]["entities"][0]
    assert thermostat["defaults"]["name"] == "Thermostat"
    assert thermostat["defaults"]["capabilities"]["temp_step"] == 0.5


def test_documented_overlap_allows_profile_override():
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
        id="test.overlap-allowed", version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data), [
            "Appliance.RollerShutter.State",
            "Appliance.RollerShutter.Position",
            "Appliance.RollerShutter.Config",
            "Appliance.RollerShutter.Adjust", "Appliance.Control.Light",
        ])
    assert compiled.errors == []
    position = compiled.namespaces["Appliance.RollerShutter.Position"]
    assert position.fields["position"] == {"type": "integer"}


def test_empty_overlap_justification_is_rejected():
    data = yaml.safe_load(
        (FIXTURES / "mrs100_v4s.yaml").read_text(encoding="utf-8"))
    data["payloads"] = {
        "Appliance.RollerShutter.Position": {
            "x-allow-overlap": "",
            "methods": ["GETACK", "PUSH"],
            "content": "control",
            "fields": {},
        },
    }
    compiled = compile_profile(ProfileMeta(
        id="test.overlap-empty", version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data), [
            "Appliance.RollerShutter.State",
            "Appliance.RollerShutter.Position",
            "Appliance.RollerShutter.Config",
            "Appliance.RollerShutter.Adjust", "Appliance.Control.Light",
        ])
    assert any("non-empty x-allow-overlap" in error
               for error in compiled.errors)


def test_m3_2_b_capabilities_own_their_payloads():
    expected = {
        ("meross.cap.energy.electricity", "Appliance.Control.Electricity"),
        ("meross.cap.energy.electricityx", "Appliance.Control.ElectricityX"),
        ("meross.cap.energy.consumptionx", "Appliance.Control.ConsumptionX"),
        ("meross.cap.energy.consumptionh", "Appliance.Control.ConsumptionH"),
        ("meross.cap.thermostat.mode", "Appliance.Control.Thermostat.Mode"),
        ("meross.cap.thermostat.schedule",
         "Appliance.Control.Thermostat.Schedule"),
        ("meross.cap.garage.door", "Appliance.GarageDoor.State"),
        ("meross.cap.garage.config",
         "Appliance.GarageDoor.MultipleConfig"),
        ("meross.cap.hub.online", "Appliance.System.Online"),
    }
    for name, namespace in expected:
        capability = DEFAULT_CAPABILITIES.find(name, "^2")
        assert capability is not None, name
        assert namespace in capability.payloads, name


def test_m3_2_b_namespaces_are_globally_owned():
    for namespace in (
            "Appliance.Control.Electricity", "Appliance.Control.ElectricityX",
            "Appliance.Control.ConsumptionX", "Appliance.Control.ConsumptionH",
            "Appliance.Control.Thermostat.Mode",
            "Appliance.Control.Thermostat.Schedule",
            "Appliance.GarageDoor.State",
            "Appliance.GarageDoor.MultipleConfig",
            "Appliance.System.Online"):
        data = {
            "schema_version": 4,
            "profile": {"id": "test.owned", "version": "1",
                        "requires_engine": ">=3.3"},
            "match": {"type": ["test"]},
            "payloads": {namespace: {
                "methods": ["GETACK", "PUSH"], "content": "state",
                "fields": {}}},
            "entities": [],
            "modules": [],
        }
        compiled = compile_profile(ProfileMeta(
            id="test.owned", version="1", source="test", digest=None,
            requires_engine=">=3.3", data=data), [])
        assert any(namespace in error for error in compiled.errors), namespace
        data["payloads"][namespace]["x-allow-overlap"] = "capture variant"
        allowed = compile_profile(ProfileMeta(
            id="test.owned", version="1", source="test", digest=None,
            requires_engine=">=3.3", data=data), [])
        assert not any(namespace in error for error in allowed.errors), namespace


def test_entity_plan_carries_provenance():
    v4 = _compile("msl610_v4s.yaml", [
        "Appliance.Control.Light", "Appliance.Control.ToggleX"])
    assert v4.errors == []
    plan = v4.plans["light"]
    assert plan.field_provenance("brightness").name == (
        "meross.cap.light.light")
    assert plan.field_provenance("brightness").source == "capability"
    assert plan.field_provenance("onoff", movement=True).name == (
        "meross.cap.onoff.togglex")
    assert plan.command_provenance("turn_on").name == (
        "meross.cap.light.light")


def _plan_module(state=(), commands=(), composes=()):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityModuleRegistry, EntityTemplate,
    )

    module = EntityModuleDefinition(
        name="test.plan", version="1", min_engine=">=3.3",
        entities=(EntityTemplate(
            key="light", platform="light", state=tuple(state),
            commands=tuple(commands)),),
        composes=tuple(composes),
    )
    return EntityModuleRegistry([module])


def _plan_profile(module):
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        compile_profile_v4,
    )

    data = {
        "schema_version": 4,
        "profile": {"id": "test.plan", "version": "1",
                    "requires_engine": ">=3.3"},
        "match": {"type": ["test"]},
        "entities": [{"key": "light", "platform": "light", "channel": 0}],
        "modules": [{"name": "test.plan", "version": "1", "options": {}}],
    }
    return compile_profile_v4(
        ProfileMeta(id="test.plan", version="1", source="test", digest=None,
                    requires_engine=">=3.3", data=data),
        ["Appliance.Control.Light", "Appliance.Control.ToggleX"],
        entity_modules=module)


def test_entity_plan_rejects_state_path_collision():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, FieldBinding,
    )

    candidate = CapabilityCandidate("meross.cap.light.light", "^2")
    groups = (CapabilityGroup("first", (candidate,)),
              CapabilityGroup("second", (candidate,)))
    module = _plan_module(
        state=(FieldBinding("first", "brightness", "first"),
               FieldBinding("second", "brightness", "second")),
        composes=groups)
    compiled = _plan_profile(module)
    assert any("collision on state path" in error
               for error in compiled.errors)


def test_entity_plan_rejects_command_collision():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, CommandBinding,
    )

    candidate = CapabilityCandidate("meross.cap.light.light", "^2")
    groups = (CapabilityGroup("first", (candidate,)),
              CapabilityGroup("second", (candidate,)))
    module = _plan_module(
        commands=(CommandBinding("first", "turn_on", "switch"),
                  CommandBinding("second", "turn_on", "switch")),
        composes=groups)
    compiled = _plan_profile(module)
    assert any("collision on command" in error for error in compiled.errors)


def test_entity_plan_rejects_duplicate_entity_key():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityModuleRegistry, EntityTemplate,
    )

    candidate = CapabilityCandidate("meross.cap.light.light", "^2")
    module = EntityModuleDefinition(
        name="test.plan", version="1", min_engine=">=3.3",
        entities=(
            EntityTemplate(key="light", platform="light"),
            EntityTemplate(key="light", platform="light"),
        ),
        composes=(CapabilityGroup("light", (candidate,)),),
    )
    compiled = _plan_profile(EntityModuleRegistry([module]))
    assert any("collision on entity key" in error
               for error in compiled.errors)


def _compile_with_modules(name, abilities, versions):
    data = yaml.safe_load((FIXTURES / name).read_text(encoding="utf-8"))
    data["modules"] = [
        {**module, "version": versions.get(module["name"], module["version"])}
        for module in data["modules"]
    ]
    return compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"]["version"],
        source="test", digest=None,
        requires_engine=data["profile"].get("requires_engine"), data=data),
        abilities)


def test_toggle_v3_matches_the_v2_module():
    v2 = _compile_with_modules(
        "mss110_v4.yaml", ["Appliance.Control.ToggleX"], {})
    v3 = _compile_with_modules(
        "mss110_v4.yaml", ["Appliance.Control.ToggleX"],
        {"meross.toggle": "3"})
    assert v3.errors == []
    assert v3.entities["switch"].commands == v2.entities["switch"].commands
    v2_runtime = DeviceRuntime("u1", v2)
    v3_runtime = DeviceRuntime("u1", v3)
    frame = {"togglex": [{"channel": 0, "onoff": 1}]}
    assert v2_runtime.dispatch("Appliance.Control.ToggleX", "PUSH", frame) > 0
    assert v3_runtime.dispatch("Appliance.Control.ToggleX", "PUSH", frame) > 0
    assert v2_runtime.entities["switch"].values["onoff"] == 1
    assert v3_runtime.entities["switch"].values["onoff"] == 1
    assert v3.plans["switch"].command_provenance("turn_on").name == (
        "meross.cap.onoff.togglex")
    assert v3.entities["switch"].commands["turn_on"].payload == {
        "togglex": {"channel": "$channel", "onoff": 1}}


def test_energy_v3_matches_the_v2_module():
    versions = {"meross.toggle": "3", "meross.energy": "3"}
    abilities = ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"]
    v2 = _compile_with_modules("mss310_v4.yaml", abilities, {})
    v3 = _compile_with_modules("mss310_v4.yaml", abilities, versions)
    assert v3.errors == []
    assert sorted(v3.entities) == sorted(v2.entities)
    v2_runtime = DeviceRuntime("u1", v2)
    v3_runtime = DeviceRuntime("u1", v3)
    frame = {"channel": 0, "electricity": {
        "power": 1234, "voltage": 2301, "current": 536, "consumption": 5000}}
    assert v2_runtime.dispatch(
        "Appliance.Control.Electricity", "PUSH", frame) > 0
    assert v3_runtime.dispatch(
        "Appliance.Control.Electricity", "PUSH", frame) > 0
    for runtime_ in (v2_runtime, v3_runtime):
        assert runtime_.entities["power"].values["value"] == 1.234
        assert runtime_.entities["voltage"].values["value"] == pytest.approx(
            230.1)
        assert runtime_.entities["current"].values["value"] == pytest.approx(
            0.536)
        assert runtime_.entities["consumption"].values["value"] == pytest.approx(
            5.0)
    assert v3.plans["power"].field_provenance("value").name == (
        "meross.cap.energy.electricity")


def test_energy_v3_skips_optional_consumption_for_electricityx():
    versions = {"meross.toggle": "3", "meross.energy": "3"}
    v3 = _compile_with_modules(
        "mss305_v4.yaml", ["Appliance.Control.ToggleX",
                           "Appliance.Control.ElectricityX"], versions)
    assert v3.errors == []
    assert "consumption" not in v3.entities
    assert "power" in v3.entities


def test_energy_v3_dispatches_electricityx_fields():
    versions = {"meross.toggle": "3", "meross.energy": "3"}
    compiled = _compile_with_modules(
        "mss305_v4.yaml", ["Appliance.Control.ToggleX",
                           "Appliance.Control.ElectricityX"], versions)
    assert compiled.errors == []
    runtime = DeviceRuntime("u1", compiled)
    frame = {"channel": 0, "electricityx": [{
        "channel": 0, "power": 2000, "voltage": 230, "current": 8}]}
    assert runtime.dispatch(
        "Appliance.Control.ElectricityX", "PUSH", frame) > 0
    assert runtime.entities["power"].values["value"] == pytest.approx(2.0)
    assert runtime.entities["voltage"].values["value"] == pytest.approx(0.23)
    assert runtime.entities["current"].values["value"] == pytest.approx(0.008)
    assert "consumption" not in compiled.entities


def test_toggle_v3_reports_missing_capability():
    v3 = _compile_with_modules(
        "mss110_v4.yaml", [], {"meross.toggle": "3"})
    assert v3.errors
    assert "switch" not in v3.entities


def test_thermostat_v3_matches_the_v2_modules():
    for name in ("mts200_v4.yaml", "mts300_v4.yaml"):
        abilities = ["Appliance.Control.Thermostat.Mode"]
        v2 = _compile_with_modules(name, abilities, {})
        v3 = _compile_with_modules(
            name, abilities, {"meross.thermostat": "3"})
        assert v3.errors == []
        assert _normalized(v2) == _normalized(v3)
        assert v3.entities["climate"].commands[
            "set_temperature"].value_scale in (10.0, 100.0)
        assert v3.plans["climate"].field_provenance(
            "current_temperature").name == "meross.cap.thermostat.mode"


def test_garage_v3_matches_the_v2_module():
    abilities = ["Appliance.GarageDoor.State"]
    v2 = _compile_with_modules("garage_v4.yaml", abilities, {})
    v3 = _compile_with_modules(
        "garage_v4.yaml", abilities, {"meross.garage": "3"})
    assert v3.errors == []
    assert _normalized(v2) == _normalized(v3)
    runtime = DeviceRuntime("u1", v3)
    runtime.dispatch("Appliance.GarageDoor.State", "PUSH", {
        "state": {"channel": 0, "open": 1}})
    assert runtime.entities["door"].values["open"] == 1


def test_hub_v3_matches_the_v2_module_and_keeps_subdevices():
    abilities = ["Appliance.System.Online"]
    v2 = _compile_with_modules("msh300_v4.yaml", abilities, {})
    v3 = _compile_with_modules(
        "msh300_v4.yaml", abilities, {"meross.hub": "3"})
    assert v3.errors == []
    assert _normalized(v2) == _normalized(v3)
    assert len(v3.subdevices) == len(v2.subdevices) == 7
    assert "online" in v3.plans


def test_f_family_modules_report_missing_capabilities():
    for name, module, ability in (
            ("mts200_v4.yaml", "meross.thermostat",
             "Appliance.Control.Thermostat.Mode"),
            ("garage_v4.yaml", "meross.garage",
             "Appliance.GarageDoor.State"),
            ("msh300_v4.yaml", "meross.hub", "Appliance.System.Online")):
        compiled = _compile_with_modules(
            name, [], {module: "3"})
        assert compiled.errors, name
        assert not any(
            item.requires and ability in item.requires
            for item in compiled.entities.values())


def test_consumptionx_runtime_selects_the_latest_day():
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        compile_profile_v4,
    )
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityModuleRegistry, EntityTemplate, FieldBinding,
    )

    module = EntityModuleDefinition(
        name="test.consumption", version="1", min_engine=">=3.3",
        entities=(EntityTemplate(
            key="consumption", platform="sensor",
            state=(FieldBinding("consumption", "consumption", "value"),)),),
        composes=(CapabilityGroup("consumption", (CapabilityCandidate(
            "meross.cap.energy.consumptionx", "^2", 10),)),),
    )
    data = {
        "schema_version": 4,
        "profile": {"id": "test.consumption", "version": "1",
                    "requires_engine": ">=3.3"},
        "match": {"type": ["test"]},
        "entities": [{"key": "consumption", "platform": "sensor",
                      "channel": 0}],
        "modules": [{"name": "test.consumption", "version": "1",
                     "options": {}}],
    }
    compiled = compile_profile_v4(
        ProfileMeta(id="test.consumption", version="1", source="test",
                    digest=None, requires_engine=">=3.3", data=data),
        ["Appliance.Control.ConsumptionX"],
        entity_modules=EntityModuleRegistry([module]))
    assert compiled.errors == []
    runtime = DeviceRuntime("u1", compiled)
    assert runtime.dispatch("Appliance.Control.ConsumptionX", "PUSH", {
        "consumptionx": [
            {"date": "2023-02-10", "time": 20, "value": 20},
            {"date": "2023-02-09", "time": 10, "value": 10},
        ],
    }) > 0
    assert runtime.entities["consumption"].values["value"] == 20


def test_activated_slim_profiles_compile():
    cases = (
        ("mss110_v4s", ["Appliance.Control.ToggleX"], {"switch"}),
        ("mss305_v4s", ["Appliance.Control.ToggleX",
                        "Appliance.Control.Electricity"],
         {"switch", "power", "voltage", "current"}),
        ("mss310_v4s", ["Appliance.Control.ToggleX",
                        "Appliance.Control.Electricity"],
         {"switch", "power", "voltage", "current", "consumption"}),
        ("mts200_v4s", ["Appliance.Control.Thermostat.Mode"], {"climate"}),
        ("mts300_v4s", ["Appliance.Control.Thermostat.Mode"], {"climate"}),
        ("garage_v4s", ["Appliance.GarageDoor.State"], {"door"}),
        ("msh300_v4s", ["Appliance.System.Online"], {"online"}),
    )
    for name, abilities, keys in cases:
        compiled = _compile(f"{name}.yaml", abilities)
        assert compiled.errors == [], name
        assert keys <= set(compiled.entities), name


def test_toggle_v3_honours_the_array_payload_shape():
    data = yaml.safe_load(
        (FIXTURES / "mss110_v4s.yaml").read_text(encoding="utf-8"))
    toggle = next(
        module for module in data["modules"]
        if module["name"] == "meross.toggle")
    toggle.setdefault("options", {}).setdefault("capabilities", {})[
        "onoff"] = {"options": {"payload_shape": "array"}}
    compiled = compile_profile(ProfileMeta(
        id="test.toggle.array", version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data),
        ["Appliance.Control.ToggleX"])
    assert compiled.errors == []
    payload = compiled.entities["switch"].commands["turn_on"].payload
    assert isinstance(payload["togglex"], list)
    assert payload["togglex"][0]["onoff"] == 1


def test_slim_profiles_preserve_unique_ids():
    from custom_components.meross_local_cloud.common import calculate_id

    uuid = "00000000-0000-0000-0000-000000000001"
    cases = (
        ("mss110_v4.yaml", "mss110_v4s.yaml",
         ["Appliance.Control.ToggleX"]),
        ("mss305_v4.yaml", "mss305_v4s.yaml",
         ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"]),
        ("mss310_v4.yaml", "mss310_v4s.yaml",
         ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"]),
        ("mts200_v4.yaml", "mts200_v4s.yaml",
         ["Appliance.Control.Thermostat.Mode"]),
        ("mts300_v4.yaml", "mts300_v4s.yaml",
         ["Appliance.Control.Thermostat.Mode"]),
        ("garage_v4.yaml", "garage_v4s.yaml",
         ["Appliance.GarageDoor.State"]),
        ("msh300_v4.yaml", "msh300_v4s.yaml",
         ["Appliance.System.Online"]),
        ("mrs100_v4.yaml", "mrs100_v4s.yaml",
         ["Appliance.RollerShutter.State",
          "Appliance.RollerShutter.Position",
          "Appliance.RollerShutter.Config",
          "Appliance.RollerShutter.Adjust", "Appliance.Control.Light"]),
        ("msl610_v4.yaml", "msl610_v4s.yaml",
         ["Appliance.Control.Light", "Appliance.Control.ToggleX"]),
    )
    for full_name, slim_name, abilities in cases:
        full = _compile(full_name, abilities)
        slim = _compile(slim_name, abilities)
        assert full.errors == [] and slim.errors == [], slim_name
        full_ids = {
            key: calculate_id(entity.platform, uuid, entity.channel or 0,
                              list(entity.legacy_classifiers))
            for key, entity in full.entities.items()
        }
        slim_ids = {
            key: calculate_id(entity.platform, uuid, entity.channel or 0,
                              list(entity.legacy_classifiers))
            for key, entity in slim.entities.items()
        }
        assert slim_ids == full_ids, slim_name


def test_slim_profiles_match_runtime_behaviour():
    cases = (
        ("mss110_v4.yaml", "mss110_v4s.yaml",
         ["Appliance.Control.ToggleX"],
         "Appliance.Control.ToggleX",
         {"togglex": [{"channel": 0, "onoff": 1}]}, "switch", "onoff", 1),
        ("mss305_v4.yaml", "mss305_v4s.yaml",
         ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"],
         "Appliance.Control.Electricity",
         {"channel": 0, "electricity": {"power": 1234}}, "power",
         "value", 1.234),
        ("mts200_v4.yaml", "mts200_v4s.yaml",
         ["Appliance.Control.Thermostat.Mode"],
         "Appliance.Control.Thermostat.Mode",
         {"mode": [{"channel": 0, "currentTemp": 210}]},
         "climate", "current_temperature", 21.0),
        ("mts300_v4.yaml", "mts300_v4s.yaml",
         ["Appliance.Control.Thermostat.Mode"],
         "Appliance.Control.Thermostat.Mode",
         {"mode": [{"channel": 0, "currentTemp": 2100}]},
         "climate", "current_temperature", 21.0),
        ("garage_v4.yaml", "garage_v4s.yaml",
         ["Appliance.GarageDoor.State"],
         "Appliance.GarageDoor.State",
         {"state": {"channel": 0, "open": 1}}, "door", "open", 1),
        ("msh300_v4.yaml", "msh300_v4s.yaml",
         ["Appliance.System.Online"], "Appliance.System.Online",
         {"online": {"status": 1}}, "online", "value", 1),
        ("mrs100_v4.yaml", "mrs100_v4s.yaml",
         ["Appliance.RollerShutter.State",
          "Appliance.RollerShutter.Position", "Appliance.Control.Light"],
         "Appliance.RollerShutter.Position",
         {"position": [{"channel": 0, "position": 50}]},
         "cover", "position", 50),
    )
    for full_name, slim_name, abilities, namespace, frame, key, value_key, expected in cases:
        results = []
        for name in (full_name, slim_name):
            compiled = _compile(name, abilities)
            assert compiled.errors == [], name
            runtime = DeviceRuntime("u1", compiled)
            runtime.dispatch(namespace, "PUSH", frame)
            results.append(runtime.entities[key].values[value_key])
        assert results == [expected, expected], slim_name


def test_no_test_masks_uid_in_parity_normalisation():
    import re
    from pathlib import Path
    pattern = re.compile(r'for field in \([^)]*"uid"')
    offenders = []
    for path in Path(__file__).parent.glob("test_*.py"):
        if pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(path.name)
    assert offenders == []


def test_d2b_exception_record_version_constant_and_missing_classification():
    from custom_components.meross_local_cloud.profiles.models import (
        EXCEPTION_RECORD_VERSION, exception_record_contract)

    assert EXCEPTION_RECORD_VERSION == 2
    assert exception_record_contract({}) == "legacy"
    assert exception_record_contract({"reason": "manual"}) == "legacy"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "unknown"),
        (True, "unknown"),
        (False, "unknown"),
        (1, "legacy"),
        (1.0, "unknown"),
        (2, "v2"),
        (2.0, "unknown"),
        ("1", "unknown"),
        ("2", "unknown"),
        (0, "unknown"),
        (3, "unknown"),
    ],
)
def test_d2b_exception_record_classification_is_strict(value, expected):
    from custom_components.meross_local_cloud.profiles.models import (
        exception_record_contract)

    record = {
        "record_version": value,
        "used_by": ["manual"],
        "module_validation": {"status": "valid", "entities": []},
    }
    original_type = type(value)

    assert exception_record_contract(record) == expected
    assert type(record["record_version"]) is original_type
    assert record["record_version"] == value
    assert record["used_by"] == ["manual"]
    assert record["module_validation"] == {
        "status": "valid", "entities": []}


def test_d2b_compiled_profile_post_init_does_not_migrate_records():
    from copy import deepcopy
    from custom_components.meross_local_cloud.profiles.models import (
        CompiledProfile)

    records = (
        {"reason": "legacy", "used_by": ["manual"]},
        {
            "record_version": 2,
            "used_by": ["manual"],
            "module_validation": {
                "status": "valid", "reason": None,
                "entities": [{"key": "switch", "status": "present"}],
            },
        },
        {"record_version": None, "reason": "unknown"},
    )
    snapshot = deepcopy(records)

    compiled = CompiledProfile(
        profile_id="test.manual", version="1", schema_version=4,
        exceptions=records)

    assert compiled.exceptions is records
    assert compiled.exceptions == snapshot
    assert compiled.exceptions[0]["used_by"] == ["manual"]
    assert compiled.exceptions[1]["module_validation"]["status"] == "valid"
    assert compiled.exceptions[2]["record_version"] is None

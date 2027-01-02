"""Functional harness check for the schema 4 pilot compiler."""
import hashlib
import json
from copy import deepcopy
from pathlib import Path

import yaml

from custom_components.meross_local_cloud.profiles import (
    CapabilityRegistry,
    ProfileMeta,
    build_engine_manifest,
    compile_profile,
)


async def test_schema4_pilot_compiles_in_ha_context(hass):
    profile = ProfileMeta(
        id="meross.mss310",
        version="1",
        source="test",
        digest=None,
        requires_engine=">=3.0",
        data={
            "schema_version": 4,
            "profile": {
                "id": "meross.mss310",
                "version": "1",
                "requires_engine": ">=3.0",
            },
            "match": {"kind": "device", "type": ["mss310"]},
            "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
            "modules": [{
                "name": "meross.toggle",
                "version": "2",
                "options": {"entity": "switch"},
            }],
        },
    )
    compiled = compile_profile(profile, ["Appliance.Control.ToggleX"])

    assert compiled.errors == []
    assert compiled.entities["switch"].commands["turn_on"].payload[
        "togglex"]["onoff"] == 1
    assert compiled.entities["switch"].uid == "switch:switch:0"


async def test_engine_manifest_preserves_entity_contracts(hass):
    modules = {
        item["name"]: item for item in build_engine_manifest()["modules"]
    }
    for module in modules.values():
        for entity in module["provides"]["entities"]:
            assert set(("key", "platform", "defaults")) <= set(entity)


async def test_engine_manifest_hashes_are_recomputable(hass):
    for entry in build_engine_manifest()["modules"]:
        published = dict(entry)
        expected = published.pop("contract_hash")
        body = json.dumps(
            published, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False).encode("utf-8")
        assert hashlib.sha256(body).hexdigest() == expected


async def test_generated_capabilities_expose_contract_metadata(hass):
    for entry in build_engine_manifest()["capabilities"]:
        assert entry["kind"] == "capability"
        assert entry["contract"]["version"] == entry["version"]
        assert isinstance(entry["contract"]["semantics"], str)


async def test_invalid_capability_options_are_rejected(hass):
    profile = ProfileMeta(
        id="meross.mss310", version="1", source="test", digest=None,
        requires_engine=">=3.0",
        data={
            "schema_version": 4,
            "profile": {"id": "meross.mss310", "version": "1",
                        "requires_engine": ">=3.0"},
            "match": {"kind": "device", "type": ["mss310"]},
            "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
            "modules": [{
                "name": "meross.toggle", "version": "2",
                "options": {"entity": "switch", "capabilities": {
                    "onoff": {"options": {"payload_shape": "invalid"}}}},
            }],
        })
    compiled = compile_profile(profile, ["Appliance.Control.ToggleX"])
    assert any("payload_shape" in error for error in compiled.errors)


async def test_raw_identity_is_compiled_in_ha_context(hass):
    profile = ProfileMeta(
        id="test.raw", version="1", source="test", digest=None,
        requires_engine=">=3.3",
        data={
            "schema_version": 4,
            "profile": {"id": "test.raw", "version": "1",
                        "requires_engine": ">=3.3"},
            "match": {"type": ["test"]},
            "payloads": {"test.ns": {"methods": ["GETACK"], "fields": {}}},
            "entities": [{
                "key": "legacy", "platform": "switch", "channel": 0,
                "raw": True,
                "state": {"namespace": "test.ns",
                          "fields": {"value": "value"}},
            }],
            "modules": [],
        })
    compiled = compile_profile(profile)
    assert compiled.errors == []
    assert "legacy" in compiled.entities


async def test_exception_can_add_an_ability(hass):
    profile = ProfileMeta(
        id="test.exception", version="1", source="test", digest=None,
        requires_engine=">=3.3",
        data={
            "schema_version": 4,
            "profile": {"id": "test.exception", "version": "1",
                        "requires_engine": ">=3.3"},
            "match": {"type": ["mss310"]},
            "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
            "modules": [{"name": "meross.toggle", "version": "2",
                         "options": {"entity": "switch"}}],
            "exceptions": {"abilities": {"add": [{
                "ability": "Appliance.Control.ToggleX",
                "reason": "functional fixture",
                "evidence": {"kind": "test", "id": "x", "date": "2026-12-13"},
            }]}},
        })
    compiled = compile_profile(profile, [])
    assert compiled.errors == []
    assert "switch" in compiled.entities


async def test_namespace_observe_is_registered_in_ha_context(hass):
    profile = ProfileMeta(
        id="test.nsobs", version="1", source="test", digest=None,
        requires_engine=">=3.3",
        data={
            "schema_version": 4,
            "profile": {"id": "test.nsobs", "version": "1",
                        "requires_engine": ">=3.3"},
            "match": {"type": ["test"]},
            "entities": [],
            "modules": [],
            "exceptions": {"namespaces": {"observe": [{
                "namespace": "Appliance.Hub.Bind",
                "reason": "PUSHed but not advertised",
                "evidence": {"kind": "test", "id": "x",
                             "date": "2026-12-13"},
            }]}},
        })
    compiled = compile_profile(profile, [])
    assert compiled.errors == []
    assert "Appliance.Hub.Bind" in compiled.namespaces


async def test_module_quirk_invocation_is_applied_in_ha_context(hass):
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        compile_profile_v4)
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleDefinition, EntityModuleRegistry, EntityTemplate,
        ModuleBuild)
    module = EntityModuleDefinition(
        name="test.quirks", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(key="switch", platform="switch"),),
        quirks=({"name": "garage_door", "version": "1",
                 "entities": ("switch",)},),
        builder=lambda context: ModuleBuild(entities=({
            "key": "switch", "platform": "switch",
            "state": {"namespace": "test.ns",
                      "fields": {"value": "value"}},
        },)))
    data = {
        "schema_version": 4,
        "profile": {"id": "test.quirks", "version": "1",
                    "requires_engine": ">=3.3"},
        "match": {"type": ["test"]},
        "payloads": {"test.ns": {"methods": ["GETACK"], "fields": {}}},
        "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
        "modules": [{"name": "test.quirks", "version": "1",
                     "options": {}, "quirks": [{
                         "name": "garage_door", "params": {"level": 2}}]}],
    }
    compiled = compile_profile_v4(
        ProfileMeta(id="test.quirks", version="1", source="test",
                    digest=None, requires_engine=">=3.3", data=data),
        None, capabilities=CapabilityRegistry(),
        entity_modules=EntityModuleRegistry([module]))
    assert compiled.errors == []
    assert any(item["name"] == "garage_door"
               for item in compiled.entities["switch"].quirks)


async def test_exception_firmware_and_provenance_in_ha_context(hass):
    profile = ProfileMeta(
        id="test.firmware", version="1", source="test", digest=None,
        requires_engine=">=3.3",
        data={
            "schema_version": 4,
            "profile": {"id": "test.firmware", "version": "1",
                        "requires_engine": ">=3.3"},
            "match": {"type": ["mss310"]},
            "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
            "modules": [{"name": "meross.toggle", "version": "2",
                         "options": {"entity": "switch"}}],
            "exceptions": {"abilities": {"add": [{
                "ability": "Appliance.Control.ToggleX",
                "reason": "fixture",
                "evidence": {"kind": "test", "id": "x",
                             "date": "2026-12-13"},
                "firmware": ">=7.6.20 <8.0",
            }]}},
        })
    matched = compile_profile(profile, [], firmware="7.7.0")
    unknown = compile_profile(profile, [], firmware=None)
    assert "switch" in matched.entities
    assert "switch" not in unknown.entities
    assert matched.exceptions[0]["applied"] is True
    assert unknown.exceptions[0]["applied"] is False


async def test_compiler_cache_includes_firmware(hass):
    from custom_components.meross_local_cloud.profiles.compiler import (
        ProfileCompiler)
    profile = ProfileMeta(
        id="test.cache", version="1", source="test", digest="h",
        requires_engine=None,
        data={"schema_version": 3,
              "profile": {"id": "test.cache", "version": "1"},
              "match": {"type": ["test"]},
              "entities": [], "payloads": {}})
    compiler = ProfileCompiler()
    first = compiler.compile(profile, [], firmware="7.6.20")
    same = compiler.compile(profile, [], firmware="7.6.20")
    other = compiler.compile(profile, [], firmware="8.3.7")
    assert first is same
    assert first is not other


async def test_module_activation_is_recorded_in_ha_context(hass):
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        compile_profile_v4)
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleDefinition, EntityModuleRegistry, EntityTemplate,
        ModuleBuild)
    module = EntityModuleDefinition(
        name="test.activate", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(key="switch", platform="switch"),),
        builder=lambda context: ModuleBuild(entities=({
            "key": "switch", "platform": "switch",
            "state": {"namespace": "test.ns",
                      "fields": {"value": "value"}},
        },)))
    data = {
        "schema_version": 4,
        "profile": {"id": "test.activate", "version": "1",
                    "requires_engine": ">=3.3"},
        "match": {"type": ["test"]},
        "payloads": {"test.ns": {"methods": ["GETACK"], "fields": {}}},
        "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
        "modules": [{"name": "test.activate", "version": "1",
                     "options": {}}],
        "exceptions": {"abilities": {"add": [{
            "ability": "Appliance.Test", "reason": "test",
            "evidence": {"kind": "test", "id": "x",
                         "date": "2026-12-13"},
            "activate": "test.activate", "entities": ["switch"],
        }]}},
    }
    compiled = compile_profile_v4(
        ProfileMeta(id="test.activate", version="1", source="test",
                    digest=None, requires_engine=">=3.3", data=data),
        None, capabilities=CapabilityRegistry(),
        entity_modules=EntityModuleRegistry([module]))
    assert compiled.errors == []
    assert compiled.exceptions[0] == {
        "kind": "ability",
        "target": "Appliance.Test",
        "action": "add",
        "firmware": None,
        "evidence": {"kind": "test", "id": "x", "date": "2026-12-13"},
        "activate": "test.activate",
        "entities": ["switch"],
        "reason": "test",
        "applied": True,
        "record_version": 2,
        "module_validation": {
            "status": "valid",
            "reason": None,
            "entities": [{"key": "switch", "status": "present"}],
        },
    }
    assert "used_by" not in compiled.exceptions[0]


async def test_unknown_schema_version_is_rejected_in_ha_context(hass):
    profile = ProfileMeta(
        id="test.unknown", version="1", source="test", digest=None,
        requires_engine=None,
        data={"schema_version": 5, "profile": {"id": "test.unknown"}})
    compiled = compile_profile(profile)
    assert any("unknown schema_version" in error for error in compiled.errors)


async def test_optional_energy_module_is_compiled_only_with_electricity(hass):
    from custom_components.meross_local_cloud.profiles.runtime import (
        DeviceRuntime)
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
    profile = ProfileMeta(
        id="test.mss.optional", version="1", source="test", digest=None,
        requires_engine=">=3.4.0", data=data)

    without = compile_profile(profile, ["Appliance.Control.ToggleX"])
    assert without.errors == []
    assert set(without.entities) == {"switch"}
    assert without.energy is None
    runtime = DeviceRuntime("u1", without)
    assert "power" not in runtime.entities
    assert "energy_total" not in runtime.entities

    with_electricity = compile_profile(profile, [
        "Appliance.Control.ToggleX",
        "Appliance.Control.Electricity",
    ])
    assert with_electricity.errors == []
    assert "energy_total" in with_electricity.entities
    assert with_electricity.energy is not None


async def test_invalid_exception_firmware_is_stable_in_ha_context(hass):
    profile = ProfileMeta(
        id="test.invalid.firmware", version="1", source="test", digest=None,
        requires_engine=">=3.3",
        data={
            "schema_version": 4,
            "profile": {
                "id": "test.invalid.firmware", "version": "1",
                "requires_engine": ">=3.3",
            },
            "match": {"type": ["test"]},
            "entities": [],
            "modules": [],
            "exceptions": {"abilities": {"add": [{
                "ability": "Appliance.Control.ToggleX",
                "firmware": "garbage",
            }]}},
        })

    compiled = compile_profile(profile, [], firmware=None)

    assert compiled.errors == [
        "exceptions.abilities.add[0].firmware: invalid firmware constraint"]
    assert compiled.exceptions[0]["applied"] is False
    assert compiled.effective_abilities == ()


async def test_observe_and_ignore_admission_in_ha_context(hass):
    def make_profile(with_ignore):
        exceptions = {"namespaces": {"observe": [{
            "namespace": "Appliance.Control.ToggleX",
            "activate": "meross.cap.onoff.togglex",
        }]}}
        if with_ignore:
            exceptions["abilities"] = {"ignore": [{
                "ability": "Appliance.Control.ToggleX",
            }]}
        return ProfileMeta(
            id="test.observe.ignore", version="1", source="test", digest=None,
            requires_engine=">=3.3",
            data={
                "schema_version": 4,
                "profile": {
                    "id": "test.observe.ignore", "version": "1",
                    "requires_engine": ">=3.3",
                },
                "match": {"type": ["test"]},
                "entities": [{
                    "key": "switch", "platform": "switch", "channel": 0,
                }],
                "modules": [{
                    "name": "meross.toggle", "version": "2",
                    "options": {"entity": "switch"},
                }],
                "exceptions": exceptions,
            })

    observed = compile_profile(make_profile(False), [])
    vetoed = compile_profile(make_profile(True), [])
    unknown = compile_profile(make_profile(True), None)

    assert observed.errors == []
    assert "switch" in observed.entities
    assert "switch" not in vetoed.entities
    assert ("meross.cap.onoff.togglex: explicitly ignored ability "
            "'Appliance.Control.ToggleX' is required") in vetoed.errors
    assert "switch" in unknown.entities
    assert unknown.abilities_unknown is True
    assert not any("explicitly ignored ability" in error
                   for error in unknown.errors)


async def test_subdevice_exception_rejection_in_ha_context(hass):
    fixture = (Path(__file__).parent.parent / "fixtures" / "profiles" /
               "msh300_v4.yaml")

    def compile_data(data):
        profile = data["profile"]
        return compile_profile(ProfileMeta(
            id=profile["id"], version=profile["version"], source="test",
            digest=None, requires_engine=profile["requires_engine"],
            data=data), [])

    data = yaml.safe_load(fixture.read_text(encoding="utf-8"))
    healthy = compile_data(data)
    assert healthy.errors == []
    assert len(healthy.subdevices) == 7

    variant = deepcopy(data)
    variant["subdevices"][3]["exceptions"] = {}
    compiled = compile_data(variant)

    expected = (f"{variant['profile']['id']}: subdevice[3]"
                ".exceptions is not supported")
    assert compiled.errors == [expected]
    assert len(compiled.subdevices) == 6
    assert set(compiled.entities) == {"online"}
    assert compiled.exceptions == ()

"""Tests for the schema 4 pilot compiler."""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from custom_components.meross_local_cloud.profiles import ProfileMeta, compile_profile


def _profile(data=None, **overrides):
    document = {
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
            "options": {
                "entity": "switch",
                "capabilities": {
                    "onoff": {"select": "meross.cap.onoff.togglex"},
                },
            },
        }],
    }
    document.update(overrides)
    if data is None:
        data = document
    return ProfileMeta(
        id="meross.mss310", version="1", source="test", digest=None,
        requires_engine=">=3.0", data=data)


HUB_V4_FIXTURE = (
    Path(__file__).parent / "fixtures" / "profiles" / "msh300_v4.yaml")


def _hub_v4_data():
    return yaml.safe_load(HUB_V4_FIXTURE.read_text(encoding="utf-8"))


def _hub_v4_meta(data):
    profile = data["profile"]
    return ProfileMeta(
        id=profile["id"], version=profile["version"], source="test",
        digest=None, requires_engine=profile["requires_engine"], data=data)


def _compile_hub_v4(data, abilities=()):
    return compile_profile(_hub_v4_meta(data), abilities)


def _subdevice_exception(ability="Test.Subdevice.Marker"):
    return {"abilities": {"add": [{
        "ability": ability,
        "reason": "subdevice test",
        "evidence": {"kind": "test", "id": "subdevice",
                     "date": "2027-01-02"},
    }]}}


def _subdevice_error(data, index):
    return (f"{data['profile']['id']}: subdevice[{index}]"
            ".exceptions is not supported")


def test_schema4_compiles_toggle_entity():
    compiled = compile_profile(_profile(), ["Appliance.Control.ToggleX"])

    assert compiled.errors == []
    entity = compiled.entities["switch"]
    assert entity.platform == "switch"
    assert entity.channel == 0
    assert entity.state.namespace == "Appliance.Control.ToggleX"
    assert entity.state.fields["onoff"].path == "togglex[0].onoff"
    assert set(entity.commands) == {"turn_on", "turn_off"}
    assert entity.commands["turn_on"].payload["togglex"]["onoff"] == 1
    assert compiled.modules == ("meross.toggle@2",)


def test_schema4_requires_ability_for_capability():
    compiled = compile_profile(_profile(), [])

    assert any("no capability selected" in error for error in compiled.errors)
    assert compiled.entities == {}


def test_schema4_missing_entity_identity_is_reported():
    data = _profile().data
    data["entities"] = []
    compiled = compile_profile(_profile(data=data), ["Appliance.Control.ToggleX"])

    assert any("missing entity identity" in error for error in compiled.errors)


def test_schema4_platform_mismatch_is_reported():
    data = _profile().data
    data["entities"][0]["platform"] = "sensor"
    compiled = compile_profile(_profile(data=data), ["Appliance.Control.ToggleX"])

    assert any("does not match" in error for error in compiled.errors)


def test_schema4_unknown_select_is_reported():
    data = deepcopy(_profile().data)
    data["modules"][0]["options"]["capabilities"]["onoff"]["select"] = (
        "meross.cap.onoff.missing")
    compiled = compile_profile(_profile(data=data), ["Appliance.Control.ToggleX"])

    assert any("no capability selected" in error for error in compiled.errors)


def test_capability_options_are_validated():
    data = deepcopy(_profile().data)
    data["modules"][0]["options"]["capabilities"]["onoff"]["options"] = {
        "payload_shape": "invalid"}
    compiled = compile_profile(_profile(data=data), ["Appliance.Control.ToggleX"])
    assert any("payload_shape" in error for error in compiled.errors)


def test_select_outside_group_is_reported():
    data = deepcopy(_profile().data)
    data["modules"][0]["options"]["capabilities"]["onoff"]["select"] = (
        "meross.cap.missing")
    compiled = compile_profile(_profile(data=data), ["Appliance.Control.ToggleX"])
    assert any("select" in error for error in compiled.errors)


MSS_ENTITIES = [
    {"key": "switch", "platform": "switch", "channel": 0},
    {"key": "power", "platform": "sensor", "channel": 0,
     "legacy_classifiers": ["power", "W"]},
    {"key": "voltage", "platform": "sensor", "channel": 0,
     "legacy_classifiers": ["voltage", "V"]},
    {"key": "current", "platform": "sensor", "channel": 0,
     "legacy_classifiers": ["current", "A"]},
    {"key": "consumption", "platform": "sensor", "channel": 0,
     "legacy_classifiers": ["consumption", "kWh"]},
]


def _mss_v4_profile(*, requires_engine=">=3.4.0", optional=True):
    return ProfileMeta(
        id="meross.mss.v4s", version="1", source="test", digest=None,
        requires_engine=requires_engine,
        data={
            "schema_version": 4,
            "profile": {
                "id": "meross.mss.v4s", "version": "1",
                "requires_engine": requires_engine,
            },
            "match": {"kind": "device", "type": ["mss"]},
            "entities": deepcopy(MSS_ENTITIES),
            "modules": [
                {
                    "name": "meross.toggle", "version": "3",
                    "options": {
                        "entity": "switch",
                        "capabilities": {
                            "onoff": {
                                "select": "meross.cap.onoff.togglex",
                                "options": {"payload_shape": "object"},
                            },
                        },
                    },
                },
                {
                    "name": "meross.energy", "version": "3",
                    "optional": optional,
                    "options": {
                        "source": "power",
                        "capabilities": {
                            "electricity": {
                                "select": "meross.cap.energy.electricity",
                            },
                        },
                    },
                },
            ],
        },
    )


def _optional_capability(name, ability=None, priority=10, *,
                         consumes_namespaces=(), options_schema=None):
    from custom_components.meross_local_cloud.profiles.capabilities import (
        CapabilityDefinition)
    return CapabilityDefinition(
        name=name, version="1.0.0", priority=priority,
        requires_abilities=(ability,) if ability else (),
        consumes_namespaces=tuple(consumes_namespaces),
        fields={"value": {"type": "number"}},
        state={"namespace": "test.ns", "fields": {"value": "value"}},
        options_schema=(options_schema if options_schema is not None else {
            "type": "object", "additionalProperties": True}),
    )


def _bound_module(name, capability, *, optional=False, extra_groups=(),
                  runtime_fn=None, quirks=()):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityTemplate, FieldBinding)
    composes = (CapabilityGroup(
        "group", (CapabilityCandidate(capability, "^1", 10),)), *extra_groups)
    return EntityModuleDefinition(
        name=name, version="1", min_engine=">=3.0",
        entities=(EntityTemplate(
            key="switch", platform="switch",
            state=(FieldBinding("group", "value", "value"),)),),
        composes=composes,
        options_schema={"type": "object", "additionalProperties": True},
        runtime_fn=runtime_fn,
        quirks=tuple(quirks),
    )


def _compile_custom(modules, capabilities, *, abilities, entities=None,
                    module_entries=None, exceptions=None, firmware=None):
    from custom_components.meross_local_cloud.profiles.capabilities import (
        CapabilityRegistry)
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        compile_profile_v4)
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleRegistry)
    data = {
        "schema_version": 4,
        "profile": {"id": "test.optional", "version": "1",
                    "requires_engine": ">=3.4.0"},
        "match": {"type": ["test"]},
        "payloads": {"test.ns": {"methods": ["GETACK"], "fields": {}}},
        "entities": entities or [{
            "key": "switch", "platform": "switch", "channel": 0}],
        "modules": module_entries or [
            {"name": module.name, "version": module.version, "options": {}}
            for module in modules
        ],
    }
    if exceptions is not None:
        data["exceptions"] = exceptions
    return compile_profile_v4(
        ProfileMeta(id="test.optional", version="1", source="test",
                    digest=None, requires_engine=">=3.4.0", data=data),
        abilities,
        capabilities=CapabilityRegistry(capabilities),
        entity_modules=EntityModuleRegistry(modules),
        firmware=firmware,
    )


def test_optional_energy_module_is_active_with_electricity():
    compiled = compile_profile(
        _mss_v4_profile(),
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])

    assert compiled.errors == []
    assert set(compiled.entities) == {
        "switch", "power", "voltage", "current", "consumption",
        "energy_total", "energy_today", "energy_hour",
    }
    assert compiled.modules == ("meross.toggle@3", "meross.energy@3")
    assert compiled.energy is not None
    assert "Appliance.Control.Electricity" in compiled.namespaces


def test_optional_energy_module_is_inactive_without_electricity():
    compiled = compile_profile(
        _mss_v4_profile(), ["Appliance.Control.ToggleX"])

    assert compiled.errors == []
    assert set(compiled.entities) == {"switch"}
    assert compiled.modules == ("meross.toggle@3",)
    assert compiled.energy is None
    assert "Appliance.Control.Electricity" not in compiled.namespaces


def test_optional_energy_module_is_active_when_abilities_unknown():
    compiled = compile_profile(_mss_v4_profile(), None)

    assert compiled.errors == []
    assert "energy_total" in compiled.entities
    assert "meross.energy@3" in compiled.modules
    assert compiled.energy is not None


def test_optional_energy_module_disabled_is_inactive():
    data = deepcopy(_mss_v4_profile().data)
    data["modules"][1]["options"]["capabilities"]["electricity"][
        "enabled"] = False
    compiled = compile_profile(
        ProfileMeta(
            id="meross.mss.v4s", version="1", source="test", digest=None,
            requires_engine=">=3.4.0", data=data),
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])

    assert compiled.errors == []
    assert set(compiled.entities) == {"switch"}
    assert compiled.modules == ("meross.toggle@3",)
    assert compiled.energy is None


def test_optional_module_selection_error_remains_blocking_when_inactive():
    data = deepcopy(_mss_v4_profile().data)
    data["modules"][1]["options"]["capabilities"]["electricity"]["select"] = (
        "meross.cap.energy.missing")
    profile = ProfileMeta(
        id="meross.mss.v4s", version="1", source="test", digest=None,
        requires_engine=">=3.4.0", data=data)
    compiled = compile_profile(profile, ["Appliance.Control.ToggleX"])

    assert any("select" in error and "missing" in error
               for error in compiled.errors)
    assert set(compiled.entities) == {"switch"}
    assert compiled.modules == ("meross.toggle@3",)


def test_optional_module_priority_tie_is_blocking_when_inactive():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityTemplate, FieldBinding)
    module = EntityModuleDefinition(
        name="test.tie", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(
            key="switch", platform="switch",
            state=(FieldBinding("group", "value", "value"),)),),
        composes=(CapabilityGroup("group", (
            CapabilityCandidate("test.cap.a", "^1", 10),
            CapabilityCandidate("test.cap.b", "^1", 10),
        )),),
        options_schema={"type": "object", "additionalProperties": True},
    )
    compiled = _compile_custom(
        [module],
        [_optional_capability("test.cap.a"),
         _optional_capability("test.cap.b")],
        abilities=[],
        module_entries=[{
            "name": "test.tie", "version": "1", "optional": True,
            "options": {},
        }],
    )

    assert any("priority tie" in error for error in compiled.errors)
    assert compiled.entities == {}
    assert compiled.modules == ()


def test_optional_module_requires_all_composition_groups():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityTemplate, FieldBinding)
    cap_a = _optional_capability("test.cap.a", "Appliance.A")
    cap_b = _optional_capability("test.cap.b", "Appliance.B")
    module = EntityModuleDefinition(
        name="test.groups", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(
            key="switch", platform="switch",
            state=(FieldBinding("group", "value", "value"),)),),
        composes=(
            CapabilityGroup("group", (
                CapabilityCandidate("test.cap.a", "^1", 10),)),
            CapabilityGroup("second", (
                CapabilityCandidate("test.cap.b", "^1", 10),)),
        ),
        options_schema={"type": "object", "additionalProperties": True},
    )
    entries = [{
        "name": "test.groups", "version": "1", "optional": True,
        "options": {},
    }]
    partial = _compile_custom(
        [module], [cap_a, cap_b], abilities=["Appliance.A"],
        module_entries=entries)
    assert partial.errors == []
    assert partial.entities == {}
    assert partial.modules == ()

    complete = _compile_custom(
        [module], [cap_a, cap_b],
        abilities=["Appliance.A", "Appliance.B"], module_entries=entries)
    assert complete.errors == []
    assert "switch" in complete.entities
    assert complete.modules == ("test.groups@1",)


def test_optional_module_without_compositions_is_active():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleDefinition, EntityTemplate, FieldBinding)
    module = EntityModuleDefinition(
        name="test.nocompose", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(
            key="switch", platform="switch",
            state=(FieldBinding("group", "value", "value"),)),),
        options_schema={"type": "object", "additionalProperties": True},
    )
    compiled = _compile_custom(
        [module], [], abilities=[],
        module_entries=[{
            "name": "test.nocompose", "version": "1", "optional": True,
            "options": {},
        }])
    assert any("capability group 'group' is not selected" in error
               for error in compiled.errors)
    assert compiled.modules == ("test.nocompose@1",)


def test_optional_module_reserved_identity_collisions():
    cap_a = _optional_capability("test.cap.a", "Appliance.A")
    cap_b = _optional_capability("test.cap.b", "Appliance.B")
    active = _bound_module("test.active", "test.cap.a")
    inactive = _bound_module("test.inactive", "test.cap.b")
    entries = [
        {"name": "test.inactive", "version": "1", "optional": True,
         "options": {}},
        {"name": "test.active", "version": "1", "options": {}},
    ]
    compiled = _compile_custom(
        [active, inactive], [cap_a, cap_b], abilities=["Appliance.A"],
        module_entries=entries)
    assert any("collision on entity key 'switch'" in error
               for error in compiled.errors)

    second = _bound_module("test.second", "test.cap.b")
    entries = [
        {"name": "test.inactive", "version": "1", "optional": True,
         "options": {}},
        {"name": "test.second", "version": "1", "optional": True,
         "options": {}},
    ]
    compiled = _compile_custom(
        [inactive, second], [cap_b], abilities=[], module_entries=entries)
    assert any("collision on entity key 'switch'" in error
               for error in compiled.errors)


def test_optional_module_reservation_uses_mapped_identity():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityTemplate, FieldBinding)
    cap = _optional_capability("test.cap.a", "Appliance.A")
    module = EntityModuleDefinition(
        name="test.mapped", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(
            key="switch", platform="switch",
            state=(FieldBinding("group", "value", "value"),)),),
        composes=(CapabilityGroup("group", (
            CapabilityCandidate("test.cap.a", "^1", 10),)),),
        options_schema={"type": "object", "additionalProperties": True},
    )
    compiled = _compile_custom(
        [module], [cap], abilities=[],
        entities=[{"key": "mapped", "platform": "switch", "channel": 0}],
        module_entries=[{
            "name": "test.mapped", "version": "1", "optional": True,
            "options": {"entities": {"switch": "mapped"}},
        }])
    assert compiled.errors == []
    assert compiled.entities == {}


def test_optional_module_inactive_reserves_identity_without_missing_error():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleDefinition, EntityTemplate, FieldBinding)
    cap = _optional_capability("test.cap.a", "Appliance.A")
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup)
    module = EntityModuleDefinition(
        name="test.missing", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(
            key="ghost", platform="switch",
            state=(FieldBinding("group", "value", "value"),)),),
        composes=(CapabilityGroup("group", (
            CapabilityCandidate("test.cap.a", "^1", 10),)),),
        options_schema={"type": "object", "additionalProperties": True},
    )
    compiled = _compile_custom(
        [module], [cap], abilities=[],
        entities=[{"key": "unrelated", "platform": "switch", "channel": 0}],
        module_entries=[{
            "name": "test.missing", "version": "1", "optional": True,
            "options": {},
        }])
    assert not any("missing entity identity" in error
                   for error in compiled.errors)
    assert not any("unowned identity 'ghost'" in error
                   for error in compiled.errors)


@pytest.mark.parametrize(
    "activate", ["meross.cap.missing", "test.cap.registered"])
def test_capability_activation_records_are_skipped(activate):
    """Capability activate records keep their firmware result, used_by absent."""
    from custom_components.meross_local_cloud.profiles.capabilities import (
        CapabilityDefinition, CapabilityRegistry)
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        _apply_module_activations)
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleRegistry)
    from custom_components.meross_local_cloud.profiles.models import (
        CompiledProfile)

    compiled = CompiledProfile(
        profile_id="test", version="1", schema_version=4,
        exceptions=({
            "kind": "ability", "target": "Appliance.Test", "action": "add",
            "activate": activate, "entities": ["ghost"], "applied": True,
            "reason": "firmware match",
        },))
    capabilities = CapabilityRegistry([
        CapabilityDefinition(name="test.cap.registered", version="1")])

    _apply_module_activations(
        {}, EntityModuleRegistry(), compiled, capabilities)

    assert compiled.errors == []
    assert compiled.exceptions[0]["applied"] is True
    assert compiled.exceptions[0]["reason"] == "firmware match"
    assert "used_by" not in compiled.exceptions[0]


def test_optional_module_activation_exception_on_inactive_is_error():
    data = deepcopy(_mss_v4_profile().data)
    data["exceptions"] = {"abilities": {"add": [{
        "ability": "Appliance.Test",
        "reason": "test",
        "evidence": {"kind": "test", "id": "x", "date": "2026-12-13"},
        "activate": "meross.energy",
        "entities": ["consumption"],
    }]}}
    compiled = compile_profile(
        ProfileMeta(id="meross.mss.v4s", version="1", source="test",
                    digest=None, requires_engine=">=3.4.0", data=data),
        ["Appliance.Control.ToggleX"])

    assert any("entity 'consumption' is not active" in error
               for error in compiled.errors)
    record = compiled.exceptions[0]
    assert record["applied"] is True
    assert record["reason"] == "test"
    assert record["record_version"] == 2
    assert record["module_validation"] == {
        "status": "error",
        "reason": "entity_not_active",
        "entities": [{"key": "consumption", "status": "not_active"}],
    }
    assert "used_by" not in record


def test_optional_module_abilities_add_reactivates_it():
    data = deepcopy(_mss_v4_profile().data)
    data["exceptions"] = {"abilities": {"add": [{
        "ability": "Appliance.Control.Electricity",
        "reason": "test",
        "evidence": {"kind": "test", "id": "x", "date": "2026-12-13"},
    }]}}
    compiled = compile_profile(
        ProfileMeta(id="meross.mss.v4s", version="1", source="test",
                    digest=None, requires_engine=">=3.4.0", data=data),
        ["Appliance.Control.ToggleX"])

    assert compiled.errors == []
    assert "energy_total" in compiled.entities
    assert "meross.energy@3" in compiled.modules


def test_optional_module_validation_scope_boolean_and_guard():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleDefinition, EntityTemplate, ModuleBuild)
    builder = EntityModuleDefinition(
        name="test.builder", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(key="switch", platform="switch"),),
        builder=lambda context: ModuleBuild(),
    )
    compiled = _compile_custom(
        [builder], [], abilities=[],
        module_entries=[{
            "name": "test.builder", "version": "1", "optional": True,
            "options": {},
        }])
    assert any("optional is not supported for this module" in error
               for error in compiled.errors)

    legacy = EntityModuleDefinition(
        name="test.legacy", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(key="switch", platform="switch"),),
        composes=(), options_schema={
            "type": "object", "additionalProperties": True},
    )
    compiled = _compile_custom(
        [legacy], [], abilities=[],
        module_entries=[{
            "name": "test.legacy", "version": "1", "optional": True,
            "options": {},
        }])
    assert any("optional is not supported for this module" in error
               for error in compiled.errors)

    data = deepcopy(_mss_v4_profile().data)
    data["modules"][1]["optional"] = "yes"
    compiled = compile_profile(
        ProfileMeta(id="meross.mss.v4s", version="1", source="test",
                    digest=None, requires_engine=">=3.4.0", data=data),
        ["Appliance.Control.ToggleX"])
    assert any("optional must be a boolean" in error
               for error in compiled.errors)

    for value in (True, False):
        profile = _mss_v4_profile(requires_engine=">=3.3", optional=value)
        compiled = compile_profile(profile, ["Appliance.Control.ToggleX"])
        assert any("optional modules require requires_engine >=3.4.0"
                   in error for error in compiled.errors)


def test_optional_module_not_in_modules_or_behaviors_when_inactive():
    cap = _optional_capability("test.cap.a", "Appliance.A")
    module = _bound_module(
        "test.runtime", "test.cap.a",
        runtime_fn=lambda context, options: object())
    inactive = _compile_custom(
        [module], [cap], abilities=[],
        module_entries=[{
            "name": "test.runtime", "version": "1", "optional": True,
            "options": {},
        }])
    assert inactive.errors == []
    assert inactive.modules == ()
    assert inactive.module_behaviors == ()

    active = _compile_custom(
        [module], [cap], abilities=["Appliance.A"],
        module_entries=[{
            "name": "test.runtime", "version": "1", "optional": True,
            "options": {},
        }])
    assert active.errors == []
    assert active.modules == ("test.runtime@1",)
    assert len(active.module_behaviors) == 1


def test_optional_module_quirks_validation_and_application():
    cap = _optional_capability("test.cap.a", "Appliance.A")
    definitions = ({"name": "garage_door", "version": "1",
                    "entities": ("switch",)},)
    module = _bound_module(
        "test.quirks", "test.cap.a", quirks=definitions)
    entries = [{
        "name": "test.quirks", "version": "1", "optional": True,
        "options": {},
        "quirks": [{"name": "garage_door", "params": {}}],
    }]
    inactive = _compile_custom(
        [module], [cap], abilities=[], module_entries=entries)
    assert inactive.errors == []
    assert inactive.entities == {}

    active = _compile_custom(
        [module], [cap], abilities=["Appliance.A"], module_entries=entries)
    assert active.errors == []
    assert active.entities["switch"].quirks[0]["name"] == "garage_door"

    malformed = _bound_module(
        "test.badquirk", "test.cap.a",
        quirks=({"name": "bad", "version": "1", "entities": ()},))
    compiled = _compile_custom(
        [malformed], [cap], abilities=[],
        module_entries=[{
            "name": "test.badquirk", "version": "1", "optional": True,
            "options": {},
        }])
    assert any("requires entities" in error for error in compiled.errors)


def test_optional_module_energy_inactive_skips_derived_energy():
    data = deepcopy(_mss_v4_profile().data)
    data["modules"] = [data["modules"][1]]
    data["entities"] = [
        entity for entity in data["entities"] if entity["key"] != "switch"]
    compiled = compile_profile(
        ProfileMeta(id="meross.mss.v4s", version="1", source="test",
                    digest=None, requires_engine=">=3.4.0", data=data),
        ["Appliance.Control.ToggleX"])
    assert compiled.errors == []
    assert compiled.entities == {}
    assert compiled.energy is None
    assert compiled.modules == ()


def test_profile_compiler_preserves_none_and_distinguishes_cache():
    from custom_components.meross_local_cloud.profiles.compiler import (
        ProfileCompiler)
    data = deepcopy(_mss_v4_profile().data)
    data["modules"] = [data["modules"][1]]
    data["entities"] = [
        entity for entity in data["entities"] if entity["key"] != "switch"]
    profile = ProfileMeta(
        id="meross.mss.v4s", version="1", source="test", digest="h",
        requires_engine=">=3.4.0", data=data)
    compiler = ProfileCompiler()

    unknown = compiler.compile(profile, None)
    empty = compiler.compile(profile, [])
    assert unknown.errors == []
    assert empty.errors == []
    assert unknown.abilities_unknown is True
    assert empty.abilities_unknown is False
    assert unknown.abilities == empty.abilities == ()
    assert set(unknown.entities) == {
        "power", "voltage", "current", "consumption",
        "energy_total", "energy_today", "energy_hour",
    }
    assert empty.entities == {}
    assert unknown is not empty
    assert compiler.cache_size == 2
    assert compiler.compile(profile, None) is unknown
    assert compiler.compile(profile, []) is empty


def test_raw_abilities_frozen_effective_follows_exception_add():
    data = deepcopy(_mss_v4_profile().data)
    data["exceptions"] = {"abilities": {"add": [{
        "ability": "Appliance.Control.ElectricityX", "reason": "fixture"}]}}
    profile = ProfileMeta(
        id="meross.mss.v4s", version="1", source="test", digest=None,
        requires_engine=">=3.4.0", data=data)

    compiled = compile_profile(profile, ["Appliance.Control.ToggleX"])

    # Brut : snapshot de début de compilation, figé avant exceptions.
    assert compiled.abilities == ("Appliance.Control.ToggleX",)
    # Effectif : après application de l'exception add.
    assert compiled.effective_abilities == (
        "Appliance.Control.ElectricityX", "Appliance.Control.ToggleX")
    assert compiled.abilities_unknown is False


def test_effective_abilities_reflect_exception_ignore():
    data = deepcopy(_mss_v4_profile().data)
    data["exceptions"] = {"abilities": {"ignore": [{
        "ability": "Appliance.Control.Electricity", "reason": "fixture"}]}}
    profile = ProfileMeta(
        id="meross.mss.v4s", version="1", source="test", digest=None,
        requires_engine=">=3.4.0", data=data)

    compiled = compile_profile(
        profile, ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])

    assert compiled.abilities == (
        "Appliance.Control.Electricity", "Appliance.Control.ToggleX")
    assert compiled.effective_abilities == ("Appliance.Control.ToggleX",)
    assert compiled.abilities_unknown is False


def test_abilities_unknown_with_exception_add():
    data = deepcopy(_mss_v4_profile().data)
    data["exceptions"] = {"abilities": {"add": [{
        "ability": "Appliance.Control.ElectricityX", "reason": "fixture"}]}}
    profile = ProfileMeta(
        id="meross.mss.v4s", version="1", source="test", digest=None,
        requires_engine=">=3.4.0", data=data)

    compiled = compile_profile(profile, None)

    # Cas clé : brut vide, effectif non vide, drapeau unknown.
    assert compiled.abilities == ()
    assert compiled.abilities_unknown is True
    assert "Appliance.Control.ElectricityX" in compiled.effective_abilities


def test_effective_abilities_set_on_early_engine_error():
    compiled = compile_profile(
        _mss_v4_profile(requires_engine=">=99.0"),
        ["Appliance.Control.ToggleX"])

    assert compiled.errors  # requires_engine non satisfait -> retour précoce
    assert compiled.abilities == ("Appliance.Control.ToggleX",)
    assert compiled.effective_abilities == compiled.abilities
    assert compiled.abilities_unknown is False


def _compile_exception_document(exceptions, *, firmware=None, abilities=(),
                                requires_engine=">=3.4.0"):
    data = {
        "schema_version": 4,
        "profile": {
            "id": "test.exceptions", "version": "1",
            "requires_engine": requires_engine,
        },
        "match": {"type": ["test"]},
        "entities": [],
        "modules": [],
        "exceptions": exceptions,
    }
    return compile_profile(
        ProfileMeta(
            id="test.exceptions", version="1", source="test", digest=None,
            requires_engine=requires_engine, data=data),
        abilities, firmware=firmware)


@pytest.mark.parametrize(
    "spec", [None, "", "*", " * ", " \t\n\r\v\f"])
@pytest.mark.parametrize("firmware", [None, "7.7.0", "malformed"])
def test_firmware_absent_constraint_matches_without_reading_device(
        spec, firmware):
    compiled = _compile_exception_document(
        {"abilities": {"add": [{
            "ability": "Appliance.A", "firmware": spec}]}},
        firmware=firmware)

    assert compiled.errors == []
    assert compiled.effective_abilities == ("Appliance.A",)
    assert compiled.exceptions[0]["applied"] is True


@pytest.mark.parametrize(
    ("spec", "firmware", "applied"),
    [
        (">=7.6.20", "7.6.20", True),
        (">=7.6.20", "7.6.19", False),
        ("<=7.6.20", "7.6.20", True),
        ("<=7.6.20", "7.6.21", False),
        ("==7.7.0", "7.7.0", True),
        ("==7.7.0", "7.7.1", False),
        (">7.6.20", "7.6.21", True),
        (">7.6.20", "7.6.20", False),
        ("<8.0", "7.7.0", True),
        ("<8.0", "8.0", False),
        ("7.7.0", "7.7.0", True),
        ("7.7.0", "7.7.1", False),
        (">=7.6.20 <8.0", "7.7.0", True),
        (">=7.6.20\t<8.0", "7.7.0", True),
        (">=7.6.20 <8.0", "8.1.0", False),
        (">=8.0 <7.0", "8.0", False),
    ],
)
def test_firmware_operators_boundaries_and_conjunction(
        spec, firmware, applied):
    compiled = _compile_exception_document(
        {"abilities": {"add": [{
            "ability": "Appliance.A", "firmware": spec}]}},
        firmware=firmware)

    assert compiled.errors == []
    assert compiled.exceptions[0]["applied"] is applied
    assert ("Appliance.A" in compiled.effective_abilities) is applied


@pytest.mark.parametrize(
    ("spec", "firmware"),
    [
        ("123", "123"),
        ("1!2.0", "1!2.0"),
        ("1.0+local", "1.0+local"),
        ("1.0rc1", "1.0rc1"),
    ],
)
def test_firmware_accepts_packaging_version_forms(spec, firmware):
    compiled = _compile_exception_document(
        {"abilities": {"add": [{
            "ability": "Appliance.A", "firmware": spec}]}},
        firmware=firmware)

    assert compiled.errors == []
    assert compiled.exceptions[0]["applied"] is True
    assert compiled.effective_abilities == ("Appliance.A",)


@pytest.mark.parametrize(
    "spec",
    [
        123,
        ["7.7.0"],
        True,
        "\u00a0",
        "1.0\u00a0",
        "1.0\u2003",
        ">=7.6.20\u00a0 <8.0",
        "garbage",
        ">=7.6.20 trailing-garbage",
        ">= 7.6.20",
        ">=",
        "7..7",
        "v1.0",
        "=7.7.0",
        "=",
        ">=7.6.20\u00a0<8.0",
    ],
)
def test_firmware_invalid_constraint_is_stable_and_fail_closed(spec):
    compiled = _compile_exception_document(
        {"abilities": {"add": [{
            "ability": "Appliance.A", "firmware": spec}]}},
        firmware="7.7.0")

    assert compiled.errors == [
        "exceptions.abilities.add[0].firmware: invalid firmware constraint"]
    assert str(spec) not in compiled.errors[0]
    assert "7.7.0" not in compiled.errors[0]
    assert compiled.exceptions[0]["applied"] is False
    assert compiled.effective_abilities == ()


def test_firmware_invalid_spec_is_an_error_even_without_device_firmware():
    compiled = _compile_exception_document(
        {"abilities": {"add": [{
            "ability": "Appliance.A", "firmware": "garbage"}]}},
        firmware=None)

    assert compiled.errors == [
        "exceptions.abilities.add[0].firmware: invalid firmware constraint"]
    assert compiled.exceptions[0]["applied"] is False


@pytest.mark.parametrize("firmware", [None, "malformed"])
def test_firmware_valid_spec_with_bad_device_is_not_a_profile_error(firmware):
    compiled = _compile_exception_document(
        {"abilities": {"add": [{
            "ability": "Appliance.A", "firmware": ">=7.6.20"}]}},
        firmware=firmware)

    assert compiled.errors == []
    assert compiled.exceptions[0]["applied"] is False
    assert compiled.effective_abilities == ()


def test_firmware_structure_precedes_spec_and_preserves_yaml_index():
    compiled = _compile_exception_document(
        {"abilities": {"add": [
            {"firmware": "garbage"},
            {"ability": 123, "firmware": "garbage"},
            {"ability": "Appliance.Valid", "firmware": "garbage"},
        ]}},
        firmware="7.7.0")

    assert compiled.errors == [
        "exceptions.abilities.add: ability is required",
        "exceptions.abilities.add: ability is required",
        "exceptions.abilities.add[2].firmware: invalid firmware constraint",
    ]
    assert len(compiled.exceptions) == 1
    assert compiled.exceptions[0]["target"] == "Appliance.Valid"
    assert compiled.exceptions[0]["applied"] is False


def test_firmware_error_order_follows_actions_then_yaml_order():
    compiled = _compile_exception_document(
        {
            "namespaces": {
                "ignore": [{"namespace": "N", "firmware": "bad-ns-ignore"}],
                "observe": [{"namespace": "O", "firmware": "bad-ns-observe"}],
            },
            "abilities": {
                "ignore": [{"ability": "I", "firmware": "bad-ab-ignore"}],
                "add": [{"ability": "A", "firmware": "bad-ab-add"}],
            },
        },
        firmware="7.7.0")

    assert compiled.errors == [
        "exceptions.abilities.add[0].firmware: invalid firmware constraint",
        "exceptions.abilities.ignore[0].firmware: invalid firmware constraint",
        "exceptions.namespaces.observe[0].firmware: invalid firmware constraint",
        "exceptions.namespaces.ignore[0].firmware: invalid firmware constraint",
    ]
    assert [(item["kind"], item["action"])
            for item in compiled.exceptions] == [
        ("ability", "add"), ("ability", "ignore"),
        ("namespace", "observe"), ("namespace", "ignore"),
    ]
    assert all(item["applied"] is False for item in compiled.exceptions)
    assert all("bad-" not in error for error in compiled.errors)


@pytest.mark.parametrize(
    ("section", "action", "target_key", "target", "path"),
    [
        ("abilities", "add", "ability", "Appliance.Add",
         "exceptions.abilities.add[0].firmware"),
        ("abilities", "ignore", "ability", "Appliance.Ignore",
         "exceptions.abilities.ignore[0].firmware"),
        ("namespaces", "observe", "namespace", "test.observed",
         "exceptions.namespaces.observe[0].firmware"),
        ("namespaces", "ignore", "namespace", "test.ignored",
         "exceptions.namespaces.ignore[0].firmware"),
    ],
)
@pytest.mark.parametrize(
    "spec",
    ["garbage", "1.0\u00a0", "1.0\u2003", ">=7.6.20\u00a0 <8.0"])
def test_firmware_invalid_constraint_on_all_four_actions(
        section, action, target_key, target, path, spec):
    entry = {target_key: target, "firmware": spec}
    if action == "observe":
        entry["activate"] = "test.cap"
    compiled = _compile_exception_document(
        {section: {action: [entry]}},
        abilities=("Appliance.Ignore",), firmware="7.7.0")

    assert compiled.errors == [f"{path}: invalid firmware constraint"]
    assert compiled.exceptions[0]["applied"] is False
    assert str(spec) not in compiled.errors[0]
    if action == "add":
        assert "Appliance.Add" not in compiled.effective_abilities
    elif action == "ignore":
        assert "Appliance.Ignore" in compiled.effective_abilities
    elif action == "observe":
        assert "test.observed" not in compiled.namespaces


def test_firmware_grammar_does_not_change_engine_requirement_grammar():
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        _optional_requires_engine_ok)
    from custom_components.meross_local_cloud.profiles.registry import (
        engine_satisfies)

    assert engine_satisfies(">= 3.4.0") is True
    assert _optional_requires_engine_ok(">= 3.4.0") is True
    assert engine_satisfies("> =3.4.0") is False
    assert _optional_requires_engine_ok("> =3.4.0") is False

    profile = _mss_v4_profile(requires_engine=">= 3.4.0")
    compiled = compile_profile(
        profile,
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])
    assert not any("requires_engine" in error for error in compiled.errors)


def _composition_module(name, compositions, *, bound=True):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityGroup, EntityModuleDefinition, EntityTemplate, FieldBinding)
    first = compositions[0]
    key = first.group if isinstance(first, CapabilityGroup) else first.name
    template = EntityTemplate(
        key="switch", platform="switch",
        state=(FieldBinding(key, "value", "value"),) if bound else ())
    return EntityModuleDefinition(
        name=name, version="1", min_engine=">=3.0",
        entities=(template,), composes=tuple(compositions),
        options_schema={"type": "object", "additionalProperties": True})


def _compile_single_capability(capability, *, grouped=False, abilities=(),
                               exceptions=None, optional=True, options=None,
                               firmware=None, bound=True):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup)
    candidate = CapabilityCandidate(capability.name, "^1", 10)
    composition = (CapabilityGroup("group", (candidate,))
                   if grouped else candidate)
    module = _composition_module(
        "test.module", (composition,), bound=bound)
    entry = {
        "name": module.name, "version": module.version,
        "options": options or {},
    }
    if optional:
        entry["optional"] = True
    return _compile_custom(
        [module], [capability], abilities=abilities,
        module_entries=[entry], exceptions=exceptions, firmware=firmware)


def _observe(capability_name, *, namespace="test.ns", firmware=None):
    entry = {"namespace": namespace, "activate": capability_name}
    if firmware is not None:
        entry["firmware"] = firmware
    return entry


def _ability_action(action, ability, *, activate=None, firmware=None):
    entry = {"ability": ability}
    if activate is not None:
        entry["activate"] = activate
    if firmware is not None:
        entry["firmware"] = firmware
    return entry


@pytest.mark.parametrize("grouped", [False, True])
def test_invalid_ignore_constraints_do_not_feed_admission_vetoes(grouped):
    capability = _optional_capability(
        "test.cap", "Appliance.A", consumes_namespaces=("test.ns",))
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=["Appliance.A"],
        exceptions={
            "abilities": {"ignore": [
                _ability_action("ignore", "Appliance.A", firmware="garbage")]},
            "namespaces": {"ignore": [{
                "namespace": "test.ns", "firmware": "garbage"}]},
        },
        firmware="7.7.0")

    assert "switch" in compiled.entities
    assert compiled.errors == [
        "exceptions.abilities.ignore[0].firmware: invalid firmware constraint",
        "exceptions.namespaces.ignore[0].firmware: invalid firmware constraint",
    ]


@pytest.mark.parametrize("grouped", [False, True])
def test_invalid_observe_does_not_activate_capability_or_namespace(grouped):
    capability = _optional_capability("test.cap", "Appliance.A")
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=[],
        exceptions={"namespaces": {"observe": [
            _observe("test.cap", namespace="test.observed",
                     firmware="garbage")]}},
        firmware="7.7.0")

    assert compiled.entities == {}
    assert "test.observed" not in compiled.namespaces
    assert compiled.errors == [
        "exceptions.namespaces.observe[0].firmware: invalid firmware constraint"]


@pytest.mark.parametrize("grouped", [False, True])
def test_observe_alone_preserves_selection_with_simple_ability_absence(grouped):
    capability = _optional_capability("test.cap", "Appliance.A")
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=[],
        exceptions={"namespaces": {"observe": [_observe("test.cap")]}})

    assert compiled.errors == []
    assert "switch" in compiled.entities


@pytest.mark.parametrize("grouped", [False, True])
def test_observe_with_unmatched_firmware_does_not_activate(grouped):
    capability = _optional_capability("test.cap", "Appliance.A")
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=[],
        exceptions={"namespaces": {"observe": [
            _observe("test.cap", namespace="test.observed",
                     firmware=">=7.6.20 <8.0")]}},
        firmware="8.1.0")

    assert compiled.errors == []
    assert compiled.entities == {}
    assert "test.observed" not in compiled.namespaces
    assert compiled.exceptions[0]["applied"] is False


@pytest.mark.parametrize("action", ["add", "ignore"])
@pytest.mark.parametrize("grouped", [False, True])
def test_ability_activate_records_are_not_observed_capabilities(
        action, grouped):
    capability = _optional_capability("test.cap", "Appliance.A")
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=[],
        exceptions={"abilities": {action: [
            _ability_action(action, "Appliance.Other",
                            activate="test.cap")]}})

    assert compiled.errors == []
    assert compiled.entities == {}
    assert compiled.exceptions[0]["applied"] is True


@pytest.mark.parametrize("grouped", [False, True])
def test_optional_module_becomes_inactive_by_matched_ignore_veto(grouped):
    capability = _optional_capability("test.cap", "Appliance.A")
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=["Appliance.A"],
        exceptions={
            "abilities": {"ignore": [_ability_action("ignore", "Appliance.A")]},
            "namespaces": {"observe": [_observe("test.cap")]},
        })

    assert compiled.entities == {}
    assert compiled.modules == ()
    assert compiled.errors == [
        "test.cap: explicitly ignored ability 'Appliance.A' is required"]
    assert compiled.effective_abilities == ()


@pytest.mark.parametrize("grouped", [False, True])
def test_unmatched_ignore_does_not_veto_and_observe_is_preserved(grouped):
    capability = _optional_capability("test.cap", "Appliance.A")
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=[],
        exceptions={
            "abilities": {"ignore": [
                _ability_action("ignore", "Appliance.A",
                                firmware=">=7.6.20 <8.0")]},
            "namespaces": {"observe": [_observe("test.cap")]},
        },
        firmware="8.1.0")

    assert compiled.errors == []
    assert "switch" in compiled.entities


@pytest.mark.parametrize("grouped", [False, True])
def test_ignore_without_observe_keeps_downstream_selection_error(grouped):
    capability = _optional_capability("test.cap", "Appliance.A")
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=["Appliance.A"],
        exceptions={"abilities": {"ignore": [
            _ability_action("ignore", "Appliance.A")]}},
        optional=False, bound=False)

    assert compiled.entities == {}
    assert ("test.cap: explicitly ignored ability 'Appliance.A' is required"
            in compiled.errors)
    assert any("no capability selected" in error
               for error in compiled.errors)


@pytest.mark.parametrize("grouped", [False, True])
def test_unknown_abilities_keep_optimistic_ignore_observe_behavior(grouped):
    capability = _optional_capability("test.cap", "Appliance.A")
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=None,
        exceptions={
            "abilities": {"ignore": [_ability_action("ignore", "Appliance.A")]},
            "namespaces": {"observe": [_observe("test.cap")]},
        })

    assert "switch" in compiled.entities
    assert compiled.abilities_unknown is True
    assert not any("explicitly ignored ability" in error
                   for error in compiled.errors)


@pytest.mark.parametrize("grouped", [False, True])
def test_unknown_abilities_still_enforce_namespace_veto(grouped):
    capability = _optional_capability(
        "test.cap", "Appliance.A", consumes_namespaces=("test.ns",))
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=None,
        exceptions={"namespaces": {
            "observe": [_observe("test.cap")],
            "ignore": [{"namespace": "test.ns"}],
        }})

    assert compiled.entities == {}
    assert "test.ns" not in compiled.namespaces
    assert compiled.errors == [
        "test.cap: ignored namespace 'test.ns' is required"]


def test_grouped_admission_precedes_option_validation():
    capability = _optional_capability(
        "test.cap", "Appliance.A",
        options_schema={
            "type": "object",
            "properties": {
                "payload_shape": {"type": "string", "enum": ["object"]},
            },
            "additionalProperties": False,
        })
    compiled = _compile_single_capability(
        capability, grouped=True, abilities=["Appliance.A"],
        exceptions={"abilities": {"ignore": [
            _ability_action("ignore", "Appliance.A")]}},
        options={"capabilities": {"group": {
            "options": {"payload_shape": "invalid"}}}})

    assert compiled.entities == {}
    assert ("test.cap: explicitly ignored ability 'Appliance.A' is required"
            in compiled.errors)
    assert not any("options" in error for error in compiled.errors)


@pytest.mark.parametrize(
    ("electricityx_total", "electricity_total"),
    [(40, 20), (20, 40)],
)
def test_grouped_ignore_error_is_emitted_on_either_side_of_winner(
        electricityx_total, electricity_total):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup)
    candidate_priority = 5
    profile_priority = 10
    electricityx = _optional_capability(
        "electricityx", "Appliance.Ignored",
        priority=electricityx_total - candidate_priority - profile_priority)
    electricity = _optional_capability(
        "electricity", "Appliance.Keep",
        priority=electricity_total - candidate_priority - profile_priority)
    assert (candidate_priority + electricityx.priority + profile_priority
            == electricityx_total)
    assert (candidate_priority + electricity.priority + profile_priority
            == electricity_total)
    module = _composition_module(
        "test.priority",
        (CapabilityGroup("group", (
            CapabilityCandidate("electricityx", "^1", candidate_priority),
            CapabilityCandidate("electricity", "^1", candidate_priority),
        )),))
    compiled = _compile_custom(
        [module], [electricityx, electricity],
        abilities=["Appliance.Ignored", "Appliance.Keep"],
        module_entries=[{
            "name": module.name, "version": module.version,
            "options": {"capabilities": {"group": {
                "priority": profile_priority}}},
        }],
        exceptions={
            "abilities": {"ignore": [
                _ability_action("ignore", "Appliance.Ignored")]},
            "namespaces": {"observe": [_observe("electricityx")]},
        })

    assert compiled.entities["switch"].requires == ("Appliance.Keep",)
    assert ("electricityx: explicitly ignored ability "
            "'Appliance.Ignored' is required") in compiled.errors
    assert not any("priority tie" in error for error in compiled.errors)


@pytest.mark.parametrize("exclusion", ["enabled", "select"])
def test_grouped_candidate_excluded_before_admission_has_no_ignore_error(
        exclusion):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup)
    electricityx = _optional_capability("electricityx", "Appliance.Ignored")
    electricity = _optional_capability("electricity", "Appliance.Keep")
    module = _composition_module(
        "test.excluded",
        (CapabilityGroup("group", (
            CapabilityCandidate("electricityx", "^1", 10),
            CapabilityCandidate("electricity", "^1", 10),
        )),))
    group_options = ({"enabled": False} if exclusion == "enabled"
                     else {"select": "electricity"})
    compiled = _compile_custom(
        [module], [electricityx, electricity], abilities=["Appliance.Keep"],
        module_entries=[{
            "name": module.name, "version": module.version,
            "optional": True,
            "options": {"capabilities": {"group": group_options}},
        }],
        exceptions={"abilities": {"ignore": [
            _ability_action("ignore", "Appliance.Ignored")]}})

    assert not any("explicitly ignored ability" in error
                   for error in compiled.errors)
    if exclusion == "enabled":
        assert compiled.entities == {}
    else:
        assert compiled.entities["switch"].requires == ("Appliance.Keep",)


@pytest.mark.parametrize("grouped", [False, True])
def test_optional_module_already_inactive_still_reports_evaluated_ignore(
        grouped):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup)
    missing = _optional_capability("test.missing", "Appliance.Missing")
    ignored = _optional_capability("test.ignored", "Appliance.Ignored")
    if grouped:
        compositions = (
            CapabilityGroup("missing", (
                CapabilityCandidate("test.missing", "^1", 10),)),
            CapabilityGroup("ignored", (
                CapabilityCandidate("test.ignored", "^1", 10),)),
        )
    else:
        compositions = (
            CapabilityCandidate("test.missing", "^1", 10),
            CapabilityCandidate("test.ignored", "^1", 10),
        )
    module = _composition_module("test.optional", compositions)
    compiled = _compile_custom(
        [module], [missing, ignored], abilities=[],
        module_entries=[{
            "name": module.name, "version": module.version,
            "optional": True, "options": {},
        }],
        exceptions={
            "abilities": {"ignore": [
                _ability_action("ignore", "Appliance.Ignored")]},
            "namespaces": {"observe": [_observe("test.ignored")]},
        })

    assert compiled.entities == {}
    assert compiled.modules == ()
    assert ("test.ignored: explicitly ignored ability "
            "'Appliance.Ignored' is required") in compiled.errors
    assert not any("test.missing: explicitly ignored ability" in error
                   for error in compiled.errors)


@pytest.mark.parametrize(
    "order",
    [("test.cap.a", "test.cap.b"), ("test.cap.b", "test.cap.a")],
)
def test_select_capability_early_return_when_a_becomes_refused(order):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate)
    cap_a = _optional_capability("test.cap.a", "Appliance.Ignored")
    cap_b = _optional_capability("test.cap.b", "Appliance.Keep")
    module = _composition_module(
        "test.legacy",
        tuple(CapabilityCandidate(name, "^1", 10) for name in order),
        bound=False)
    entries = [{
        "name": module.name, "version": module.version, "options": {},
    }]
    baseline = _compile_custom(
        [module], [cap_a, cap_b],
        abilities=["Appliance.Ignored", "Appliance.Keep"],
        module_entries=entries)
    expected_baseline = ("Appliance.Ignored" if order[0] == "test.cap.a"
                         else "Appliance.Keep")
    assert baseline.errors == []
    assert baseline.entities["switch"].requires == (expected_baseline,)

    compiled = _compile_custom(
        [module], [cap_a, cap_b],
        abilities=["Appliance.Ignored", "Appliance.Keep"],
        module_entries=entries,
        exceptions={"abilities": {"ignore": [
            _ability_action("ignore", "Appliance.Ignored")]}})

    assert compiled.entities["switch"].requires == ("Appliance.Keep",)
    error = ("test.cap.a: explicitly ignored ability "
             "'Appliance.Ignored' is required")
    if order[0] == "test.cap.a":
        assert error in compiled.errors
    else:
        assert error not in compiled.errors


@pytest.mark.parametrize(
    "order",
    [("test.cap.a", "test.cap.b"), ("test.cap.b", "test.cap.a")],
)
def test_select_capability_early_return_when_a_becomes_observed(order):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate)
    cap_a = _optional_capability("test.cap.a", "Appliance.A")
    cap_b = _optional_capability("test.cap.b", "Appliance.Ignored")
    module = _composition_module(
        "test.legacy",
        tuple(CapabilityCandidate(name, "^1", 10) for name in order),
        bound=False)
    entries = [{
        "name": module.name, "version": module.version, "options": {},
    }]
    ignore = {"abilities": {"ignore": [
        _ability_action("ignore", "Appliance.Ignored")]}}
    baseline = _compile_custom(
        [module], [cap_a, cap_b], abilities=["Appliance.Ignored"],
        module_entries=entries, exceptions=ignore)
    assert baseline.entities == {}

    compiled = _compile_custom(
        [module], [cap_a, cap_b], abilities=["Appliance.Ignored"],
        module_entries=entries,
        exceptions={
            "abilities": ignore["abilities"],
            "namespaces": {"observe": [_observe("test.cap.a")]},
        })

    assert compiled.entities["switch"].requires == ("Appliance.A",)
    error = ("test.cap.b: explicitly ignored ability "
             "'Appliance.Ignored' is required")
    if order[0] == "test.cap.a":
        assert error not in compiled.errors
    else:
        assert error in compiled.errors


@pytest.mark.parametrize("grouped", [False, True])
def test_ignored_observe_is_excluded_from_observed_caps(grouped):
    capability = _optional_capability(
        "test.cap", "Appliance.A", consumes_namespaces=("test.ns",))
    observe = _observe("test.cap", namespace="test.ignored")
    control = _compile_single_capability(
        capability, grouped=grouped, abilities=[],
        exceptions={"namespaces": {"observe": [observe]}})
    compiled = _compile_single_capability(
        capability, grouped=grouped, abilities=[],
        exceptions={"namespaces": {
            "observe": [observe],
            "ignore": [{"namespace": "test.ignored"}],
        }})

    # Sans ignore, observe active bien la capability malgré l'ability absente.
    assert control.errors == []
    assert "switch" in control.entities
    # Le namespace consommé est différent : aucun veto d’admission n’explique
    # le refus. Seule la provenance observed_caps est filtrée.
    assert compiled.entities == {}
    assert compiled.errors == []
    assert "test.ns" in compiled.namespaces
    assert "test.ignored" not in compiled.namespaces
    assert [item["applied"] for item in compiled.exceptions] == [True, True]


def test_direct_select_capability_enforces_ignored_namespace():
    capability = _optional_capability(
        "test.cap", "Appliance.A", consumes_namespaces=("test.ns",))
    baseline = _compile_single_capability(
        capability, grouped=False, abilities=["Appliance.A"],
        optional=False, bound=False)
    compiled = _compile_single_capability(
        capability, grouped=False, abilities=["Appliance.A"],
        exceptions={"namespaces": {"ignore": [{"namespace": "test.ns"}]}},
        optional=False, bound=False)

    # Le sous-ensemble d'abilities suffirait sans le veto namespace direct.
    assert baseline.errors == []
    assert "switch" in baseline.entities
    assert compiled.entities == {}
    assert "test.ns" not in compiled.namespaces
    assert compiled.errors == [
        "test.cap: ignored namespace 'test.ns' is required",
        "test.module: no capability selected for 'switch'",
    ]


def test_subdevice_exception_free_hub_is_healthy_witness():
    data = _hub_v4_data()

    compiled = _compile_hub_v4(data)

    assert compiled.errors == []
    assert len(compiled.subdevices) == 7
    assert set(compiled.entities) == {"online"}
    assert compiled.exceptions == ()


@pytest.mark.parametrize("value", [
    _subdevice_exception(),
    {},
    None,
    123,
    {"abilities": 123},
    {"abilities": {"add": [{"reason": "missing ability"}]}},
])
def test_subdevice_exceptions_presence_is_rejected_before_compilation(value):
    data = _hub_v4_data()
    data["subdevices"][2]["exceptions"] = deepcopy(value)

    compiled = _compile_hub_v4(data)

    assert compiled.errors == [_subdevice_error(data, 2)]
    assert [template.uid for template in compiled.subdevices] == [
        "subdevice:0", "subdevice:1", "subdevice:3",
        "subdevice:4", "subdevice:5", "subdevice:6",
    ]
    assert set(compiled.entities) == {"online"}
    assert compiled.exceptions == ()
    assert "Test.Subdevice.Marker" not in compiled.effective_abilities


def test_subdevice_exception_indexes_and_order_are_stable():
    data = _hub_v4_data()
    for index, value in ((1, {}), (4, None), (6, _subdevice_exception())):
        data["subdevices"][index]["exceptions"] = value

    compiled = _compile_hub_v4(data)

    assert compiled.errors == [
        _subdevice_error(data, 1),
        _subdevice_error(data, 4),
        _subdevice_error(data, 6),
    ]
    assert [template.uid for template in compiled.subdevices] == [
        "subdevice:0", "subdevice:2", "subdevice:3", "subdevice:5",
    ]
    assert compiled.exceptions == ()


@pytest.mark.parametrize("field", ["requires", "match"])
def test_subdevice_exception_guard_precedes_early_continue(field):
    data = _hub_v4_data()
    template = data["subdevices"][0]
    template["exceptions"] = {}
    if field == "requires":
        template["requires"] = {"abilities": ["Appliance.Not.Granted"]}
    else:
        template["match"] = {"type": []}

    compiled = _compile_hub_v4(data)

    assert compiled.errors == [_subdevice_error(data, 0)]
    assert len(compiled.subdevices) == 6


def test_subdevice_exception_does_not_replace_requires_engine_error():
    data = _hub_v4_data()
    data["profile"]["requires_engine"] = ">=99.0"
    data["subdevices"][0]["exceptions"] = {}

    compiled = _compile_hub_v4(data)

    assert len(compiled.errors) == 1
    assert compiled.errors[0].startswith(
        f"{data['profile']['id']}: requires_engine ")
    assert not any("subdevice[" in error for error in compiled.errors)
    assert compiled.subdevices == ()


def test_subdevice_non_dict_items_keep_malformed_template():
    class MappingTemplate(Mapping):
        def __init__(self, raw):
            self.raw = raw

        def __getitem__(self, key):
            return self.raw[key]

        def __iter__(self):
            return iter(self.raw)

        def __len__(self):
            return len(self.raw)

    data = _hub_v4_data()
    data["subdevices"][0] = "nope"
    data["subdevices"][1] = MappingTemplate({
        "match": {"type": ["ms130"]},
        "entities": [],
        "exceptions": {},
    })
    data["subdevices"][2]["exceptions"] = {}

    compiled = _compile_hub_v4(data)

    assert compiled.errors == [
        "subdevice:0: malformed template",
        "subdevice:1: malformed template",
        _subdevice_error(data, 2),
    ]
    assert not any(error == _subdevice_error(data, 1)
                   for error in compiled.errors)
    assert len(compiled.subdevices) == 4


def test_root_effects_and_errors_coexist_with_subdevice_rejection():
    baseline_data = _hub_v4_data()
    baseline_data["exceptions"] = _subdevice_exception("Test.Root.Marker")
    baseline = _compile_hub_v4(baseline_data)
    assert baseline.errors == []

    data = deepcopy(baseline_data)
    data["entities"].append({
        "key": "broken_root", "platform": "sensor", "raw": True,
        "state": {"namespace": "Appliance.Unknown",
                  "fields": {"value": "value"}},
    })
    data["subdevices"][0]["exceptions"] = {}
    data["subdevices"][1]["match"] = {"type": []}

    compiled = _compile_hub_v4(data)

    assert _subdevice_error(data, 0) in compiled.errors
    assert any("subdevice:1: match.type" in error
               for error in compiled.errors)
    assert any("unknown state namespace" in error
               for error in compiled.errors)
    assert compiled.abilities == baseline.abilities
    assert compiled.effective_abilities == baseline.effective_abilities
    assert compiled.abilities_unknown == baseline.abilities_unknown
    assert compiled.exceptions == baseline.exceptions
    assert "Test.Root.Marker" in compiled.effective_abilities
    assert len(compiled.module_behaviors) == len(baseline.module_behaviors)
    for (adapter, options), (base_adapter, base_options) in zip(
            compiled.module_behaviors, baseline.module_behaviors):
        assert type(adapter) is type(base_adapter)
        assert adapter._factory == base_adapter._factory
        assert options == base_options


def test_root_exceptions_and_extension_keys_are_preserved():
    data = _hub_v4_data()
    data["exceptions"] = _subdevice_exception("Test.Root.Marker")
    data["x-root"] = _subdevice_exception("Test.RootExtension.Marker")
    data["subdevices"][0]["x-exceptions"] = _subdevice_exception(
        "Test.SubdeviceExtension.Marker")

    compiled = _compile_hub_v4(data)

    assert compiled.errors == []
    assert len(compiled.subdevices) == 7
    assert len(compiled.exceptions) == 1
    assert compiled.exceptions[0]["target"] == "Test.Root.Marker"
    assert "Test.Root.Marker" in compiled.effective_abilities
    assert "Test.RootExtension.Marker" not in compiled.effective_abilities
    assert "Test.SubdeviceExtension.Marker" not in compiled.effective_abilities


def test_subdevice_exception_builder_indexes_are_local_and_not_deduplicated():
    from custom_components.meross_local_cloud.profiles.capabilities import (
        CapabilityRegistry)
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        compile_profile_v4)
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleDefinition, EntityModuleRegistry, ModuleBuild)

    calls = []

    def make_module(name, subdevices):
        def builder(context):
            calls.append(name)
            return ModuleBuild(subdevices=deepcopy(subdevices))

        return EntityModuleDefinition(
            name=name, version="1", min_engine=">=3.0", entities=(),
            options_schema={"type": "object", "additionalProperties": True},
            builder=builder)

    first = make_module("test.builder.a", (
        {"match": {"type": ["ms100"]}, "entities": []},
        {"match": {"type": ["ms130"]}, "entities": [], "exceptions": {}},
    ))
    second = make_module("test.builder.b", (
        {"match": {"type": ["ms200"]}, "entities": [], "exceptions": None},
    ))
    data = {
        "schema_version": 4,
        "profile": {
            "id": "test.subdevice.builders", "version": "1",
            "requires_engine": ">=3.4.0",
        },
        "match": {"kind": "hub", "type": ["test"]},
        "payloads": {},
        "entities": [],
        "modules": [
            {"name": "test.builder.a", "version": "1", "options": {}},
            {"name": "test.builder.b", "version": "1", "options": {}},
        ],
        "subdevices": [{
            "match": {"type": ["ms400"]}, "entities": [], "exceptions": {},
        }],
    }
    profile = ProfileMeta(
        id="test.subdevice.builders", version="1", source="test",
        digest=None, requires_engine=">=3.4.0", data=data)

    compiled = compile_profile_v4(
        profile, [], capabilities=CapabilityRegistry(),
        entity_modules=EntityModuleRegistry([first, second]))

    repeated = _subdevice_error(data, 0)
    assert calls == ["test.builder.a", "test.builder.b"]
    assert compiled.errors == [
        _subdevice_error(data, 1),
        repeated,
        repeated,
    ]
    assert compiled.errors.count(repeated) == 2
    assert compiled.modules == ("test.builder.a@1", "test.builder.b@1")
    assert len(compiled.subdevices) == 1
    assert compiled.subdevices[0].match == {"type": ["ms100"]}
    assert compiled.exceptions == ()


# D2-B records V2: shared helpers and late-validation matrix.
def _d2b_module():
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleDefinition, EntityTemplate)

    return EntityModuleDefinition(
        name="test.module", version="1", min_engine=">=3.0",
        entities=(
            EntityTemplate(key="present", platform="switch"),
            EntityTemplate(key="optional", platform="sensor", optional=True),
            EntityTemplate(key="required", platform="sensor"),
        ))


def _d2b_record(entities, **overrides):
    record = {
        "kind": "ability",
        "target": "Test.Target",
        "action": "add",
        "firmware": None,
        "evidence": {
            "kind": "document", "id": "d2b", "date": "2027-01-02"},
        "activate": "test.module",
        "entities": entities,
        "reason": "original proof",
        "applied": True,
        "record_version": 2,
    }
    record.update(overrides)
    return record


def _d2b_apply(record, *, declared=True, inactive=False, capabilities=None):
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        _apply_module_activations)
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleRegistry)
    from custom_components.meross_local_cloud.profiles.models import (
        CompiledProfile)

    compiled = CompiledProfile(
        profile_id="test.d2b", version="1", schema_version=4,
        entities={"present": object()}, exceptions=(record,))
    data = {
        "modules": ([{"name": "test.module", "version": "1"}]
                    if declared else []),
    }
    registry = EntityModuleRegistry([_d2b_module()] if declared else [])
    _apply_module_activations(
        data, registry, compiled, capabilities,
        frozenset({"test.module"} if inactive else ()))
    return compiled


@pytest.mark.parametrize(
    "entities,expected_status,expected_reason,expected_entities,error_parts",
    [
        (["present"], "valid", None, [("present", "present")], []),
        (["optional"], "noop", "optional_entity_absent",
         [("optional", "optional_absent")], []),
        (["optional", "present"], "partial", "optional_entity_absent",
         [("optional", "optional_absent"), ("present", "present")], []),
        (["present", "optional"], "partial", "optional_entity_absent",
         [("present", "present"), ("optional", "optional_absent")], []),
        (["ghost"], "error", "entity_not_declared",
         [("ghost", "not_declared")], ["entity 'ghost' is not declared"]),
        (["required"], "error", "entity_not_active",
         [("required", "not_active")], ["entity 'required' is not active"]),
        (["ghost", "optional"], "error", "entity_not_declared",
         [("ghost", "not_declared"), ("optional", "optional_absent")],
         ["entity 'ghost' is not declared"]),
        (["optional", "ghost"], "error", "entity_not_declared",
         [("optional", "optional_absent"), ("ghost", "not_declared")],
         ["entity 'ghost' is not declared"]),
        (["ghost", "required"], "error", "entity_not_declared",
         [("ghost", "not_declared"), ("required", "not_active")],
         ["entity 'ghost' is not declared", "entity 'required' is not active"]),
        (["required", "ghost"], "error", "entity_not_active",
         [("required", "not_active"), ("ghost", "not_declared")],
         ["entity 'required' is not active", "entity 'ghost' is not declared"]),
        (["present", "present"], "valid", None,
         [("present", "present"), ("present", "present")], []),
        (["optional", "optional"], "noop", "optional_entity_absent",
         [("optional", "optional_absent"), ("optional", "optional_absent")], []),
        (["ghost", "ghost"], "error", "entity_not_declared",
         [("ghost", "not_declared"), ("ghost", "not_declared")],
         ["entity 'ghost' is not declared", "entity 'ghost' is not declared"]),
    ])
def test_d2b_v2_module_validation_matrix(
        entities, expected_status, expected_reason, expected_entities,
        error_parts):
    compiled = _d2b_apply(_d2b_record(entities))

    record = compiled.exceptions[0]
    assert record["record_version"] == 2
    assert record["applied"] is True
    assert record["reason"] == "original proof"
    assert record["evidence"] == {
        "kind": "document", "id": "d2b", "date": "2027-01-02"}
    assert "used_by" not in record
    assert record["module_validation"] == {
        "status": expected_status,
        "reason": expected_reason,
        "entities": [
            {"key": key, "status": status}
            for key, status in expected_entities
        ],
    }
    assert len(compiled.errors) == len(error_parts)
    for error, part in zip(compiled.errors, error_parts):
        assert part in error


@pytest.mark.parametrize("entities", [None, [], ["present", 123]])
def test_d2b_v2_invalid_entities_have_structured_error(entities):
    compiled = _d2b_apply(_d2b_record(entities))

    record = compiled.exceptions[0]
    assert record["applied"] is True
    assert record["reason"] == "original proof"
    assert record["module_validation"] == {
        "status": "error", "reason": "invalid_entities", "entities": []}
    assert "used_by" not in record
    assert compiled.errors == [
        "exception activate 'test.module': entities are required"]


def test_d2b_v2_missing_module_has_structured_error():
    compiled = _d2b_apply(_d2b_record(["present"]), declared=False)

    record = compiled.exceptions[0]
    assert record["applied"] is True
    assert record["reason"] == "original proof"
    assert record["module_validation"] == {
        "status": "error", "reason": "module_not_declared", "entities": []}
    assert "used_by" not in record
    assert compiled.errors == [
        "exception activate: module 'test.module' is not declared"]


@pytest.mark.parametrize("entities", [["present"], ["optional"]])
def test_d2b_v2_inactive_module_is_error_even_for_optional(entities):
    compiled = _d2b_apply(_d2b_record(entities), inactive=True)

    record = compiled.exceptions[0]
    assert record["applied"] is True
    assert record["reason"] == "original proof"
    assert record["module_validation"]["status"] == "error"
    assert record["module_validation"]["reason"] == "entity_not_active"
    assert record["module_validation"]["entities"] == [
        {"key": entities[0], "status": "not_active"}]
    assert len(compiled.errors) == 1
    assert "is not active" in compiled.errors[0]


@pytest.mark.parametrize(
    "activate", ["meross.cap.missing", "test.cap.registered", None])
def test_d2b_v2_skips_remove_preexisting_fields_only_on_copy(activate):
    from custom_components.meross_local_cloud.profiles.capabilities import (
        CapabilityDefinition, CapabilityRegistry)

    old_validation = {
        "status": "valid", "reason": None,
        "entities": [{"key": "old", "status": "present"}],
    }
    record = _d2b_record(
        ["ghost"], activate=activate, used_by=["old"],
        module_validation=old_validation)
    capabilities = CapabilityRegistry([
        CapabilityDefinition(name="test.cap.registered", version="1")])

    compiled = _d2b_apply(record, capabilities=capabilities)

    result = compiled.exceptions[0]
    assert compiled.errors == []
    assert result["applied"] is True
    assert result["reason"] == "original proof"
    assert "used_by" not in result
    assert "module_validation" not in result
    assert record["used_by"] == ["old"]
    assert record["module_validation"] is old_validation


def test_d2b_v2_firmware_false_skips_validation_and_removes_fields():
    old_validation = {"status": "valid", "reason": None, "entities": []}
    record = _d2b_record(
        ["ghost"], applied=False, used_by=["old"],
        module_validation=old_validation)

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert compiled.errors == []
    assert result["applied"] is False
    assert result["reason"] == "original proof"
    assert "used_by" not in result
    assert "module_validation" not in result
    assert record["used_by"] == ["old"]
    assert record["module_validation"] is old_validation


def test_d2b_v2_preexisting_validation_is_replaced_after_eligible_error():
    old_validation = {
        "status": "valid", "reason": None,
        "entities": [{"key": "old", "status": "present"}],
    }
    record = _d2b_record(
        ["ghost"], used_by=["old"], module_validation=old_validation)

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert "used_by" not in result
    assert result["module_validation"] == {
        "status": "error",
        "reason": "entity_not_declared",
        "entities": [{"key": "ghost", "status": "not_declared"}],
    }
    assert result["module_validation"] is not old_validation
    assert record["used_by"] == ["old"]
    assert record["module_validation"] is old_validation


@pytest.mark.parametrize("action", ["observe", "ignore"])
def test_d2b_v2_namespace_uses_same_module_validation(action):
    compiled = _d2b_apply(_d2b_record(
        ["ghost"], kind="namespace", action=action))

    record = compiled.exceptions[0]
    assert record["kind"] == "namespace"
    assert record["action"] == action
    assert record["module_validation"]["status"] == "error"
    assert record["module_validation"]["reason"] == "entity_not_declared"


def test_d2b_v2_helper_detaches_source_and_result_bidirectionally():
    original = _d2b_record(["present"])
    before = deepcopy(original)

    compiled = _d2b_apply(original)
    result = compiled.exceptions[0]

    assert original == before
    assert result is not original
    assert result["evidence"] is not original["evidence"]
    assert result["entities"] is not original["entities"]

    result["evidence"]["id"] = "result-change"
    result["entities"].append("result-change")
    result["module_validation"]["entities"][0]["key"] = "result-change"
    assert original == before

    original["evidence"]["id"] = "source-change"
    original["entities"].append("source-change")
    assert result["evidence"]["id"] == "result-change"
    assert result["entities"] == ["present", "result-change"]
    assert result["module_validation"]["entities"][0]["key"] == "result-change"


@pytest.mark.parametrize("explicit_v1", [False, True])
def test_d2b_legacy_missing_or_exact_v1_keeps_historical_contract(explicit_v1):
    record = _d2b_record(["ghost"])
    if explicit_v1:
        record["record_version"] = 1
    else:
        record.pop("record_version")

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert result["applied"] is False
    assert result["reason"] == "entity not declared"
    assert result["used_by"] == ["test.module"]
    assert "module_validation" not in result
    assert compiled.errors == [
        "exception activate 'test.module': entity 'ghost' is not declared"]


def test_d2b_legacy_optional_absence_can_mask_error_and_keeps_aliasing():
    original = _d2b_record(["ghost", "optional"])
    original.pop("record_version")

    compiled = _d2b_apply(original)
    result = compiled.exceptions[0]

    assert result["applied"] is False
    assert result["reason"] == "optional entity absent"
    assert result["used_by"] == ["test.module"]
    assert "module_validation" not in result
    assert len(compiled.errors) == 1
    assert "entity 'ghost' is not declared" in compiled.errors[0]
    assert result["evidence"] is original["evidence"]
    assert result["entities"] is original["entities"]


@pytest.mark.parametrize("version", [None, True, False, 2.0, "2", 0, 3])
def test_d2b_unknown_eligible_version_fails_closed_and_preserves_fields(version):
    old_validation = {
        "status": "valid", "reason": None,
        "entities": [{"key": "old", "status": "present"}],
    }
    record = _d2b_record(
        ["present"], record_version=version, used_by=["old"],
        module_validation=old_validation)

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert compiled.errors == [
        "exception activate 'test.module': unsupported record_version"]
    assert result["applied"] is True
    assert result["reason"] == "original proof"
    assert result["record_version"] == version
    assert type(result["record_version"]) is type(version)
    assert result["used_by"] == ["old"]
    assert result["module_validation"] is old_validation


@pytest.mark.parametrize("version", [None, True, False, 2.0, "2", 0, 3])
def test_d2b_unknown_skipped_version_has_no_error_and_preserves_fields(version):
    old_validation = {"status": "valid", "reason": None, "entities": []}
    record = _d2b_record(
        ["present"], activate="meross.cap.missing", record_version=version,
        used_by=["old"], module_validation=old_validation)

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert compiled.errors == []
    assert result["used_by"] == ["old"]
    assert result["module_validation"] is old_validation


def test_d2b_manual_v2_missing_applied_defaults_true_without_synthesizing():
    record = _d2b_record(["present"])
    record.pop("applied")

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert "applied" not in result
    assert result["module_validation"] == {
        "status": "valid",
        "reason": None,
        "entities": [{"key": "present", "status": "present"}],
    }

    skipped = _d2b_record(["present"], activate=None)
    skipped.pop("applied")
    skipped_compiled = _d2b_apply(skipped)
    assert "applied" not in skipped_compiled.exceptions[0]
    assert "module_validation" not in skipped_compiled.exceptions[0]


@pytest.mark.parametrize("value", [False, 0, "", None, [], {}])
def test_d2b_manual_v2_falsy_applied_skips_and_preserves_root_value(value):
    old_validation = {"status": "valid", "reason": None, "entities": []}
    record = _d2b_record(
        ["present"], applied=value, used_by=["old"],
        module_validation=old_validation)

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert compiled.errors == []
    assert result["applied"] == value
    assert type(result["applied"]) is type(value)
    assert "used_by" not in result
    assert "module_validation" not in result
    assert record["used_by"] == ["old"]
    assert record["module_validation"] is old_validation


@pytest.mark.parametrize("value", [1, "false", [1], {"x": 1}])
def test_d2b_manual_v2_truthy_non_bool_applied_preserves_root_value(value):
    record = _d2b_record(["present"], applied=value)

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert result["applied"] == value
    assert type(result["applied"]) is type(value)
    assert result["module_validation"]["status"] == "valid"
    assert "used_by" not in result


@pytest.mark.parametrize("value", [1, "false", [1], {"x": 1}])
def test_d2b_manual_v2_truthy_non_bool_can_skip_on_activate_guard(value):
    record = _d2b_record(["present"], activate=None, applied=value)

    compiled = _d2b_apply(record)

    result = compiled.exceptions[0]
    assert compiled.errors == []
    assert result["applied"] == value
    assert type(result["applied"]) is type(value)
    assert "module_validation" not in result


class _D2BExplodingCopy:
    def __deepcopy__(self, memo):
        raise RuntimeError("d2b copy failure")


def test_d2b_deepcopy_failure_precedes_all_helper_side_effects():
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        _apply_module_activations)
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        EntityModuleRegistry)
    from custom_components.meross_local_cloud.profiles.models import (
        CompiledProfile)

    first = _d2b_record(["ghost"])
    second = _d2b_record(["present"], evidence=_D2BExplodingCopy())
    compiled = CompiledProfile(
        profile_id="test.d2b.copy", version="1", schema_version=4,
        entities={"present": object()}, exceptions=(first, second))
    original_tuple = compiled.exceptions
    original_errors = list(compiled.errors)

    with pytest.raises(RuntimeError, match="d2b copy failure"):
        _apply_module_activations(
            {"modules": [{"name": "test.module", "version": "1"}]},
            EntityModuleRegistry([_d2b_module()]), compiled)

    assert compiled.errors == original_errors
    assert compiled.exceptions is original_tuple
    assert first["reason"] == "original proof"
    assert first["applied"] is True


def test_d2b_exception_factory_detaches_without_late_helper():
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        _exception_record)

    entry = {
        "firmware": ">=7.0",
        "evidence": {"nested": {"items": [1, {"value": 2}]}},
        "activate": "test.module",
        "entities": ["present", {"nested": [3]}],
        "reason": "factory proof",
        "used_by": ["must.not.leak"],
        "module_validation": {"status": "valid"},
    }

    record = _exception_record(
        "ability", "Appliance.A", "add", entry, True)

    assert set(record) == {
        "kind", "target", "action", "firmware", "evidence", "activate",
        "entities", "reason", "applied", "record_version",
    }
    assert record["record_version"] == 2
    assert record["applied"] is True
    assert "used_by" not in record
    assert "module_validation" not in record

    record["evidence"]["nested"]["items"][1]["value"] = 99
    record["entities"].append("new")
    assert entry["evidence"]["nested"]["items"][1]["value"] == 2
    assert entry["entities"] == ["present", {"nested": [3]}]

    entry["evidence"]["nested"]["items"].append("input")
    entry["entities"][0] = "changed"
    assert record["evidence"]["nested"]["items"] == [1, {"value": 99}]
    assert record["entities"] == ["present", {"nested": [3]}, "new"]


def test_d2b_exception_factory_propagates_deepcopy_failure():
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        _exception_record)

    entry = {"evidence": _D2BExplodingCopy()}
    with pytest.raises(RuntimeError, match="d2b copy failure"):
        _exception_record("ability", "Appliance.A", "add", entry, True)


def test_d2b_full_compile_emits_v2_for_all_four_exception_actions():
    compiled = _compile_exception_document(
        {
            "abilities": {
                "add": [{
                    "ability": "Appliance.Add", "firmware": ">=7.0",
                    "evidence": {"source": "add"}, "reason": "add proof",
                }],
                "ignore": [{
                    "ability": "Appliance.Ignore", "firmware": ">=7.0",
                    "reason": "ignore proof",
                }],
            },
            "namespaces": {
                "observe": [{
                    "namespace": "test.observed", "firmware": ">=7.0",
                    "reason": "observe proof",
                }],
                "ignore": [{
                    "namespace": "test.ignored", "firmware": ">=7.0",
                    "reason": "namespace ignore proof",
                }],
            },
        },
        abilities=("Appliance.Ignore",), firmware="7.7.0")

    assert compiled.errors == []
    assert [(item["kind"], item["action"]) for item in compiled.exceptions] == [
        ("ability", "add"), ("ability", "ignore"),
        ("namespace", "observe"), ("namespace", "ignore"),
    ]
    for record in compiled.exceptions:
        assert set(record) == {
            "kind", "target", "action", "firmware", "evidence", "activate",
            "entities", "reason", "applied", "record_version",
        }
        assert record["record_version"] == 2
        assert record["applied"] is True
        assert "used_by" not in record
        assert "module_validation" not in record
    assert compiled.exceptions[0]["evidence"] == {"source": "add"}
    assert compiled.exceptions[0]["reason"] == "add proof"


def _d2b_full_module_compile(exceptions, *, firmware="7.7.0"):
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityTemplate, FieldBinding)

    capability = _optional_capability("test.cap", "Appliance.Present")
    module = EntityModuleDefinition(
        name="test.module", version="1", min_engine=">=3.0",
        entities=tuple(
            EntityTemplate(
                key=key, platform=platform, optional=optional,
                state=(FieldBinding("group", "value", "value"),))
            for key, platform, optional in (
                ("present", "switch", False),
                ("optional", "sensor", True),
                ("required", "sensor", False))
        ),
        composes=(CapabilityGroup(
            "group", (CapabilityCandidate("test.cap", "^1", 10),)),),
        options_schema={"type": "object", "additionalProperties": True},
    )
    return _compile_custom(
        [module], [capability],
        abilities=("Appliance.Present", "Appliance.Ignore"),
        entities=[
            {"key": "present", "platform": "switch", "channel": 0},
            {"key": "optional", "platform": "sensor", "channel": 0},
            {"key": "required", "platform": "sensor", "channel": 0},
        ],
        exceptions=exceptions, firmware=firmware)


@pytest.mark.parametrize(
    ("spec", "firmware", "applied", "expected_errors"),
    [
        (">=7.0", "7.7.0", True, [
            "exception activate 'test.module': entity 'ghost' is not declared"]),
        (">=8.0", "7.7.0", False, []),
        ("garbage", "7.7.0", False, [
            "exceptions.abilities.add[0].firmware: invalid firmware constraint"]),
        (">=7.0", None, False, []),
        (">=7.0", "malformed", False, []),
    ],
)
def test_d2b_full_compile_firmware_and_late_validation_boundary(
        spec, firmware, applied, expected_errors):
    compiled = _d2b_full_module_compile(
        {"abilities": {"add": [{
            "ability": "Appliance.Add", "firmware": spec,
            "activate": "test.module", "entities": ["ghost"],
            "reason": "firmware boundary",
        }]}}, firmware=firmware)

    record = compiled.exceptions[0]
    assert record["record_version"] == 2
    assert record["applied"] is applied
    assert record["reason"] == "firmware boundary"
    assert "used_by" not in record
    assert compiled.errors == expected_errors
    if applied:
        assert record["module_validation"] == {
            "status": "error", "reason": "entity_not_declared",
            "entities": [{"key": "ghost", "status": "not_declared"}],
        }
    else:
        assert "module_validation" not in record


def test_d2b_full_compile_matched_module_record_has_structured_validation():
    compiled = _d2b_full_module_compile(
        {"abilities": {"add": [{
            "ability": "Appliance.Add", "activate": "test.module",
            "entities": ["present", "optional"], "reason": "matched",
        }]}}, firmware="7.7.0")

    assert compiled.errors == []
    record = compiled.exceptions[0]
    assert record["applied"] is True
    assert record["reason"] == "matched"
    assert record["module_validation"] == {
        "status": "valid", "reason": None,
        "entities": [
            {"key": "present", "status": "present"},
            {"key": "optional", "status": "present"},
        ],
    }
    assert "used_by" not in record


def test_d2b_malformed_target_has_no_record_and_null_provenance():
    compiled = _compile_exception_document(
        {"abilities": {"add": [
            {"firmware": ">=7.0", "reason": "missing target"},
            {"ability": 123, "firmware": ">=7.0"},
            {"ability": "Appliance.Valid", "firmware": ">=7.0"},
        ]}}, firmware="7.7.0")

    assert len(compiled.exceptions) == 1
    record = compiled.exceptions[0]
    assert record["target"] == "Appliance.Valid"
    assert record["firmware"] == ">=7.0"
    assert record["evidence"] is None
    assert record["activate"] is None
    assert record["entities"] is None
    assert record["reason"] is None
    assert record["record_version"] == 2
    assert compiled.errors == [
        "exceptions.abilities.add: ability is required",
        "exceptions.abilities.add: ability is required",
    ]

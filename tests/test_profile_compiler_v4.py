"""Tests for the schema 4 pilot compiler."""
from __future__ import annotations

from copy import deepcopy

import pytest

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


def _optional_capability(name, ability=None, priority=10):
    from custom_components.meross_local_cloud.profiles.capabilities import (
        CapabilityDefinition)
    return CapabilityDefinition(
        name=name, version="1.0.0", priority=priority,
        requires_abilities=(ability,) if ability else (),
        fields={"value": {"type": "number"}},
        state={"namespace": "test.ns", "fields": {"value": "value"}},
        options_schema={"type": "object", "additionalProperties": True},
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
                    module_entries=None, exceptions=None):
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
    assert compiled.exceptions[0]["reason"] == "entity not active"
    assert compiled.exceptions[0]["applied"] is False
    assert compiled.exceptions[0]["reason"] != "optional entity absent"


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

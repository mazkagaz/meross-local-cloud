"""Schema 3 / schema 4 parity for the M3 family fixtures."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import yaml

from custom_components.meross_local_cloud.common import calculate_id
from custom_components.meross_local_cloud.profiles import ProfileMeta, compile_profile

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "profiles"
UUID = "00000000-0000-0000-0000-000000000001"

CASES = (
    ("msl610.yaml", "msl610_v4.yaml",
     ["Appliance.Control.Light", "Appliance.Control.ToggleX"]),
    ("mrs100.yaml", "mrs100_v4.yaml",
     ["Appliance.RollerShutter.State", "Appliance.Control.Light"]),
    ("mts200.yaml", "mts200_v4.yaml",
     ["Appliance.Control.Thermostat.Mode"]),
    ("mts300.yaml", "mts300_v4.yaml",
     ["Appliance.Control.Thermostat.Mode"]),
    ("garage.yaml", "garage_v4.yaml", ["Appliance.GarageDoor.State"]),
    ("msh300.yaml", "msh300_v4.yaml", ["Appliance.System.Online"]),
)


def _compile(filename, abilities):
    data = yaml.safe_load((FIXTURES / filename).read_text(encoding="utf-8"))
    meta = ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None,
        requires_engine=data["profile"].get("requires_engine"), data=data)
    return compile_profile(meta, abilities)


def _unique_ids(compiled):
    return {
        key: calculate_id(entity.platform, UUID, entity.channel or 0,
                          list(entity.legacy_classifiers))
        for key, entity in compiled.entities.items()
    }


def _subdevices(compiled):
    return [
        (template.name, template.match, _entities(template))
        for template in compiled.subdevices
    ]


def _entities(container):
    result = {}
    entities = getattr(container, "entities", container)
    for key, entity in entities.items():
        item = asdict(entity)
        for field in ("capabilities", "requires"):
            item.pop(field, None)
        result[key] = item
    return result


def test_m3_family_parity():
    for v3_name, v4_name, abilities in CASES:
        v3 = _compile(v3_name, abilities)
        v4 = _compile(v4_name, abilities)
        assert v4.errors == []
        assert _entities(v3) == _entities(v4), v4_name
        assert _unique_ids(v3) == _unique_ids(v4), v4_name
        assert _subdevices(v3) == _subdevices(v4), v4_name


def test_m3_family_uses_frozen_internal_identities():
    for v3_name, v4_name, abilities in CASES:
        v3 = _compile(v3_name, abilities)
        v4 = _compile(v4_name, abilities)
        assert {
            key: entity.uid for key, entity in v3.entities.items()
        } == {
            key: entity.uid for key, entity in v4.entities.items()
        }, v4_name
        for entity in v4.entities.values():
            assert entity.uid.startswith(f"{entity.platform}:{entity.key}")
            assert "meross." not in entity.uid


def test_m3_family_accepts_valid_module_options():
    for v3_name, v4_name, abilities in CASES:
        v4 = _compile(v4_name, abilities)
        assert not any("options" in error for error in v4.errors), v4_name


def test_m3_builder_entities_have_plans():
    for v3_name, v4_name, abilities in CASES:
        v4 = _compile(v4_name, abilities)
        assert v4.errors == [], v4_name
        assert v4.entities
        assert set(v4.entities) <= set(v4.plans)


def test_m3_family_satisfies_module_min_engine():
    for v3_name, v4_name, abilities in CASES:
        v4 = _compile(v4_name, abilities)
        assert not any("min_engine" in error for error in v4.errors), v4_name


def test_m3_family_has_no_exception_errors():
    for v3_name, v4_name, abilities in CASES:
        v4 = _compile(v4_name, abilities)
        assert not any("exception" in error for error in v4.errors), v4_name


def test_namespace_observe_is_registered():
    data = {
        "schema_version": 4,
        "profile": {"id": "test.nsobs", "version": "1",
                    "requires_engine": ">=3.3"},
        "match": {"type": ["test"]},
        "entities": [],
        "modules": [],
        "exceptions": {"namespaces": {"observe": [{
            "namespace": "Appliance.Hub.Bind",
            "reason": "PUSHed but not advertised",
            "evidence": {"kind": "test", "id": "x", "date": "2026-12-13"},
        }]}},
    }
    compiled = compile_profile(ProfileMeta(
        id="test.nsobs", version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data), [])
    assert compiled.errors == []
    assert "Appliance.Hub.Bind" in compiled.namespaces


def test_module_quirk_invocation_is_applied():
    from custom_components.meross_local_cloud.profiles import (
        CapabilityRegistry, ProfileMeta)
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


def test_exception_firmware_is_enforced():
    from custom_components.meross_local_cloud.profiles import ProfileMeta
    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile)
    data = {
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
    }
    profile = ProfileMeta(id="test.firmware", version="1", source="test",
                          digest=None, requires_engine=">=3.3", data=data)
    matched = compile_profile(profile, [], firmware="7.7.0")
    unknown = compile_profile(profile, [], firmware=None)
    assert "switch" in matched.entities
    assert "switch" not in unknown.entities
    assert matched.exceptions[0]["applied"] is True
    assert unknown.exceptions[0]["applied"] is False


def test_module_activation_records_provenance():
    from custom_components.meross_local_cloud.profiles import (
        CapabilityRegistry, ProfileMeta)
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
    record = compiled.exceptions[0]
    assert record["record_version"] == 2
    assert record["applied"] is True
    assert record["reason"] == "test"
    assert record["evidence"] == {
        "kind": "test", "id": "x", "date": "2026-12-13"}
    assert record["module_validation"] == {
        "status": "valid",
        "reason": None,
        "entities": [{"key": "switch", "status": "present"}],
    }
    assert "used_by" not in record


def test_capability_consumes_must_exist():
    from custom_components.meross_local_cloud.profiles.capabilities import (
        CapabilityDefinition, CapabilityRegistry)
    from custom_components.meross_local_cloud.profiles.compiler_v4 import (
        compile_profile_v4)
    from custom_components.meross_local_cloud.profiles.entity_modules import (
        CapabilityCandidate, CapabilityGroup, EntityModuleDefinition,
        EntityModuleRegistry, EntityTemplate, FieldBinding)
    capability = CapabilityDefinition(
        name="test.cap.a", version="1", priority=10,
        consumes_namespaces=("Missing.Namespace",),
        fields={"value": {"type": "number"}},
        state={"namespace": "Missing.Namespace",
               "fields": {"value": "value"}})
    module = EntityModuleDefinition(
        name="test.module", version="1", min_engine=">=3.0",
        entities=(EntityTemplate(key="switch", platform="switch",
                                 state=(FieldBinding("group", "value", "value"),)),),
        composes=(CapabilityGroup("group", (CapabilityCandidate(
            "test.cap.a", "^1", 10),)),))
    data = {
        "schema_version": 4,
        "profile": {"id": "test", "version": "1",
                    "requires_engine": ">=3.3"},
        "match": {"type": ["test"]},
        "payloads": {},
        "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
        "modules": [{"name": "test.module", "version": "1", "options": {}}],
    }
    compiled = compile_profile_v4(
        ProfileMeta(id="test", version="1", source="test", digest=None,
                    requires_engine=">=3.3", data=data), None,
        capabilities=CapabilityRegistry([capability]),
        entity_modules=EntityModuleRegistry([module]))
    assert any("consumes unknown namespace" in error
               for error in compiled.errors)


def test_effective_abilities_are_stored_after_exceptions():
    from custom_components.meross_local_cloud.profiles import ProfileMeta
    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile)
    data = {
        "schema_version": 4,
        "profile": {"id": "test.effective", "version": "1",
                    "requires_engine": ">=3.3"},
        "match": {"type": ["mss310"]},
        "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
        "modules": [{"name": "meross.toggle", "version": "2",
                     "options": {"entity": "switch"}}],
        "exceptions": {"abilities": {"add": [{
            "ability": "Appliance.Control.ElectricityX",
            "reason": "fixture",
            "evidence": {"kind": "test", "id": "x", "date": "2026-12-13"},
            "firmware": ">=7.6.20 <8.0",
        }]}},
    }
    profile = ProfileMeta(id="test.effective", version="1", source="test",
                          digest=None, requires_engine=">=3.3", data=data)

    matched = compile_profile(
        profile, ["Appliance.Control.ToggleX"], firmware="7.7.0")
    assert matched.abilities == ("Appliance.Control.ToggleX",)
    assert matched.effective_abilities == (
        "Appliance.Control.ElectricityX", "Appliance.Control.ToggleX")
    assert matched.abilities_unknown is False

    # Firmware non matché : exception non appliquée, effectif = brut.
    unknown = compile_profile(
        profile, ["Appliance.Control.ToggleX"], firmware=None)
    assert unknown.abilities == ("Appliance.Control.ToggleX",)
    assert unknown.effective_abilities == ("Appliance.Control.ToggleX",)
    assert unknown.abilities_unknown is False


def test_m3_real_family_is_unchanged_by_unmatched_exception_firmware():
    data = yaml.safe_load((FIXTURES / "msl610_v4.yaml").read_text(
        encoding="utf-8"))
    abilities = ["Appliance.Control.Light", "Appliance.Control.ToggleX"]

    def compile_with(current_data, firmware):
        return compile_profile(
            ProfileMeta(
                id=current_data["profile"]["id"],
                version=current_data["profile"].get("version"),
                source="test", digest=None,
                requires_engine=current_data["profile"].get("requires_engine"),
                data=current_data),
            abilities, firmware=firmware)

    baseline = compile_with(deepcopy(data), "8.1.0")
    data["exceptions"] = {"abilities": {"add": [{
        "ability": "Appliance.Control.DummyX",
        "firmware": ">=7.6.20 <8.0",
    }]}}
    unmatched = compile_with(deepcopy(data), "8.1.0")
    matched = compile_with(deepcopy(data), "7.7.0")

    assert baseline.errors == []
    assert unmatched.errors == []
    assert matched.errors == []
    assert unmatched.exceptions[0]["applied"] is False
    assert matched.exceptions[0]["applied"] is True
    assert unmatched.effective_abilities == baseline.effective_abilities
    assert _entities(unmatched) == _entities(baseline)
    assert _unique_ids(unmatched) == _unique_ids(baseline)
    assert "Appliance.Control.DummyX" not in unmatched.effective_abilities
    assert "Appliance.Control.DummyX" in matched.effective_abilities


def test_unmatched_ability_activate_record_does_not_activate_energy():
    data = yaml.safe_load((FIXTURES / "mss310_v4s.yaml").read_text(
        encoding="utf-8"))
    data["profile"]["requires_engine"] = ">=3.4.0"
    data["modules"][1]["optional"] = True
    data["exceptions"] = {"abilities": {"add": [{
        "ability": "Appliance.Control.Electricity",
        "activate": "meross.cap.energy.electricity",
        "firmware": ">=7.6.20 <8.0",
    }]}}

    def compile_with(firmware):
        current = deepcopy(data)
        return compile_profile(
            ProfileMeta(
                id=current["profile"]["id"],
                version=current["profile"].get("version"),
                source="test", digest=None,
                requires_engine=current["profile"]["requires_engine"],
                data=current),
            ["Appliance.Control.ToggleX"], firmware=firmware)

    unmatched = compile_with("8.1.0")
    matched = compile_with("7.7.0")

    assert unmatched.errors == []
    assert unmatched.exceptions[0]["applied"] is False
    assert "meross.energy@3" not in unmatched.modules
    assert unmatched.energy is None
    assert "energy_total" not in unmatched.entities

    assert matched.errors == []
    assert matched.exceptions[0]["applied"] is True
    assert "meross.energy@3" in matched.modules
    assert matched.energy is not None
    assert "energy_total" in matched.entities

"""Functional harness check for the schema 4 pilot compiler."""
import hashlib
import json

from custom_components.meross_local_cloud.profiles import (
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

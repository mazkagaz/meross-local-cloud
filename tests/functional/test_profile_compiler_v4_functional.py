"""Functional harness check for the schema 4 pilot compiler."""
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

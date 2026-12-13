"""Tests for the schema 4 pilot compiler."""
from __future__ import annotations

from copy import deepcopy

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

"""Tests for the schema 4 toggle entity module."""
from __future__ import annotations

from custom_components.meross_local_cloud.profiles.toggle import TOGGLE_MODULE


def test_toggle_module_contract():
    assert TOGGLE_MODULE.name == "meross.toggle"
    assert TOGGLE_MODULE.version == "2"
    assert TOGGLE_MODULE.composes[0].group == "onoff"


def test_toggle_module_maps_onoff_field():
    entity = TOGGLE_MODULE.entities[0]
    assert entity.key == "switch"
    assert entity.field == "onoff"
    assert entity.state_key == "onoff"


def test_toggle_v3_uses_the_v2_togglex_capability():
    from custom_components.meross_local_cloud.profiles.toggle import (
        TOGGLE_MODULE_V3,
    )

    assert TOGGLE_MODULE_V3.version == "3"
    assert TOGGLE_MODULE_V3.min_engine == ">=3.3"
    group = TOGGLE_MODULE_V3.composes[0]
    assert group.candidates[0].range == "^2"
    assert TOGGLE_MODULE_V3.entities[0].commands


def test_toggle_v3_exposes_capability_metadata():
    import yaml
    from pathlib import Path
    from custom_components.meross_local_cloud.profiles import (
        ProfileMeta, compile_profile,
    )

    path = Path(__file__).parent / "fixtures" / "profiles" / "mss110_v4s.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    compiled = compile_profile(ProfileMeta(
        id=data["profile"]["id"], version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data),
        ["Appliance.Control.ToggleX"])
    assert compiled.errors == []
    assert compiled.entities["switch"].capabilities == {
        "onoff": {"type": "integer", "values": [0, 1]}}

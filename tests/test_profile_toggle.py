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

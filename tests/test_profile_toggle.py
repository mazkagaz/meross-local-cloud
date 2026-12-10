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

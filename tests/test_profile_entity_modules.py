"""Tests for schema 4 entity module definitions."""
from __future__ import annotations

from custom_components.meross_local_cloud.profiles import (
    DEFAULT_ENTITY_MODULES,
    EntityModuleRegistry,
)
from custom_components.meross_local_cloud.profiles.entity_modules import (
    EntityModuleContractError,
)
from custom_components.meross_local_cloud.profiles.toggle import TOGGLE_MODULE


def test_default_entity_modules_contain_toggle_and_energy():
    assert DEFAULT_ENTITY_MODULES.get("meross.toggle", "2") is TOGGLE_MODULE
    assert DEFAULT_ENTITY_MODULES.get("meross.energy", "2") is not None


def test_entity_module_manifest():
    manifest = TOGGLE_MODULE.manifest()

    assert manifest["name"] == "meross.toggle"
    assert manifest["provides"]["entities"][0]["key"] == "switch"
    assert manifest["composes"][0]["candidates"][0]["name"] == (
        "meross.cap.onoff.togglex")


def test_entity_module_registry_rejects_duplicate():
    registry = EntityModuleRegistry([TOGGLE_MODULE])

    try:
        registry.add(TOGGLE_MODULE)
    except EntityModuleContractError:
        pass
    else:
        raise AssertionError("duplicate module accepted")

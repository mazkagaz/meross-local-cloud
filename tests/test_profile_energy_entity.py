"""Tests for the schema 4 energy entity module manifest."""
from __future__ import annotations

from custom_components.meross_local_cloud.profiles.energy_entity import (
    ENERGY_ENTITY_MODULE,
)


def test_energy_entity_module_manifest():
    manifest = ENERGY_ENTITY_MODULE.manifest()

    assert manifest["name"] == "meross.energy"
    assert manifest["version"] == "2"
    assert manifest["provides"]["entities"][:3] == [
        {"key": "power", "platform": "sensor", "field": "power",
         "defaults": {"name": "Power", "device_class": "power", "unit": "W"}},
        {"key": "voltage", "platform": "sensor", "field": "voltage",
         "defaults": {"name": "Voltage", "device_class": "voltage", "unit": "V"}},
        {"key": "current", "platform": "sensor", "field": "current",
         "defaults": {"name": "Current", "device_class": "current", "unit": "A"}},
    ]
    assert manifest["composes"][0]["candidates"][0]["name"] == (
        "meross.cap.energy.electricityx")


def test_energy_v3_declares_optional_consumption():
    from custom_components.meross_local_cloud.profiles.energy_entity import (
        ENERGY_ENTITY_MODULE_V3,
    )

    assert ENERGY_ENTITY_MODULE_V3.version == "3"
    consumption = next(
        item for item in ENERGY_ENTITY_MODULE_V3.entities
        if item.key == "consumption")
    assert consumption.optional is True
    group = ENERGY_ENTITY_MODULE_V3.composes[0]
    assert group.candidates[0].range == "^2"

"""Tests for schema 4 energy entity compilation."""
from __future__ import annotations

from custom_components.meross_local_cloud.profiles import ProfileMeta, compile_profile


def _profile(entities, abilities=("Appliance.Control.ToggleX",
                                  "Appliance.Control.Electricity")):
    data = {
        "schema_version": 4,
        "profile": {
            "id": "meross.mss310",
            "version": "1",
            "requires_engine": ">=3.1",
        },
        "match": {"kind": "device", "type": ["mss310"]},
        "entities": entities,
        "modules": [
            {"name": "meross.toggle", "version": "2",
             "options": {"entity": "switch"}},
            {"name": "meross.energy", "version": "2",
             "options": {"source": "power"}},
        ],
    }
    return ProfileMeta(
        id="meross.mss310", version="1", source="test", digest=None,
        requires_engine=">=3.1", data=data), abilities


def _entities(with_consumption=True):
    items = [
        {"key": "switch", "platform": "switch", "channel": 0},
        {"key": "power", "platform": "sensor", "channel": 0,
         "device_class": "power", "unit": "W"},
        {"key": "voltage", "platform": "sensor", "channel": 0,
         "device_class": "voltage", "unit": "V"},
        {"key": "current", "platform": "sensor", "channel": 0,
         "device_class": "current", "unit": "A"},
    ]
    if with_consumption:
        items.append({
            "key": "consumption", "platform": "sensor", "channel": 0,
            "device_class": "energy", "unit": "kWh"})
    return items


def test_energy_module_compiles_entities():
    meta, abilities = _profile(_entities())
    compiled = compile_profile(meta, abilities)

    assert compiled.errors == []
    assert set(compiled.entities) == {
        "switch", "power", "voltage", "current", "consumption",
        "energy_total", "energy_today", "energy_hour"}
    assert compiled.entities["power"].state.fields["value"].path == (
        "electricity.power")
    assert compiled.entities["power"].state.fields["value"].scale == 0.001
    assert compiled.entities["voltage"].state.fields["value"].scale == 0.1
    assert compiled.energy is not None
    assert compiled.energy.source == "power"


def test_energy_module_skips_missing_consumption_identity():
    meta, abilities = _profile(_entities(False))
    compiled = compile_profile(meta, abilities)

    assert compiled.errors == []
    assert "consumption" not in compiled.entities
    assert {"energy_total", "energy_today", "energy_hour"} <= set(
        compiled.entities)
    assert compiled.energy is not None


def test_mss110_has_no_energy_entities():
    meta, abilities = _profile(
        [{"key": "switch", "platform": "switch", "channel": 0}],
        ("Appliance.Control.ToggleX",))
    meta.data["modules"] = [
        {"name": "meross.toggle", "version": "2",
         "options": {"entity": "switch"}}]
    compiled = compile_profile(meta, abilities)

    assert compiled.errors == []
    assert set(compiled.entities) == {"switch"}
    assert compiled.energy is None

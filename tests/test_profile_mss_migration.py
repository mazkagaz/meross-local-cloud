"""Schema 3 / schema 4 entity parity for MSS migrations."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import yaml

from custom_components.meross_local_cloud.common import calculate_id
from custom_components.meross_local_cloud.profiles import ProfileMeta, compile_profile
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "profiles"
UUID = "00000000-0000-0000-0000-000000000001"


def _compile(filename, abilities):
    data = yaml.safe_load((FIXTURES / filename).read_text(encoding="utf-8"))
    meta = ProfileMeta(
        id=data["profile"]["id"],
        version=data["profile"]["version"],
        source="test",
        digest=None,
        requires_engine=data["profile"].get("requires_engine"),
        data=data,
    )
    return compile_profile(meta, abilities)


def _normalized(compiled):
    result = {}
    for key, entity in compiled.entities.items():
        item = asdict(entity)
        for field in ("capabilities", "requires"):
            item.pop(field, None)
        result[key] = item
    return result


def _unique_ids(compiled):
    return {
        key: calculate_id(
            entity.platform, UUID, entity.channel or 0,
            list(entity.legacy_classifiers))
        for key, entity in compiled.entities.items()
    }


def _assert_parity(v3, v4):
    assert _normalized(v3) == _normalized(v4)
    assert _unique_ids(v3) == _unique_ids(v4)
    assert v3.energy == v4.energy


def test_mss310_schema3_schema4_parity():
    abilities = ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"]
    _assert_parity(
        _compile("mss310.yaml", abilities),
        _compile("mss310_v4.yaml", abilities),
    )


def test_mss305_schema3_schema4_parity():
    abilities = ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"]
    _assert_parity(
        _compile("mss305.yaml", abilities),
        _compile("mss305_v4.yaml", abilities),
    )


def test_mss110_schema3_schema4_parity_has_no_energy():
    abilities = ["Appliance.Control.ToggleX"]
    v3 = _compile("mss.yaml", abilities)
    v4 = _compile("mss110_v4.yaml", abilities)

    _assert_parity(v3, v4)
    assert set(v4.entities) == {"switch"}
    assert v4.energy is None


GENERIC_MSS_V4 = {
    "schema_version": 4,
    "profile": {
        "id": "meross.mss.v4s", "version": "test",
        "requires_engine": ">=3.4.0",
    },
    "match": {"kind": "device", "type": ["mss"]},
    "entities": [
        {"key": "switch", "platform": "switch", "channel": 0},
        {"key": "power", "platform": "sensor", "channel": 0,
         "legacy_classifiers": ["power", "W"]},
        {"key": "voltage", "platform": "sensor", "channel": 0,
         "legacy_classifiers": ["voltage", "V"]},
        {"key": "current", "platform": "sensor", "channel": 0,
         "legacy_classifiers": ["current", "A"]},
        {"key": "consumption", "platform": "sensor", "channel": 0,
         "legacy_classifiers": ["consumption", "kWh"]},
    ],
    "modules": [
        {
            "name": "meross.toggle", "version": "3",
            "options": {
                "entity": "switch",
                "capabilities": {
                    "onoff": {
                        "select": "meross.cap.onoff.togglex",
                        "options": {"payload_shape": "object"},
                    },
                },
            },
        },
        {
            "name": "meross.energy", "version": "3",
            "optional": True,
            "options": {
                "source": "power",
                "capabilities": {
                    "electricity": {
                        "select": "meross.cap.energy.electricity",
                    },
                },
            },
        },
    ],
}


def _generic_mss_v4(abilities):
    data = yaml.safe_load(yaml.safe_dump(GENERIC_MSS_V4))
    return compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"]["version"],
        source="test", digest=None,
        requires_engine=data["profile"]["requires_engine"], data=data,
    ), abilities)


def test_generic_mss_optional_energy_parity_and_runtime():
    abilities = ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"]
    v3 = _compile("mss.yaml", abilities)
    v4 = _generic_mss_v4(abilities)

    assert v4.errors == []
    assert set(v4.entities) == set(v3.entities)
    assert _unique_ids(v4) == _unique_ids(v3)
    for key, entity in v3.entities.items():
        other = v4.entities[key]
        assert (
            other.platform, other.name, other.device_class, other.unit,
            other.legacy_classifiers,
        ) == (
            entity.platform, entity.name, entity.device_class, entity.unit,
            entity.legacy_classifiers,
        )
    for command, spec in v3.entities["switch"].commands.items():
        assert v4.entities["switch"].commands[command].payload == spec.payload
    assert v4.energy == v3.energy
    # Écart connu et accepté, voir spec/décision 2026-12-19 : le bloc
    # d'énergie v4 conserve channel = canal de la source, tandis que le
    # behavior v1 de mss.yaml laisse channel=None.
    for key in ("energy_total", "energy_today", "energy_hour"):
        assert v3.entities[key].channel is None
        assert v4.entities[key].channel == 0

    without = _generic_mss_v4(["Appliance.Control.ToggleX"])
    v3_without = _compile("mss.yaml", ["Appliance.Control.ToggleX"])
    assert without.errors == []
    assert set(without.entities) == {"switch"}
    assert set(without.entities) == set(v3_without.entities)
    assert without.energy is None
    assert v3_without.energy is None

    runtime = DeviceRuntime("u1", v4)
    runtime.dispatch("Appliance.Control.Electricity", "PUSH", {
        "channel": 0,
        "electricity": {"power": 1000, "voltage": 2300, "current": 500},
    })
    assert "consumption" in runtime.entities
    assert "value" not in runtime.entities["consumption"].values
    assert "energy_total" in runtime.entities
    assert "energy_today" in runtime.entities
    assert "energy_hour" in runtime.entities

"""Schema 3 / schema 4 entity parity for MSS migrations."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import yaml

from custom_components.meross_local_cloud.common import calculate_id
from custom_components.meross_local_cloud.profiles import ProfileMeta, compile_profile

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
        for field in ("uid", "capabilities", "requires"):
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

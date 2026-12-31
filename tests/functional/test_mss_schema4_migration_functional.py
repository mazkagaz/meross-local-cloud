"""Frame-driven schema 3 / schema 4 migration parity for MSS devices."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import yaml

from device_simulator import MSS310Simulator
from helpers import start_adapter_with_bus
from mqtt_bus import InMemoryMqttBus

from custom_components.meross_local_cloud.common import calculate_id
from custom_components.meross_local_cloud.profiles import (
    ENGINE_VERSION,
    ProfileMeta,
    compile_profile,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "profiles"
UUID = "00000000-0000-0000-0000-000000000001"


class MSS305Simulator(MSS310Simulator):
    DEVICE_TYPE = "mss305"


class MSS110Simulator(MSS310Simulator):
    DEVICE_TYPE = "mss110"

    async def async_describe(self, device_uuid, *, timeout=None):
        descriptor = await super().async_describe(device_uuid, timeout=timeout)
        descriptor.ability.pop("Appliance.Control.Electricity", None)
        return descriptor


def _entry(name, requires=None):
    data = yaml.safe_load((FIXTURES / name).read_text(encoding="utf-8"))
    return {
        "id": data["profile"]["id"],
        "version": data["profile"]["version"],
        "requires_engine": requires,
        "hash": "functional",
        "profile": data,
    }


def _compile(name, abilities):
    data = yaml.safe_load((FIXTURES / name).read_text(encoding="utf-8"))
    meta = ProfileMeta(
        id=data["profile"]["id"], version=data["profile"]["version"],
        source="test", digest=None,
        requires_engine=data["profile"].get("requires_engine"), data=data)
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
        key: calculate_id(entity.platform, UUID, entity.channel or 0,
                          list(entity.legacy_classifiers))
        for key, entity in compiled.entities.items()
    }


async def _assert_migration(hass, simulator, v3_name, v4_name, v4_id, abilities):
    bus = InMemoryMqttBus()
    bus.add(simulator)
    catalog = {
        "schema_version": 1,
        "revision": "rev1",
        "engine": {"version": ENGINE_VERSION, "modules": []},
        "profiles": [
            _entry(v3_name),
            _entry(v4_name, requires=">=3.1"),
        ],
    }
    adapter = await start_adapter_with_bus(hass, bus, [], ["u1"], catalog)
    try:
        runtime = adapter.runtimes["u1"]
        assert runtime.profile.profile_id == v4_id
        assert "Appliance.Control.ToggleX" in runtime.profile.abilities
        v3 = _compile(v3_name, abilities)
        assert _normalized(v3) == _normalized(runtime.profile)
        assert _unique_ids(v3) == _unique_ids(runtime.profile)
        assert v3.energy == runtime.profile.energy
    finally:
        await adapter.async_stop()


async def test_mss310_schema3_schema4_parity(hass):
    await _assert_migration(
        hass, MSS310Simulator(), "mss310.yaml", "mss310_v4.yaml",
        "meross.mss310.v4",
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])


async def test_mss305_schema3_schema4_parity(hass):
    await _assert_migration(
        hass, MSS305Simulator(), "mss305.yaml", "mss305_v4.yaml",
        "meross.mss305.v4",
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])


async def test_mss110_schema3_schema4_parity_has_no_energy(hass):
    await _assert_migration(
        hass, MSS110Simulator(), "mss.yaml", "mss110_v4.yaml",
        "meross.mss110.v4", ["Appliance.Control.ToggleX"])

"""Functional check for a schema 4 profile through the broker adapter."""
from device_simulator import MSS310Simulator
from helpers import start_adapter_with_bus
from mqtt_bus import InMemoryMqttBus

from custom_components.meross_local_cloud.profiles import ENGINE_VERSION

PROFILE = {
    "schema_version": 4,
    "profile": {
        "id": "meross.schema4.pilot",
        "version": "1",
        "requires_engine": ">=3.0",
    },
    "match": {"kind": "device", "type": ["mss310"]},
    "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
    "modules": [{
        "name": "meross.toggle",
        "version": "2",
        "options": {"entity": "switch"},
    }],
}


async def test_schema4_pilot_runtime(hass):
    bus = InMemoryMqttBus()
    bus.add(MSS310Simulator())
    catalog = {
        "schema_version": 1,
        "revision": "rev1",
        "engine": {"version": ENGINE_VERSION, "modules": []},
        "profiles": [{
            "id": "meross.schema4.pilot",
            "version": "1",
            "requires_engine": ">=3.0",
            "hash": "functional",
            "profile": PROFILE,
        }],
    }
    adapter = await start_adapter_with_bus(hass, bus, [], ["u1"], catalog)
    try:
        runtime = adapter.runtimes["u1"]
        assert runtime.profile.profile_id == "meross.schema4.pilot"
        assert runtime.profile.entities["switch"].commands["turn_on"]
    finally:
        await adapter.async_stop()

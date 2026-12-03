"""PT-6: derived energy through the in-memory MQTT bus."""
import time

from device_simulator import MSS310Simulator
from helpers import start_adapter_with_bus, wait_for
from mqtt_bus import InMemoryMqttBus

ELECTRICITY = "Appliance.Control.Electricity"


async def test_energy_profile_accumulates_over_the_bus(hass):
    bus = InMemoryMqttBus()
    simulator = bus.add(MSS310Simulator())
    adapter = await start_adapter_with_bus(hass, bus, ["energy"], ["u1"])
    runtime = adapter.runtimes["u1"]
    try:
        assert await wait_for(
            lambda: runtime.energy_state.last_sample_at is not None)
        first_sample = runtime.energy_state.last_sample_at
        bus.publish(
            "u1", ELECTRICITY,
            {"channel": 0, "electricity": {"power": 1000}}, header={
                "timestamp": int(first_sample) + 3600,
                "timestampMs": 0,
            })
        assert await wait_for(
            lambda: runtime.entities["energy_total"].values.get(
                "value", 0) >= 0.5), (
            runtime.energy_state,
            runtime.entities["energy_total"].values,
            runtime.entities["power"].values)
        assert runtime.entities["energy_today"].values["value"] >= 0.5
        assert runtime.entities["energy_hour"].values["value"] >= 0.5
    finally:
        await adapter.async_stop()


async def test_energy_runtime_is_purged_on_device_forget(hass):
    bus = InMemoryMqttBus()
    bus.add(MSS310Simulator())
    adapter = await start_adapter_with_bus(hass, bus, ["energy"], ["u1"])
    try:
        assert "u1" in adapter.runtimes
        await adapter.async_forget_device("u1")
        assert "u1" not in adapter.runtimes
        assert "u1" not in adapter.schedulers
    finally:
        await adapter.async_stop()

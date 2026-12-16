"""Functional regression tests for the MXSH0 light command selection."""
from device_simulator import Msxh0Simulator
from helpers import entry, setup_entities, start_adapter_with_bus, wait_for
from mqtt_bus import InMemoryMqttBus


async def _mxsh0_light(hass, light_state):
    bus = InMemoryMqttBus()
    simulator = bus.add(Msxh0Simulator())
    simulator.light = dict(light_state)
    adapter = await start_adapter_with_bus(hass, bus, ["msxh0"], ["sx1"])
    component = await setup_entities(hass, adapter, "light", entry())
    return adapter, simulator, next(iter(component.entities))


async def test_msxh0_light_uses_capacity5_without_trailing_turn_on(hass):
    adapter, simulator, entity = await _mxsh0_light(hass, {
        "onoff": 0, "luminance": 40, "rgb": 0x102030})
    try:
        assert await wait_for(
            lambda: adapter.runtimes["sx1"].entities["light"].values.get(
                "brightness") == 40)
        await entity.async_turn_on(rgb_color=(0x11, 0x22, 0x33))
        requests = [
            request for request in simulator.requests
            if request[1] == simulator.LIGHT and request[2] == "SET"
        ]
        assert requests == [(
            "sx1", simulator.LIGHT, "SET", {
                "channel": 0,
                "light": {
                    "onoff": 1, "rgb": 0x112233,
                    "luminance": 40, "capacity": 5,
                },
            },
        )]
    finally:
        await adapter.async_stop()


async def test_msxh0_light_uses_capacity1_fallback_when_brightness_unknown(hass):
    adapter, simulator, entity = await _mxsh0_light(hass, {
        "onoff": 0, "rgb": 0x102030})
    try:
        assert await wait_for(
            lambda: adapter.runtimes["sx1"].entities["light"].values.get(
                "onoff") == 0)
        await entity.async_turn_on(rgb_color=(0xAA, 0xBB, 0xCC))
        requests = [
            request for request in simulator.requests
            if request[1] == simulator.LIGHT and request[2] == "SET"
        ]
        assert requests == [(
            "sx1", simulator.LIGHT, "SET", {
                "channel": 0,
                "light": {
                    "onoff": 1, "rgb": 0xAABBCC, "capacity": 1,
                },
            },
        )]
    finally:
        await adapter.async_stop()

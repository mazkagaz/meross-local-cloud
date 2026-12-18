"""F3.6/F3.10 — MSS310 and hub flows over the in-memory MQTT bus."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from device_simulator import (
    HubSimulator,
    MSS305Simulator,
    MSS310Simulator,
    MSS425FSimulator,
    MSS425Simulator,
)
from helpers import start_adapter_with_bus, wait_for
from mqtt_bus import InMemoryMqttBus

from custom_components.meross_local_cloud.broker_adapter import BrokerProfileAdapter

TOGGLE = "Appliance.Control.ToggleX"
ELECTRICITY = "Appliance.Control.Electricity"
MTS_MODE = "Appliance.Hub.Mts100.Mode"
MTS_TEMPERATURE = "Appliance.Hub.Mts100.Temperature"


async def test_mss310_over_the_bus(hass):
    bus = InMemoryMqttBus()
    simulator = bus.add(MSS310Simulator())
    adapter = await start_adapter_with_bus(hass, bus, ["mss310"], ["u1"])
    runtime = adapter.runtimes["u1"]
    try:
        assert await wait_for(lambda: bus.requests)
        assert {request[1] for request in bus.requests} == {ELECTRICITY}
        simulator.emit(TOGGLE, {"channel": 0, "togglex": [
            {"channel": 0, "onoff": 1}]})
        assert await wait_for(
            lambda: runtime.entities["switch"].values)
        assert runtime.entities["switch"].values["onoff"] == 1

        await adapter.async_send("u1", TOGGLE, "SET", {
            "togglex": {"channel": 0, "onoff": 0}})
        assert simulator.onoff == 0
        simulator.emit(TOGGLE, {"channel": 0, "togglex": [
            {"channel": 0, "onoff": 0}]})
        assert await wait_for(
            lambda: runtime.entities["switch"].values.get("onoff") == 0)

        simulator.power = 99
        simulator.emit(ELECTRICITY, {
            "channel": 0,
            "electricity": {"power": 99, "voltage": 2300, "current": 50},
        })
        assert runtime.entities["power"].values["value"] == 0.099

        bus.offline.add("u1")
        adapter.schedulers["u1"].request_refresh()
        assert await wait_for(lambda: adapter.schedulers["u1"].errors >= 1)
        bus.offline.discard("u1")
        adapter.schedulers["u1"].request_refresh()
        assert await wait_for(
            lambda: adapter.schedulers["u1"].errors == 1
            and runtime.entities["switch"].values)
    finally:
        await adapter.async_stop()


async def test_mss305_over_the_bus(hass):
    bus = InMemoryMqttBus()
    simulator = bus.add(MSS305Simulator())
    adapter = await start_adapter_with_bus(hass, bus, ["mss305"], ["u1"])
    runtime = adapter.runtimes["u1"]
    try:
        simulator.emit(TOGGLE, {"channel": 0, "togglex": [
            {"channel": 0, "onoff": 1}]})
        assert await wait_for(lambda: runtime.entities["switch"].values)
        assert await wait_for(lambda: runtime.entities["power"].values)
        assert set(runtime.entities) >= {
            "switch", "power", "voltage", "current",
            "energy_total", "energy_today", "energy_hour",
        }
        assert runtime.entities["power"].values["value"] == 0.01
    finally:
        await adapter.async_stop()


async def test_hub_subdevices_over_the_bus(hass):
    bus = InMemoryMqttBus()
    hub = bus.add(HubSimulator())
    adapter = await start_adapter_with_bus(hass, bus, ["msh300"], ["hub1"])
    runtime = adapter.runtimes["hub1"]
    try:
        assert adapter.subdevices_matched == 7
        assert set(runtime.subdevices) == {
            "sub1", "sensor1", "valve1", "door1", "leak1", "smoke1",
            "mst1"}
        assert await wait_for(lambda: runtime.entities["online"].values)

        hub.push_all()
        assert await wait_for(lambda: "value" in runtime.subdevices[
            "sub1"].entities["temperature"].values)
        assert runtime.subdevices["sub1"].entities[
            "temperature"].values["value"] == 21.5
        assert runtime.subdevices["sensor1"].entities[
            "temperature"].values["value"] == 21.5
        climate = runtime.subdevices["valve1"].entities["climate"].values
        assert climate["current_temperature"] == 22.0
        assert climate["target_temperature"] == 20.0
        assert runtime.subdevices["door1"].entities[
            "window"].values["value"] == 1
        assert runtime.subdevices["leak1"].entities[
            "water_leak"].values["value"] == 0
        assert runtime.subdevices["smoke1"].entities[
            "smoke"].values["value"] is False

        hub.smoke_status = 27
        hub.emit("Appliance.Hub.Sensor.Smoke")
        await asyncio.sleep(0)
        assert runtime.subdevices["smoke1"].entities[
            "smoke"].values["value"] is True
        assert runtime.subdevices["smoke1"].entities[
            "muted"].values["value"] is True
        mst = runtime.subdevices["mst1"].entities
        assert mst["watering"].values["onoff"] is False
        assert mst["duration"].values["value"] == 1800
        assert mst["water_flow"].values["value"] is False

        await adapter.async_send("hub1", "Appliance.Control.Water", "SET", {
            "control": [{"subId": "mst1", "channel": 0, "onoff": 1}]})
        assert hub.water_onoff == 1
        assert mst["watering"].values["onoff"] is True

        await adapter.async_send(
            "hub1", "Appliance.Config.DeviceCfg", "SET",
            {"config": [{"subId": "mst1", "channel": 0,
                         "mstCfg": {"dura": 600}}]})
        assert hub.water_dura == 600

        await adapter.async_send("hub1", MTS_MODE, "SET", {
            "mode": [{"id": "valve1", "state": 0}]})
        assert hub.valve["mode"] == 0
        hub.emit("Appliance.Hub.Mts100.All")
        await asyncio.sleep(0)
        assert climate["mode"] == 0

        await adapter.async_send("hub1", MTS_TEMPERATURE, "SET", {
            "temperature": [{"id": "valve1", "currentSet": 50}]})
        assert hub.valve["currentSet"] == 50
        hub.emit("Appliance.Hub.Mts100.All")
        await asyncio.sleep(0)
        assert climate["target_temperature"] == 25.0
    finally:
        await adapter.async_stop()


async def test_mss425_over_the_bus(hass):
    bus = InMemoryMqttBus()
    simulator = bus.add(MSS425Simulator())
    adapter = await start_adapter_with_bus(hass, bus, ["mss425"], ["strip1"])
    runtime = adapter.runtimes["strip1"]
    try:
        assert set(runtime.entities) == {
            "outlet_0", "outlet_1", "outlet_2"}
        assert await wait_for(
            lambda: all(entity.values for entity in runtime.entities.values()))
        assert runtime.entities["outlet_0"].values["onoff"] == 1
        assert runtime.entities["outlet_2"].values["onoff"] == 1

        await adapter.async_send("strip1", TOGGLE, "SET", {
            "channel": 1,
            "togglex": [{"channel": 1, "onoff": 0}]})
        assert simulator.onoff[1] == 0
        assert runtime.entities["outlet_1"].values["onoff"] == 0
        assert runtime.entities["outlet_0"].values["onoff"] == 1

        simulator.onoff[2] = 0
        simulator.emit()
        assert await wait_for(
            lambda: runtime.entities["outlet_2"].values["onoff"] == 0)
    finally:
        await adapter.async_stop()

async def test_mss425f_over_the_bus(hass):
    bus = InMemoryMqttBus()
    simulator = bus.add(MSS425FSimulator())
    adapter = await start_adapter_with_bus(hass, bus, ["mss425f"], ["stripf1"])
    runtime = adapter.runtimes["stripf1"]
    try:
        assert set(runtime.entities) == {
            "outlet_1", "outlet_2", "outlet_3",
            "outlet_4", "outlet_5", "outlet_6"}
        assert runtime.profile.entities["outlet_1"].name == "Master"
        assert runtime.profile.entities["outlet_6"].name == "USB"
        bus.publish("stripf1", TOGGLE, {"togglex": [
            {"channel": channel, "onoff": 1} for channel in simulator.channels
        ]})
        assert await wait_for(
            lambda: all(entity.values for entity in runtime.entities.values()))
        assert not any(
            namespace == TOGGLE and method in ("GET", "GETACK")
            for _, namespace, method, _ in bus.requests)

        await adapter.async_send("stripf1", TOGGLE, "SET", {
            "togglex": {"channel": 1, "onoff": 0}})
        assert simulator.onoff[1] == 0
        assert runtime.entities["outlet_2"].values["onoff"] == 0
        assert runtime.entities["outlet_1"].values["onoff"] == 1
        set_requests = [
            payload for _, namespace, method, payload in bus.requests
            if namespace == TOGGLE and method == "SET"
        ]
        assert set_requests == [{"togglex": {"channel": 1, "onoff": 0}}]
        assert "channel" not in set_requests[0]
        assert isinstance(set_requests[0]["togglex"], dict)

        simulator.onoff[2] = 0
        simulator.emit()
        assert await wait_for(
            lambda: runtime.entities["outlet_3"].values["onoff"] == 0)
    finally:
        await adapter.async_stop()

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import yaml
from homeassistant.components.light import ColorMode
from homeassistant.components.number import NumberMode
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_component import EntityComponent
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meross_local_cloud.broker_config import (
    RollerShutterConfigCache,
)
from custom_components.meross_local_cloud.common import (
    BROKER_ADAPTER,
    DOMAIN,
    HA_BINARY_SENSOR,
    HA_BUTTON,
    HA_CLIMATE,
    HA_COVER,
    HA_FAN,
    HA_HUMIDIFIER,
    HA_LIGHT,
    HA_NUMBER,
    HA_SENSOR,
    HA_SWITCH,
    HA_UPDATE,
    SHUTTER_CONFIG_CACHE,
)
from custom_components.meross_local_cloud.profile_entities import (
    async_setup_profile_entities,
    async_setup_profile_updates,
)
from custom_components.meross_local_cloud.profiles.compiler import (
    compile_profile,
    expand_channel_entities,
)
from custom_components.meross_local_cloud.profiles.models import ProfileMeta
from custom_components.meross_local_cloud.common import (
    calculate_id, device_internal_id)
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime
from custom_components.meross_local_cloud.runtime_store import (
    restore_runtimes,
    snapshot_runtimes,
)

_LOGGER = logging.getLogger(__name__)
FIXTURES = Path(__file__).parent / "fixtures" / "profiles"


def compiled_fixture(name):
    data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
    return compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None, requires_engine=None, data=data,
    ))


class FakeAdapter:
    def __init__(self, runtime, state="connected"):
        self.state = state
        self._entry_id = "test-entry"
        self.runtimes = {runtime.uuid: runtime}
        self.schedulers = {}
        self.sent = []
        self.priority_sent = []
        self.ready = []
        self.reloads = 0
        self.dismissed = []
        self.registry = None
        self.device_online = {}
        self.listeners = []

    def add_listener(self, callback):
        self.listeners.append(callback)

        def remove():
            if callback in self.listeners:
                self.listeners.remove(callback)

        return remove

    def device_available(self, device_uuid):
        return self.state == "connected" and self.device_online.get(
            device_uuid, True)

    async def async_send(self, device_uuid, namespace, method, payload):
        self.sent.append((device_uuid, namespace, method, payload))
        return True

    async def async_send_priority(self, device_uuid, namespace, method,
                                  payload):
        self.priority_sent.append(
            (device_uuid, namespace, method, payload))
        return True

    async def async_reload_entry(self):
        self.reloads += 1
        return True

    def dismiss_profile_update(self, profile_id):
        self.dismissed.append(profile_id)

    def add_ready_listener(self, callback):
        if self.state == "connected":
            callback()
        else:
            self.ready.append(callback)


def entry(enabled=True, only=False):
    options = {"profile_entities": enabled}
    if only:
        options["profile_entities_only"] = True
    return SimpleNamespace(options=options)


async def setup_entities(hass, adapter, platform, entry_obj=None, extra=None):
    entry_id = getattr(adapter, "_entry_id", None)
    if entry_id and hass.config_entries.async_get_entry(entry_id) is None:
        MockConfigEntry(domain=DOMAIN, entry_id=entry_id).add_to_hass(hass)
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    hass.data[DOMAIN].update(extra or {})
    component = EntityComponent(_LOGGER, platform, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    async_setup_profile_entities(hass, entry_obj or entry(), platform, add)
    await hass.async_block_till_done()
    return component


def runtime(name, uuid="u1"):
    compiled = compiled_fixture(name)
    return DeviceRuntime(uuid, compiled)


def runtime_channels(name, channels, uuid="u1"):
    compiled = expand_channel_entities(compiled_fixture(name), channels)
    return DeviceRuntime(uuid, compiled)


async def test_switch_state_ids_and_command(hass):
    device = runtime("mss310")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_SWITCH)
    entity = next(iter(component.entities))

    assert entity.unique_id == "switch:#BASE:u1:0"
    assert entity.is_on is False

    device.dispatch("Appliance.Control.ToggleX", "PUSH", {
        "channel": 0, "togglex": [{"channel": 0, "onoff": 1}]})
    await hass.async_block_till_done()
    assert entity.is_on is True

    await entity.async_turn_off()
    assert adapter.sent[-1] == (
        "u1", "Appliance.Control.ToggleX", "SET",
        {"togglex": {"channel": 0, "onoff": 0}})


async def test_msxh0_spray_switch_and_mode(hass):
    device = runtime("msxh0")
    device.dispatch("Appliance.Control.Spray", "PUSH", {
        "spray": [{"channel": 0, "mode": 1}]})
    adapter = FakeAdapter(device)
    switches = await setup_entities(hass, adapter, HA_SWITCH, entry())
    spray = next(
        item for item in switches.entities if item._spec.key == "spray")

    assert spray.is_on is True

    numbers = await setup_entities(hass, adapter, HA_NUMBER, entry())
    spray_mode = next(
        item for item in numbers.entities if item._spec.key == "spray_mode")
    assert spray_mode.native_value == 1

    await spray.async_turn_off()
    assert adapter.sent[-1][3] == {
        "spray": {"channel": 0, "mode": 0}}
    await spray_mode.async_set_native_value(2)
    assert adapter.sent[-1][3] == {
        "spray": {"channel": 0, "mode": 2}}


async def test_light_mapping_and_commands(hass):
    device = runtime("msl120")
    device.entities["light"].values.update(
        {"onoff": 1, "brightness": 50, "rgb": 0x123456})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    assert entity.is_on is True
    assert entity.brightness == 128
    assert entity.rgb_color == (0x12, 0x34, 0x56)

    await entity.async_turn_on(brightness=255, rgb_color=(1, 2, 3))
    assert adapter.sent[-3][3] == {
        "channel": 0, "light": {"rgb": 0x010203}}
    assert adapter.sent[-2][3] == {
        "channel": 0, "light": {"luminance": 100}}
    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 1}}



async def test_msl610_light_exposes_color_temperature(hass):
    device = runtime("msl610")
    device.entities["light"].values.update(
        {"onoff": 1, "brightness": 50, "color_temp": 50})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    assert entity.is_on is True
    assert entity.brightness == 128
    assert entity.color_temp_kelvin is not None
    assert 4500 <= entity.color_temp_kelvin <= 4700
    assert entity.supported_color_modes == {ColorMode.COLOR_TEMP}

    await entity.async_turn_on(brightness=255, color_temp_kelvin=2700)
    assert adapter.sent[-3][3] == {
        "channel": 0,
        "light": {"capacity": 6, "temperature": 1, "luminance": 100}}
    assert adapter.sent[-2][3] == {
        "channel": 0,
        "light": {"capacity": 4, "luminance": 100}}
    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 1}}


async def test_msl610_captured_frames_feed_color_temperature_entity(hass):
    device = runtime("msl610")
    frames = [
        json.loads(line)
        for line in (FIXTURES / "msl610_frames.jsonl").read_text().splitlines()
        if line.strip()
    ]
    for frame in frames:
        device.dispatch(frame["namespace"], frame["method"],
                        frame["payload"])

    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    assert entity.is_on is True
    assert entity.brightness == 20
    assert entity.color_temp_kelvin is not None
    assert 4500 <= entity.color_temp_kelvin <= 4700

    await entity.async_turn_on(color_temp_kelvin=2700)
    assert adapter.sent[-2][3] == {
        "channel": 0,
        "light": {"capacity": 6, "temperature": 1, "luminance": 8}}
    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 1}}


async def test_msl610_unknown_brightness_blocks_color_only(hass):
    device = runtime("msl610")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    assert entity.is_on is None
    assert entity.brightness is None

    with pytest.raises(HomeAssistantError, match="brightness"):
        await entity.async_turn_on(color_temp_kelvin=2700)
    assert adapter.sent == []


async def test_msl610_color_uses_explicit_brightness_when_state_unknown(hass):
    device = runtime("msl610")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    await entity.async_turn_on(brightness=128, color_temp_kelvin=2700)

    assert adapter.sent[-3][3] == {
        "channel": 0,
        "light": {"capacity": 6, "temperature": 1, "luminance": 50}}
    assert adapter.sent[-2][3] == {
        "channel": 0,
        "light": {"capacity": 4, "luminance": 50}}
    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 1}}


async def test_msl610_brightness_only_uses_capacity_4(hass):
    device = runtime("msl610")
    device.entities["light"].values.update(
        {"onoff": 1, "brightness": 20, "color_temp": 50})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    await entity.async_turn_on(brightness=128)

    assert adapter.sent[-2][3] == {
        "channel": 0, "light": {"capacity": 4, "luminance": 50}}
    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 1}}


async def test_msl610_color_temperature_bounds(hass):
    device = runtime("msl610")
    device.entities["light"].values.update(
        {"onoff": 1, "brightness": 20, "color_temp": 1})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    assert entity.color_temp_kelvin == 2700
    device.entities["light"].values["color_temp"] = 100
    assert entity.color_temp_kelvin == 6500

    await entity.async_turn_on(color_temp_kelvin=6500)
    assert adapter.sent[-2][3] == {
        "channel": 0,
        "light": {"capacity": 6, "temperature": 100, "luminance": 20},
    }
    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 1}}


async def test_msl610_restored_state_allows_color_only(hass):
    source = runtime("msl610")
    source.entities["light"].values.update(
        {"onoff": 1, "brightness": 20, "color_temp": 50})
    data = snapshot_runtimes({"u1": source})
    device = DeviceRuntime("u1", source.profile)
    assert restore_runtimes(data, {"u1": device}) == 1

    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    assert entity.is_on is True
    await entity.async_turn_on(color_temp_kelvin=2700)
    assert adapter.sent[-2][3] == {
        "channel": 0,
        "light": {"capacity": 6, "temperature": 1, "luminance": 20},
    }
    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 1}}


async def test_msl610_turn_off_uses_light_onoff(hass):
    device = runtime("msl610")
    device.entities["light"].values.update(
        {"onoff": 1, "brightness": 20, "color_temp": 50})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    await entity.async_turn_off()

    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 0}}


async def test_msl610_onoff_is_unknown_until_togglex_push(hass):
    device = runtime("msl610")
    device.entities["light"].values["brightness"] = 20
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    assert entity.is_on is None

    device.dispatch("Appliance.Control.ToggleX", "PUSH", {
        "togglex": [{"channel": 0, "onoff": 0, "lmTime": 1}]})
    await hass.async_block_till_done()
    assert entity.is_on is False

    device.dispatch("Appliance.Control.ToggleX", "PUSH", {
        "togglex": [{"channel": 0, "onoff": 1, "lmTime": 2}]})
    await hass.async_block_till_done()
    assert entity.is_on is True


async def test_color_temp_light_without_brightness_token_is_unchanged(hass):
    data = {
        "schema_version": 2,
        "profile": {"id": "test.color", "version": "1"},
        "match": {"type": ["test"]},
        "payloads": {
            "Appliance.Control.Light": {
                "methods": ["SET", "PUSH"],
                "fields": {},
            },
        },
        "entities": [{
            "key": "light",
            "platform": "light",
            "channel": 0,
            "state": {
                "namespace": "Appliance.Control.Light",
                "channel": "$channel",
                "fields": {"color_temp": "light.temperature"},
            },
            "commands": {
                "set_color_temp": {
                    "namespace": "Appliance.Control.Light",
                    "payload": {
                        "channel": "$channel",
                        "light": {"temperature": "$value"},
                    },
                },
                "turn_on": {
                    "namespace": "Appliance.Control.Light",
                    "payload": {"channel": "$channel", "light": {"onoff": 1}},
                },
            },
        }],
    }
    device = DeviceRuntime("u1", compile_profile(ProfileMeta(
        id="test.color", version="1", source="test", digest=None,
        requires_engine=None, data=data)))
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT)
    entity = next(iter(component.entities))

    await entity.async_turn_on(color_temp_kelvin=2700)
    assert adapter.sent[-2][3] == {
        "channel": 0, "light": {"temperature": 1}}
    assert adapter.sent[-1][3] == {
        "channel": 0, "light": {"onoff": 1}}

async def test_device_info_uses_broker_name_and_metadata(hass):
    device = runtime("mrs100")
    adapter = FakeAdapter(device)
    adapter.descriptors = {
        "u1": {
            "name": "Volet Chambre",
            "type": "mrs100",
            "firmware": "8.3.7",
            "hardware": "8.0.0",
        },
    }
    component = await setup_entities(hass, adapter, HA_COVER)
    entity = next(iter(component.entities))

    assert entity.device_info["name"] == "Volet Chambre"
    assert entity.device_info["model"] == "mrs100"
    assert entity.device_info["sw_version"] == "8.3.7"
    assert entity.device_info["hw_version"] == "8.0.0"


async def test_cover_state_and_position_command(hass):
    device = runtime("mrs100")
    device.entities["cover"].values.update({"position": 40})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_COVER)
    entity = next(iter(component.entities))

    assert entity.current_cover_position == 40
    assert entity.is_closed is False

    await entity.async_set_cover_position(position=55)
    assert adapter.sent[-1][3] == {
        "position": {"channel": 0, "position": 55}}
    await entity.async_stop_cover()
    assert adapter.priority_sent[-1][3] == {
        "position": {"channel": 0, "position": -1}}


async def test_cover_icons_follow_movement_and_position(hass):
    device = runtime("mrs100")
    device.entities["cover"].values.update({"position": 40})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_COVER)
    entity = next(iter(component.entities))

    device.entities["cover"].values.update({"movement": 1})
    assert entity.is_opening is True
    assert entity.is_closing is False
    assert entity.icon == "mdi:arrow-up-bold"

    device.entities["cover"].values.update({"movement": 2})
    assert entity.is_opening is False
    assert entity.is_closing is True
    assert entity.icon == "mdi:arrow-down-bold"

    device.entities["cover"].values.update({"movement": 0, "position": 40})
    assert entity.is_opening is False
    assert entity.is_closing is False
    assert entity.icon == "mdi:blinds"

    device.entities["cover"].values.update({"position": 100})
    assert entity.icon == "mdi:window-shutter-open"

    device.entities["cover"].values.update({"position": 0})
    assert entity.icon == "mdi:window-shutter"


async def test_number_range_and_scaled_command(hass):
    device = runtime("mrs100")
    device.entities["open_duration"].values["value"] = 45.0
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_NUMBER)
    entity = next(
        item for item in component.entities if item._spec.key == "open_duration")

    assert entity.native_min_value == 10
    assert entity.native_max_value == 120
    assert entity.native_step == 1
    assert entity.native_value == 45.0

    await entity.async_set_native_value(60)
    assert adapter.sent[-1][3] == {
        "config": {"channel": 0, "signalOpen": 60000}}


async def test_number_modes_and_position_command(hass):
    device = runtime("mrs100")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_NUMBER)
    position = next(
        item for item in component.entities if item._spec.key == "position")
    open_duration = next(
        item for item in component.entities
        if item._spec.key == "open_duration")
    close_duration = next(
        item for item in component.entities
        if item._spec.key == "close_duration")

    assert position._attr_mode == NumberMode.SLIDER
    assert open_duration._attr_mode == NumberMode.BOX
    assert close_duration._attr_mode == NumberMode.BOX

    device.entities["position"].values["value"] = 35
    assert position.native_value == 35
    await position.async_set_native_value(35)
    assert adapter.sent[-1][3] == {
        "position": {"channel": 0, "position": 35}}


async def test_shutter_duration_prefers_the_p3_cache(hass):
    device = runtime("mrs100")
    device.entities["open_duration"].values["value"] = 45.0
    adapter = FakeAdapter(device)
    cache = RollerShutterConfigCache(
        SimpleNamespace(),
        fetch=AsyncMock(return_value={
            "u1": {"config": [{
                "channel": 0, "signalOpen": 60000,
                "signalClose": 70000}]},
        }))
    component = await setup_entities(
        hass, adapter, HA_NUMBER,
        extra={SHUTTER_CONFIG_CACHE: cache})
    entity = next(
        item for item in component.entities
        if item._spec.key == "open_duration")

    assert entity.native_value == 60.0
    await entity.async_set_native_value(75)
    assert adapter.sent[-1][3] == {
        "config": {"channel": 0, "signalOpen": 75000}}
    assert cache.cached_channel("u1", 0).signal_open_ms == 75000
    assert cache.cached_channel("u1", 0).signal_close_ms == 70000


async def test_shutter_duration_falls_back_when_p3_fails(hass):
    device = runtime("mrs100")
    device.entities["open_duration"].values["value"] = 45.0
    adapter = FakeAdapter(device)
    cache = RollerShutterConfigCache(
        SimpleNamespace(),
        fetch=AsyncMock(side_effect=RuntimeError("endpoint absent")))
    component = await setup_entities(
        hass, adapter, HA_NUMBER,
        extra={SHUTTER_CONFIG_CACHE: cache})
    entity = next(
        item for item in component.entities
        if item._spec.key == "open_duration")

    assert entity.native_value == 45.0




async def test_button_press(hass):
    device = runtime("mrs100")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_BUTTON)
    entity = next(
        item for item in component.entities
        if item._spec.key == "start_calibration")

    await entity.async_press()

    assert adapter.sent[-1][3] == {
        "adjust": {"channel": 0, "value": 1}}


async def test_sensor_value_and_entities_are_deduplicated(hass):
    device = runtime("mss310")
    device.entities["power"].values["value"] = 12
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_SENSOR)
    count = len(component.entities)
    assert count == 7
    power = next(
        item for item in component.entities if item._spec.key == "power")
    assert power.native_value == 12

    added = []
    async_setup_profile_entities(
        hass, entry(), HA_SENSOR,
        lambda entities, update_before_add=False: added.extend(entities))
    assert added == []


async def test_profile_entities_are_always_enabled(hass):
    device = runtime("mss310")
    adapter = FakeAdapter(device)
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    added = []

    async_setup_profile_entities(
        hass, entry(False), HA_SWITCH,
        lambda entities, update_before_add=False: added.extend(entities))

    assert len(added) == 1


async def test_subdevice_entity_device_info(hass):
    device = runtime("msh300", uuid="hub1")
    template = next(
        item for item in device.profile.subdevices if item.name == "ms100")
    device.add_subdevice("sub1", template)
    device.subdevices["sub1"].entities["temperature"].values["value"] = 21.5
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_SENSOR)
    entity = next(
        item for item in component.entities
        if item._spec.key == "temperature")

    assert entity.native_value == 21.5
    assert entity.unique_id == (
        "sensor:#BASE:hub1#SUB:sub1:0:temperature:°C")
    assert entity.device_info["identifiers"] == {
        (DOMAIN, "#BASE:hub1#SUB:sub1")}
    assert (entity.device_info.get("via_device_id")
            or entity.device_info.get("via_device"))


async def test_climate_entity(hass):
    device = runtime("mts200")
    device.entities["climate"].values.update({
        "current_temperature": 17.7, "target_temperature": 20.0,
        "onoff": 1, "mode": 1,
    })
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_CLIMATE)
    entity = next(iter(component.entities))

    assert entity.current_temperature == 17.7
    assert entity.target_temperature == 20.0
    assert entity.hvac_mode == "heat"

    await entity.async_set_temperature(temperature=22.5)
    assert adapter.sent[-1][3] == {
        "mode": [{"channel": 0, "targetTemp": 225}]}
    await entity.async_set_hvac_mode("off")
    assert adapter.sent[-1][3] == {
        "mode": [{"channel": 0, "onoff": 0}]}

    assert entity._attr_native_current_temperature == 17.7
    assert entity._attr_native_target_temperature == 20.0
    device.dispatch("Appliance.Control.Thermostat.Mode", "PUSH", {
        "mode": [{"channel": 0, "onoff": 1, "mode": 1,
                  "currentTemp": 190, "targetTemp": 225}]})
    await hass.async_block_till_done()
    assert entity.current_temperature == 19.0
    assert entity.target_temperature == 22.5
    assert entity._attr_native_current_temperature == 19.0
    assert entity._attr_native_target_temperature == 22.5


async def test_fan_entity(hass):
    device = runtime("mfc")
    device.entities["fan"].values.update({"speed": 2, "max_speed": 3})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_FAN)
    entity = next(iter(component.entities))

    assert entity.is_on is True
    assert entity.percentage == 67
    await entity.async_set_percentage(100)
    assert adapter.sent[-1][3] == {
        "fan": [{"channel": 0, "speed": 3}]}


async def test_humidifier_entity(hass):
    device = runtime("mod")
    device.entities["spray"].values["mode"] = 1
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_HUMIDIFIER)
    entity = next(iter(component.entities))

    assert entity.is_on is True
    await entity.async_turn_off()
    assert adapter.sent[-1][3] == {
        "spray": {"channel": 0, "mode": 0}}


async def test_msxh0_light_commands_include_capacity(hass):
    device = runtime("msxh0")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    light = next(iter(component.entities))

    await light.async_turn_on(rgb_color=(0x11, 0x22, 0x33))
    assert adapter.sent[0] == (
        "u1", "Appliance.Control.Light", "SET",
        {"channel": 0, "light": {
            "onoff": 1, "rgb": 0x112233, "capacity": 1}})

    await light.async_turn_on(brightness=128)
    payloads = [sent[3] for sent in adapter.sent
                if sent[1] == "Appliance.Control.Light"]
    assert any(payload.get("light", {}).get("luminance") == 50
               and payload["light"].get("onoff") == 1
               and payload["light"].get("capacity") == 4
               for payload in payloads)


async def test_msxh0_light_capacity5_uses_state_brightness(hass):
    device = runtime("msxh0")
    device.entities["light"].values.update(
        {"onoff": 1, "brightness": 40, "rgb": 65280})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    light = next(iter(component.entities))

    await light.async_turn_on(rgb_color=(255, 0, 0))

    assert adapter.sent == [
        ("u1", "Appliance.Control.Light", "SET", {
            "channel": 0,
            "light": {
                "onoff": 1, "rgb": 16711680, "luminance": 40,
                "capacity": 5,
            },
        })
    ]


async def test_msxh0_light_requested_brightness_wins_without_turn_on(hass):
    device = runtime("msxh0")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    light = next(iter(component.entities))

    await light.async_turn_on(rgb_color=(0, 0, 255), brightness=178)

    assert len(adapter.sent) == 1
    assert adapter.sent[0][3] == {
        "channel": 0,
        "light": {
            "onoff": 1, "rgb": 255, "luminance": 70, "capacity": 5,
        },
    }


async def test_msxh0_light_unknown_brightness_uses_capacity1_fallback(hass):
    device = runtime("msxh0")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    light = next(iter(component.entities))

    await light.async_turn_on(rgb_color=(17, 34, 51))

    assert adapter.sent == [
        ("u1", "Appliance.Control.Light", "SET", {
            "channel": 0,
            "light": {"onoff": 1, "rgb": 0x112233, "capacity": 1},
        })
    ]


async def test_msxh0_light_unknown_brightness_without_fallback_raises(hass):
    data = yaml.safe_load((FIXTURES / "msxh0.yaml").read_text())
    light = next(e for e in data["entities"] if e.get("platform") == "light")
    light["commands"].pop("set_rgb_fallback")
    compiled = compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None, requires_engine=None, data=data))
    device = DeviceRuntime("u1", compiled)
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    entity = next(iter(component.entities))

    with pytest.raises(
            HomeAssistantError, match="RGB requires a known brightness"):
        await entity.async_turn_on(rgb_color=(255, 0, 0))
    assert adapter.sent == []


async def test_msxh0_captured_light_frames_feed_entity(hass):
    device = runtime("msxh0")
    frames = [
        json.loads(line)
        for line in (FIXTURES / "msxh0_frames.jsonl").read_text().splitlines()
        if line.strip()
    ]
    for frame in frames:
        device.dispatch(frame["namespace"], frame["method"], frame["payload"])

    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    entity = next(iter(component.entities))
    assert entity.is_on is True
    assert entity.brightness == round(40 * 255 / 100)
    assert entity.rgb_color == (255, 0, 0)


async def test_msxh0_legacy_profile_stays_capacity1_without_fallback(hass):
    data = yaml.safe_load((FIXTURES / "msxh0.yaml").read_text())
    data["profile"]["version"] = "2026.12.1"
    light = next(e for e in data["entities"] if e.get("platform") == "light")
    light["commands"]["set_rgb"]["payload"] = {
        "channel": "$channel",
        "light": {"onoff": 1, "rgb": "$value", "capacity": 1},
    }
    light["commands"].pop("set_rgb_fallback")
    compiled = compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None, requires_engine=None, data=data))
    device = DeviceRuntime("u1", compiled)
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    entity = next(iter(component.entities))

    await entity.async_turn_on(rgb_color=(1, 2, 3))

    assert adapter.sent == [
        ("u1", "Appliance.Control.Light", "SET", {
            "channel": 0,
            "light": {"onoff": 1, "rgb": 0x010203, "capacity": 1},
        })
    ]


async def test_msxh0_brightness_only_has_no_trailing_turn_on(hass):
    device = runtime("msxh0")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    light = next(iter(component.entities))

    await light.async_turn_on(brightness=128)

    assert adapter.sent == [
        ("u1", "Appliance.Control.Light", "SET", {
            "channel": 0,
            "light": {"onoff": 1, "luminance": 50, "capacity": 4},
        })
    ]


@pytest.mark.parametrize("profile_name", ["msl", "msl120", "mod", "hp110"])
async def test_light_profiles_without_onoff_keep_trailing_turn_on(
        hass, profile_name):
    device = runtime(profile_name)
    adapter = FakeAdapter(device)
    component = await setup_entities(
        hass, adapter, HA_LIGHT, entry())
    light = next(iter(component.entities))

    await light.async_turn_on(rgb_color=(1, 2, 3))

    assert adapter.sent[0][3]["light"]["rgb"] == 0x010203
    assert adapter.sent[-1][3] == {"channel": 0, "light": {"onoff": 1}}


async def test_mss5_brightness_keeps_trailing_turn_on(hass):
    device = runtime("mss5")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_LIGHT, entry())
    light = next(iter(component.entities))

    await light.async_turn_on(brightness=128)

    assert adapter.sent[-2][3] == {
        "channel": 0, "light": {"luminance": 50}}
    assert adapter.sent[-1][3] == {"channel": 0, "light": {"onoff": 1}}


async def test_legacy_unique_ids_when_only_mode(hass):
    device = runtime("mss310")
    adapter = FakeAdapter(device)
    component = await setup_entities(
        hass, adapter, HA_SENSOR, entry(only=True))
    ids = sorted(entity.unique_id for entity in component.entities)

    assert ids == [
        "sensor:#BASE:u1:0:consumption:kWh",
        "sensor:#BASE:u1:0:current:A",
        "sensor:#BASE:u1:0:energy_hour",
        "sensor:#BASE:u1:0:energy_today",
        "sensor:#BASE:u1:0:energy_total",
        "sensor:#BASE:u1:0:power:W",
        "sensor:#BASE:u1:0:voltage:V",
    ]


async def test_legacy_classifiers_for_shutter_entities(hass):
    device = runtime("mrs100")
    adapter = FakeAdapter(device)

    numbers = await setup_entities(
        hass, adapter, HA_NUMBER, entry(only=True))
    buttons = await setup_entities(
        hass, adapter, HA_BUTTON, entry(only=True))

    assert sorted(entity.unique_id for entity in numbers.entities) == [
        "number:#BASE:u1:0", "number:#BASE:u1:0:close_timer",
        "number:#BASE:u1:0:open_timer", "number:#BASE:u1:0:position"]
    assert sorted(entity.unique_id for entity in buttons.entities) == [
        "button:#BASE:u1:0:calibrate"]


async def setup_updates(hass, adapter):
    entry_id = getattr(adapter, "_entry_id", None)
    if entry_id and hass.config_entries.async_get_entry(entry_id) is None:
        MockConfigEntry(domain=DOMAIN, entry_id=entry_id).add_to_hass(hass)
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    component = EntityComponent(_LOGGER, HA_UPDATE, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    async_setup_profile_updates(hass, entry(), add)
    await hass.async_block_till_done()
    return component


async def test_update_entities_cover_hub_and_subdevices(hass):
    device = runtime("msh300", uuid="hub1")
    template = next(
        item for item in device.profile.subdevices if item.name == "ms100")
    device.add_subdevice("sub1", template)
    adapter = FakeAdapter(device)
    adapter.descriptors = {
        "hub1": {"name": "Hub Salon", "type": "msh300",
                 "firmware": "3.0.0"},
    }

    component = await setup_updates(hass, adapter)

    assert len(component.entities) == 2
    hub = next(
        item for item in component.entities
        if item.unique_id == f"{DOMAIN}:hub1:update:profile")
    sub = next(
        item for item in component.entities
        if item.unique_id == f"{DOMAIN}:hub1:sub1:update:profile")
    assert hub.device_info["name"] == "Hub Salon"
    assert hub.device_info["model"] == "msh300"
    assert hub.installed_version == device.profile.version
    assert hub.latest_version == device.profile.version
    assert hub.release_summary == device.profile.description
    assert sub.title == "Profile"
    assert (sub.device_info.get("via_device_id")
            or sub.device_info.get("via_device"))

    await hub.async_install(None, False)
    assert adapter.reloads == 1


async def test_update_entity_reports_the_catalog_version(hass):
    device = runtime("mss310")
    adapter = FakeAdapter(device)
    adapter.registry = SimpleNamespace(profiles={
        "meross.mss310": SimpleNamespace(version="9.9.9")})

    component = await setup_updates(hass, adapter)
    entity = next(iter(component.entities))

    assert entity.installed_version == device.profile.version
    assert entity.latest_version == "9.9.9"

    await entity.async_install(None, False)
    assert adapter.dismissed == ["meross.mss310"]
    assert adapter.reloads == 1


async def test_update_entities_are_always_enabled(hass):
    device = runtime("mss310")
    adapter = FakeAdapter(device)
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    added = []

    async_setup_profile_updates(
        hass, entry(False), lambda entities, update_before_add=False:
        added.extend(entities))

    assert len(added) == 1


async def test_device_offline_marks_its_entities_unavailable(hass):
    device = runtime("mss310")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_SWITCH)

    entity = next(iter(component.entities))
    assert entity.available is True

    adapter.device_online["u1"] = False
    adapter.listeners[0]()
    await hass.async_block_till_done()

    assert entity.available is False


async def test_unavailable_backend_marks_entities_unavailable(hass):
    device = runtime("mss310")
    adapter = FakeAdapter(device, state="starting")
    component = EntityComponent(_LOGGER, HA_SWITCH, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    async_setup_profile_entities(hass, entry(), HA_SWITCH, add)
    assert len(adapter.ready) == 1

    adapter.state = "connected"
    adapter.ready[0]()
    await hass.async_block_till_done()

    entity = next(iter(component.entities))
    assert entity.available is True


async def test_garage_cover_uses_open_state_and_open_close_commands(hass):
    device = runtime("garage")
    device.entities["door"].values["open"] = 0
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_COVER)
    entity = next(iter(component.entities))

    assert entity.is_closed is True
    assert entity.current_cover_position is None

    device.entities["door"].values["open"] = 1
    assert entity.is_closed is False

    await entity.async_open_cover()
    assert adapter.sent[-1][3] == {
        "state": {"channel": 0, "open": 1}}
    await entity.async_close_cover()
    assert adapter.sent[-1][3] == {
        "state": {"channel": 0, "open": 0}}


async def test_purifier_fan_uses_single_speed_and_off(hass):
    device = runtime("map100")
    device.entities["fan"].values.update({"speed": 1, "max_speed": 1})
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_FAN)
    entity = next(iter(component.entities))

    assert entity.is_on is True
    assert entity.percentage == 100

    await entity.async_turn_off()
    assert adapter.sent[-1][3] == {
        "fan": [{"channel": 0, "speed": 0}]}




async def test_cover_position_prefers_the_p3_cache(hass):
    device = runtime("mrs100")
    adapter = FakeAdapter(device)
    cache = RollerShutterConfigCache(
        SimpleNamespace(),
        fetch=AsyncMock(return_value={
            "u1": {"position": [{"channel": 0, "position": 75}]},
        }))
    component = await setup_entities(
        hass, adapter, HA_COVER,
        extra={SHUTTER_CONFIG_CACHE: cache})
    entity = next(iter(component.entities))

    assert entity.current_cover_position == 75
    assert entity.is_closed is False

    device.entities["cover"].values["position"] = 0
    assert entity.current_cover_position == 0
    assert entity.is_closed is True


async def test_em_multi_sensor_ids_are_all_created(hass):
    device = runtime_channels("em", [0], uuid="em1")
    adapter = FakeAdapter(device)
    sensors = await setup_entities(hass, adapter, HA_SENSOR)

    ids = [entity.unique_id for entity in sensors.entities]
    assert len(ids) == 5
    assert len(ids) == len(set(ids))
    assert "sensor:#BASE:em1:0" in ids
    assert "sensor:#BASE:em1:0:power_factor_0" in ids


async def test_ms600_multi_sensor_ids_are_all_created(hass):
    device = runtime("ms600", uuid="p1")
    adapter = FakeAdapter(device)
    sensors = await setup_entities(hass, adapter, HA_SENSOR)

    ids = [entity.unique_id for entity in sensors.entities]
    assert len(ids) == 3
    assert len(ids) == len(set(ids))
    assert "sensor:#BASE:p1:0" in ids
    assert "sensor:#BASE:p1:0:illuminance" in ids


async def test_gs559_binary_sensor_ids_are_all_created(hass):
    device = runtime("msh300", uuid="hub1")
    template = next(
        item for item in device.profile.subdevices if item.name == "gs559")
    device.add_subdevice("sub1", template)
    adapter = FakeAdapter(device)
    sensors = await setup_entities(hass, adapter, HA_BINARY_SENSOR)

    ids = [entity.unique_id for entity in sensors.entities]
    assert len(ids) == 4
    assert len(ids) == len(set(ids))
    assert "binary_sensor:#BASE:hub1#SUB:sub1:0" in ids
    assert "binary_sensor:#BASE:hub1#SUB:sub1:0:muted" in ids


async def test_update_entity_ids_are_unique_across_hubs(hass):
    first = runtime("msh300", uuid="hub1")
    first_template = next(
        item for item in first.profile.subdevices if item.name == "ms100")
    first.add_subdevice("sub1", first_template)
    second = runtime("msh300", uuid="hub2")
    second.add_subdevice("sub1", first_template)
    adapter = FakeAdapter(first)
    adapter.runtimes["hub2"] = second

    updates = await setup_updates(hass, adapter)
    ids = [entity.unique_id for entity in updates.entities]
    assert len(ids) == 4
    assert len(ids) == len(set(ids))
    assert f"{DOMAIN}:hub2:sub1:update:profile" in ids


async def test_mrs100_backlight_switch_pending_and_movement(hass):
    device = runtime("mrs100")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_SWITCH)
    entity = next(
        item for item in component.entities
        if item._spec.key == "backlight")

    await entity.async_turn_on()
    assert adapter.sent[-1] == (
        "u1", "Appliance.Control.Light", "SET",
        {"light": {"channel": 0, "onoff": 1,
                   "luminance": 100, "capacity": 4}})
    assert entity.is_on is True
    assert entity.extra_state_attributes["activation_pending"] is True
    assert entity.extra_state_attributes["physical_state"] == "pending"

    device.dispatch("Appliance.RollerShutter.State", "PUSH", {
        "state": [{"channel": 0, "state": 1, "stoppedBy": 0}]})
    await hass.async_block_till_done()
    assert entity.extra_state_attributes["activation_pending"] is False
    assert entity.extra_state_attributes["physical_state"] == "on"

    await entity.async_turn_off()
    assert adapter.sent[-1] == (
        "u1", "Appliance.Control.Light", "SET",
        {"light": {"channel": 0, "onoff": 0}})
    assert entity.is_on is False


async def test_mrs100_backlight_level_is_clamped_and_used_on_turn_on(hass):
    device = runtime("mrs100")
    adapter = FakeAdapter(device)
    number_component = await setup_entities(hass, adapter, HA_NUMBER)
    level = next(
        item for item in number_component.entities
        if item._spec.key == "backlight_level")
    switch_component = await setup_entities(hass, adapter, HA_SWITCH)
    switch = next(
        item for item in switch_component.entities
        if item._spec.key == "backlight")

    assert level.native_value == 100.0
    await level.async_set_native_value(0)
    assert level.native_value == 1.0
    await switch.async_turn_on()
    assert adapter.sent[-1][3]["light"]["luminance"] == 1


async def test_mrs100_cover_exposes_target_and_stop_reason(hass):
    device = runtime("mrs100")
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_COVER)
    cover = next(iter(component.entities))

    await cover.async_set_cover_position(position=25)
    assert cover.extra_state_attributes["target_position"] == 25
    assert cover.extra_state_attributes["target_source"] == "command"

    device.dispatch("Appliance.RollerShutter.State", "PUSH", {
        "state": [{"channel": 0, "state": 2, "stoppedBy": 0}]})
    await hass.async_block_till_done()
    assert cover.extra_state_attributes["movement"] == "closing"
    assert cover.extra_state_attributes["target_position"] == 25

    device.dispatch("Appliance.RollerShutter.State", "PUSH", {
        "state": [{"channel": 0, "state": 0, "stoppedBy": 1}]})
    await hass.async_block_till_done()
    assert cover.extra_state_attributes["movement"] == "stopped"
    assert cover.extra_state_attributes["target_position"] is None
    assert cover.extra_state_attributes["stop_reason"] == "manual"


async def test_update_identity_migrates_profile_id_based_entries(hass):
    from homeassistant.helpers import entity_registry as er

    device = runtime("msl610")
    adapter = FakeAdapter(device)
    adapter._entry_id = "entry1"
    config_entry = MockConfigEntry(domain=DOMAIN, entry_id="entry1")
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for suffix in ("meross.msl610.v4", "meross.msl610"):
        registry.async_get_or_create(
            domain="update", platform=DOMAIN,
            unique_id=f"{DOMAIN}:{device.uuid}:update:{suffix}",
            config_entry=config_entry,
            suggested_object_id=f"profile_{suffix.replace('.', '_')}")
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    component = EntityComponent(_LOGGER, HA_UPDATE, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    async_setup_profile_updates(hass, config_entry, add)
    await hass.async_block_till_done()

    remaining = [
        item.unique_id
        for item in er.async_entries_for_config_entry(
            registry, config_entry.entry_id)
        if item.domain == "update"
    ]
    assert remaining == [f"{DOMAIN}:{device.uuid}:update:profile"]
    assert len(component.entities) == 1


async def test_update_identity_migrates_after_runtime_discovery(hass):
    """Platform setup happens before probe; migration must run at add time."""
    from homeassistant.helpers import entity_registry as er

    device = runtime("msl610")
    adapter = FakeAdapter(device, state="disconnected")
    adapter.runtimes = {}
    adapter._entry_id = "entry1"
    config_entry = MockConfigEntry(domain=DOMAIN, entry_id="entry1")
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for suffix in ("meross.msl610.v4", "meross.msl610"):
        registry.async_get_or_create(
            domain="update", platform=DOMAIN,
            unique_id=f"{DOMAIN}:{device.uuid}:update:{suffix}",
            config_entry=config_entry,
            suggested_object_id=f"profile_{suffix.replace('.', '_')}")
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    component = EntityComponent(_LOGGER, HA_UPDATE, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    async_setup_profile_updates(hass, config_entry, add)
    await hass.async_block_till_done()

    assert len(registry.entities) == 2
    assert not component.entities

    adapter.runtimes = {device.uuid: device}
    adapter.state = "connected"
    for callback in list(adapter.ready):
        callback()
    await hass.async_block_till_done()

    remaining = [
        item.unique_id for item in registry.entities.values()
        if item.domain == "update" and item.platform == DOMAIN
    ]
    assert remaining == [f"{DOMAIN}:{device.uuid}:update:profile"]
    assert len(component.entities) == 1
    assert len(hass.states.async_entity_ids("update")) == 1


async def test_update_identity_migrates_orphaned_registry_entries(hass):
    """Residues detached from the config entry must be swept too."""
    from homeassistant.helpers import entity_registry as er

    device = runtime("msl610")
    adapter = FakeAdapter(device)
    adapter._entry_id = "entry1"
    config_entry = MockConfigEntry(domain=DOMAIN, entry_id="entry1")
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for suffix in ("meross.msl610.v4", "meross.msl610"):
        registry.async_get_or_create(
            domain="update", platform=DOMAIN,
            unique_id=f"{DOMAIN}:{device.uuid}:update:{suffix}",
            config_entry=None,
            suggested_object_id=f"orphan_{suffix.replace('.', '_')}")
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    component = EntityComponent(_LOGGER, HA_UPDATE, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    async_setup_profile_updates(hass, config_entry, add)
    await hass.async_block_till_done()

    remaining = [
        item.unique_id for item in registry.entities.values()
        if item.domain == "update" and item.platform == DOMAIN
    ]
    assert remaining == [f"{DOMAIN}:{device.uuid}:update:profile"]
    assert len(component.entities) == 1


async def test_update_identity_migrates_subdevices_after_discovery(hass):
    from homeassistant.helpers import entity_registry as er

    hub = runtime("msh300", uuid="hub1")
    template = next(
        item for item in hub.profile.subdevices if item.name == "ms100")
    hub.add_subdevice("sub1", template)
    adapter = FakeAdapter(hub, state="disconnected")
    adapter.runtimes = {}
    adapter._entry_id = "entry1"
    config_entry = MockConfigEntry(domain=DOMAIN, entry_id="entry1")
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for unique_id in (
            f"{DOMAIN}:hub1:update:meross.msh300",
            f"{DOMAIN}:hub1:update:meross.msh300.v4",
            f"{DOMAIN}:hub1:sub1:update:meross.ms100",
            f"{DOMAIN}:sub1:update:meross.ms100"):
        registry.async_get_or_create(
            domain="update", platform=DOMAIN, unique_id=unique_id,
            config_entry=config_entry,
            suggested_object_id=unique_id.rsplit(":", 1)[-1])
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    component = EntityComponent(_LOGGER, HA_UPDATE, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    async_setup_profile_updates(hass, config_entry, add)
    await hass.async_block_till_done()
    assert not component.entities

    adapter.runtimes = {hub.uuid: hub}
    adapter.state = "connected"
    for callback in list(adapter.ready):
        callback()
    await hass.async_block_till_done()

    remaining = sorted(
        item.unique_id for item in registry.entities.values()
        if item.domain == "update" and item.platform == DOMAIN)
    assert remaining == [
        f"{DOMAIN}:hub1:sub1:update:profile",
        f"{DOMAIN}:hub1:update:profile",
    ]
    assert len(component.entities) == 2


def _runtime_v3(name, versions, abilities, uuid="u1"):
    data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
    data["modules"] = [
        {**module, "version": versions.get(module["name"], module["version"])}
        for module in data["modules"]
    ]
    compiled = compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"]["version"],
        source="test", digest=None, requires_engine=">=3.3", data=data),
        abilities)
    return DeviceRuntime(uuid, compiled)


async def test_mss310_v3_switch_entity_sends_and_reads_togglex(hass):
    device = _runtime_v3(
        "mss310_v4", {"meross.toggle": "3", "meross.energy": "3"},
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_SWITCH)
    switch = next(iter(component.entities))

    device.dispatch("Appliance.Control.ToggleX", "PUSH", {
        "togglex": [{"channel": 0, "onoff": 1}]})
    await hass.async_block_till_done()
    assert switch.is_on is True

    await switch.async_turn_off()
    assert adapter.sent[-1] == (
        "u1", "Appliance.Control.ToggleX", "SET",
        {"togglex": {"channel": 0, "onoff": 0}})


async def test_mss310_v3_energy_entities_follow_electricity_frames(hass):
    device = _runtime_v3(
        "mss310_v4", {"meross.toggle": "3", "meross.energy": "3"},
        ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"])
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_SENSOR)
    sensors = {item._spec.key: item for item in component.entities}

    device.dispatch("Appliance.Control.Electricity", "PUSH", {
        "channel": 0,
        "electricity": {
            "power": 1234, "voltage": 2301, "current": 536,
            "consumption": 5000,
        },
    })
    await hass.async_block_till_done()
    assert sensors["power"].native_value == pytest.approx(1.234)
    assert sensors["voltage"].native_value == pytest.approx(230.1)
    assert sensors["current"].native_value == pytest.approx(0.536)
    assert sensors["consumption"].native_value == pytest.approx(5.0)


async def test_garage_v3_cover_entity_uses_open_state_and_commands(hass):
    device = _runtime_v3(
        "garage_v4", {"meross.garage": "3"},
        ["Appliance.GarageDoor.State"])
    device.entities["door"].values["open"] = 0
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_COVER)
    entity = next(iter(component.entities))

    assert entity.is_closed is True
    device.dispatch("Appliance.GarageDoor.State", "PUSH", {
        "state": {"channel": 0, "open": 1}})
    await hass.async_block_till_done()
    assert entity.is_closed is False
    await entity.async_open_cover()
    assert adapter.sent[-1][3] == {"state": {"channel": 0, "open": 1}}
    await entity.async_close_cover()
    assert adapter.sent[-1][3] == {"state": {"channel": 0, "open": 0}}


async def test_hub_v3_online_binary_sensor_follows_state(hass):
    device = _runtime_v3(
        "msh300_v4", {"meross.hub": "3"},
        ["Appliance.System.Online"])
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_BINARY_SENSOR)
    entity = next(
        item for item in component.entities if item._spec.key == "online")

    device.dispatch("Appliance.System.Online", "PUSH", {
        "online": {"status": 1}})
    await hass.async_block_till_done()
    assert entity.is_on is True
    device.dispatch("Appliance.System.Online", "PUSH", {
        "online": {"status": 0}})
    await hass.async_block_till_done()
    assert entity.is_on is False


async def test_thermostat_v3_climate_entity_follows_mode_frame(hass):
    device = _runtime_v3(
        "mts200_v4", {"meross.thermostat": "3"},
        ["Appliance.Control.Thermostat.Mode"])
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_CLIMATE)
    entity = next(iter(component.entities))

    device.dispatch("Appliance.Control.Thermostat.Mode", "PUSH", {
        "mode": [{"channel": 0, "currentTemp": 210,
                  "targetTemp": 220, "mode": 1, "onoff": 1,
                  "min": 50, "max": 350}]})
    await hass.async_block_till_done()
    assert entity.current_temperature == pytest.approx(21.0)
    assert entity.target_temperature == pytest.approx(22.0)

    await entity.async_set_temperature(temperature=22.0)
    assert adapter.sent[-1][3]["mode"][0]["targetTemp"] == 220


async def test_activated_slim_profiles_create_ha_entities(hass):
    from homeassistant.helpers import entity_registry as er

    cases = (
        ("mss110_v4s", {"meross.toggle": "3"},
         ["Appliance.Control.ToggleX"], HA_SWITCH, {"switch"}),
        ("mss305_v4s", {"meross.toggle": "3", "meross.energy": "3"},
         ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"],
         HA_SENSOR, {"power", "voltage", "current"}),
        ("mss310_v4s", {"meross.toggle": "3", "meross.energy": "3"},
         ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"],
         HA_SENSOR, {"power", "voltage", "current", "consumption"}),
        ("mts200_v4s", {"meross.thermostat": "3"},
         ["Appliance.Control.Thermostat.Mode"], HA_CLIMATE, {"climate"}),
        ("mts300_v4s", {"meross.thermostat": "3"},
         ["Appliance.Control.Thermostat.Mode"], HA_CLIMATE, {"climate"}),
        ("garage_v4s", {"meross.garage": "3"},
         ["Appliance.GarageDoor.State"], HA_COVER, {"door"}),
        ("msh300_v4s", {"meross.hub": "3"},
         ["Appliance.System.Online"], HA_BINARY_SENSOR, {"online"}),
        ("mrs100_v4s", {},
         ["Appliance.RollerShutter.State",
          "Appliance.RollerShutter.Position", "Appliance.Control.Light"],
         HA_COVER, {"cover"}),
        ("msl610_v4s", {},
         ["Appliance.Control.Light", "Appliance.Control.ToggleX"],
         HA_LIGHT, {"light"}),
    )
    registry = er.async_get(hass)
    for name, versions, abilities, platform, expected in cases:
        device = _runtime_v3(name, versions, abilities, uuid=name)
        adapter = FakeAdapter(device)
        component = await setup_entities(hass, adapter, platform)
        entities = {item._spec.key: item for item in component.entities}
        assert expected <= set(entities), name
        for key in expected:
            entity = entities[key]
            spec = entity._spec
            assert entity.unique_id == calculate_id(
                spec.platform, device_internal_id(name), spec.channel or 0,
                list(spec.legacy_classifiers) or None), (name, key)
            entry = registry.async_get(entity.entity_id)
            assert entry is not None and entry.unique_id == entity.unique_id


async def test_toggle_array_payload_is_used_by_the_ha_entity(hass):
    data = yaml.safe_load(
        (FIXTURES / "mss110_v4s.yaml").read_text())
    toggle = next(
        module for module in data["modules"]
        if module["name"] == "meross.toggle")
    toggle.setdefault("options", {}).setdefault("capabilities", {})[
        "onoff"] = {"options": {"payload_shape": "array"}}
    compiled = compile_profile(ProfileMeta(
        id="test.toggle.array", version="1", source="test", digest=None,
        requires_engine=">=3.3", data=data), ["Appliance.Control.ToggleX"])
    device = DeviceRuntime("u1", compiled)
    adapter = FakeAdapter(device)
    component = await setup_entities(hass, adapter, HA_SWITCH)
    entity = next(iter(component.entities))

    await entity.async_turn_on()
    assert adapter.sent[-1] == (
        "u1", "Appliance.Control.ToggleX", "SET",
        {"togglex": [{"channel": 0, "onoff": 1}]})


async def test_ha_engine_upgrade_downgrade_reuses_the_same_entity(
        hass, monkeypatch):
    from homeassistant.helpers import entity_registry as er
    from custom_components.meross_local_cloud.profiles import (
        MatchContext, ProfileRegistry, match_profile,
    )
    from custom_components.meross_local_cloud.profiles import registry as mod

    def profile_entry(name):
        data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
        return {
            "id": data["profile"]["id"],
            "version": data["profile"].get("version"),
            "requires_engine": data["profile"].get("requires_engine"),
            "source": "bundled", "hash": "h", "profile": data,
        }

    entries = [
        profile_entry("mss310"),
        profile_entry("mss310_v4"),
        profile_entry("mss310_v4s"),
    ]
    abilities = ["Appliance.Control.ToggleX",
                 "Appliance.Control.Electricity"]

    def selected(version):
        monkeypatch.setattr(mod, "ENGINE_VERSION", version)
        registry = ProfileRegistry.from_catalog({
            "schema_version": 2,
            "revision": "rev1",
            "profiles": entries,
        })
        result = match_profile(
            registry,
            MatchContext(type="mss310",
                         abilities=frozenset(abilities)))
        assert result.profile is not None
        return result.profile

    async def add_switch(meta):
        compiled = compile_profile(meta, abilities)
        assert compiled.errors == []
        device = DeviceRuntime("u1", compiled)
        adapter = FakeAdapter(device)
        component = await setup_entities(hass, adapter, HA_SWITCH)
        entity = next(iter(component.entities))
        return component, entity

    registry = er.async_get(hass)
    component, slim = await add_switch(selected("3.3.0"))
    original_id = slim.entity_id
    original_unique = slim.unique_id
    await component.async_remove_entity(slim.entity_id)
    await hass.async_block_till_done()

    component, full = await add_switch(selected("3.2.0"))
    assert full.entity_id == original_id
    assert full.unique_id == original_unique
    await component.async_remove_entity(full.entity_id)
    await hass.async_block_till_done()

    component, schema = await add_switch(selected("3.2.0"))
    assert schema.entity_id == original_id
    assert schema.unique_id == original_unique
    matching = [
        item for item in registry.entities.values()
        if item.domain == "switch" and item.unique_id == original_unique
    ]
    assert len(matching) == 1


async def test_ha_engine_upgrade_downgrade_covers_all_slim_families(
        hass, monkeypatch):
    from homeassistant.helpers import entity_registry as er
    from custom_components.meross_local_cloud.profiles import (
        MatchContext, ProfileRegistry, match_profile,
    )
    from custom_components.meross_local_cloud.profiles import registry as mod

    def profile_entry(name):
        data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
        return {
            "id": data["profile"]["id"],
            "version": data["profile"].get("version"),
            "requires_engine": data["profile"].get("requires_engine"),
            "source": "bundled", "hash": "h", "profile": data,
        }

    cases = (
        ("mss", "mss110_v4", "mss110_v4s", "mss110",
         ["Appliance.Control.ToggleX"], HA_SWITCH, "switch"),
        ("mss305", "mss305_v4", "mss305_v4s", "mss305",
         ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"],
         HA_SENSOR, "power"),
        ("mss310", "mss310_v4", "mss310_v4s", "mss310",
         ["Appliance.Control.ToggleX", "Appliance.Control.Electricity"],
         HA_SENSOR, "power"),
        ("mts200", "mts200_v4", "mts200_v4s", "mts2",
         ["Appliance.Control.Thermostat.Mode"], HA_CLIMATE, "climate"),
        ("mts300", "mts300_v4", "mts300_v4s", "mts3",
         ["Appliance.Control.Thermostat.Mode"], HA_CLIMATE, "climate"),
        ("garage", "garage_v4", "garage_v4s", "msg",
         ["Appliance.GarageDoor.State"], HA_COVER, "door"),
        ("msh300", "msh300_v4", "msh300_v4s", "msh",
         ["Appliance.System.Online"], HA_BINARY_SENSOR, "online"),
        ("mrs100", "mrs100_v4", "mrs100_v4s", "mrs100",
         ["Appliance.RollerShutter.State",
          "Appliance.RollerShutter.Position", "Appliance.Control.Light"],
         HA_COVER, "cover"),
        ("msl610", "msl610_v4", "msl610_v4s", "msl610",
         ["Appliance.Control.Light", "Appliance.Control.ToggleX"],
         HA_LIGHT, "light"),
    )
    registry = er.async_get(hass)

    for schema_name, full_name, slim_name, device_type, abilities, platform, key in cases:
        entries = [
            profile_entry(schema_name),
            profile_entry(full_name),
            profile_entry(slim_name),
        ]

        def selected(version, catalog_entries):
            monkeypatch.setattr(mod, "ENGINE_VERSION", version)
            profile_registry = ProfileRegistry.from_catalog({
                "schema_version": 2,
                "revision": "rev1",
                "profiles": catalog_entries,
            })
            result = match_profile(
                profile_registry,
                MatchContext(
                    type=device_type, abilities=frozenset(abilities),
                    is_hub=device_type == "msh"))
            assert result.profile is not None, slim_name
            return result.profile

        async def add(meta):
            compiled = compile_profile(meta, abilities)
            assert compiled.errors == [], slim_name
            device = DeviceRuntime(slim_name, compiled)
            adapter = FakeAdapter(device)
            adapter._entry_id = slim_name
            component = await setup_entities(hass, adapter, platform)
            entity = next(
                item for item in component.entities
                if item._spec.key == key)
            return component, entity

        component, slim = await add(selected("3.3.0", entries))
        original_entity_id = slim.entity_id
        original_unique = slim.unique_id
        await component.async_remove_entity(slim.entity_id)
        await hass.async_block_till_done()

        component, full = await add(selected("3.2.0", entries))
        assert full.entity_id == original_entity_id, slim_name
        assert full.unique_id == original_unique, slim_name
        await component.async_remove_entity(full.entity_id)
        await hass.async_block_till_done()

        component, schema = await add(selected("3.2.0", entries[:1]))
        assert schema.entity_id == original_entity_id, slim_name
        assert schema.unique_id == original_unique, slim_name
        matching = [
            item for item in registry.entities.values()
            if item.unique_id == original_unique
        ]
        assert len(matching) == 1, slim_name


def test_broker_profile_sensor_uses_a_compact_summary():
    from custom_components.meross_local_cloud.broker_profile_sensor import (
        BrokerProfileSensor,
    )

    adapter = SimpleNamespace(summary=lambda: {
        "state": "connected",
        "engine_manifest": {
            "version": "3.3.0",
            "modules": [{"payload": "x" * 1000} for _ in range(30)],
            "capabilities": [{"payload": "x" * 1000} for _ in range(30)],
        },
        "clocks": {"device": {"state": "warning", "offset_s": 3.0}},
        "compile_errors": ["one", "two"],
        "runtime_errors": ["runtime"],
        "registry_errors": ["registry"],
        "skipped_profiles": [{"id": "skipped"}],
    })
    attributes = BrokerProfileSensor(adapter).extra_state_attributes

    assert "engine_manifest" not in attributes
    assert "clocks" not in attributes
    assert attributes["engine_manifest_version"] == "3.3.0"
    assert attributes["engine_modules"] == 30
    assert attributes["engine_capabilities"] == 30
    assert attributes["clock_devices"] == 1
    assert attributes["clocks_warning"] == 1
    assert attributes["compile_error_count"] == 2
    assert attributes["runtime_error_count"] == 1
    assert attributes["registry_error_count"] == 1
    assert attributes["skipped_profile_count"] == 1
    assert len(json.dumps(attributes, separators=(",", ":"))) < 16384

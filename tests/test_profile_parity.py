"""D5 parity: every shipped profile compiles and consumes a golden frame."""
from pathlib import Path

import pytest
import yaml

from custom_components.meross_local_cloud.profiles.compiler import (
    compile_profile,
    expand_channel_entities,
)
from custom_components.meross_local_cloud.profiles.models import ProfileMeta
from custom_components.meross_local_cloud.profiles.paths import substitute
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime

FIXTURES = Path(__file__).parent / "fixtures" / "profiles"
TOGGLE = "Appliance.Control.ToggleX"
LIGHT = "Appliance.Control.Light"
POSITION = "Appliance.RollerShutter.Position"
CONFIG = "Appliance.RollerShutter.Config"
ELECTRICITY = "Appliance.Control.Electricity"
FAN = "Appliance.Control.Fan"
THERMOSTAT = "Appliance.Control.Thermostat.Mode"
SPRAY = "Appliance.Control.Diffuser.Spray"
DIFFUSER_LIGHT = "Appliance.Control.Diffuser.Light"
SENSOR_LATEST_X = "Appliance.Control.Sensor.LatestX"
FILTER_NS = "Appliance.Control.FilterMaintenance"
ELECTRICITY_X = "Appliance.Control.ElectricityX"
SPRAY_CTL = "Appliance.Control.Spray"


def compiled(name):
    data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
    return compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None, requires_engine=None, data=data,
    ))


SIMPLE_CASES = {
    "mss310": [
        (TOGGLE, {"channel": 0, "togglex": [{"channel": 0, "onoff": 1}]},
         {"switch": {"onoff": 1}}),
        (ELECTRICITY, {"channel": 0, "electricity": {"power": 42}},
         {"power": {"value": 0.042}}),
    ],
    "mss": [
        (TOGGLE, {"channel": 0, "togglex": [{"channel": 0, "onoff": 1}]},
         {"switch": {"onoff": 1}}),
    ],
    "msl120": [
        (LIGHT, {"channel": 0, "light": {"onoff": 1, "luminance": 80}},
         {"light": {"onoff": 1, "brightness": 80}}),
    ],
    "msl": [
        (LIGHT, {"channel": 0, "light": {"onoff": 1, "rgb": 255}},
         {"light": {"onoff": 1, "rgb": 255}}),
    ],
    "mss5": [
        (LIGHT, {"channel": 0, "light": {"onoff": 1, "luminance": 40}},
         {"light": {"onoff": 1, "brightness": 40}}),
    ],
    "garage": [
        ("Appliance.GarageDoor.State",
         {"state": [{"channel": 0, "open": 0}]},
         {"door": {"open": 0}}),
    ],
    "mrs": [
        (POSITION, {"position": [{"channel": 0, "position": 60}]},
         {"cover": {"position": 60}}),
    ],
    "mrs100": [
        (POSITION, {"position": [{"channel": 0, "position": 60}]},
         {"cover": {"position": 60}}),
        (CONFIG, {"config": [{
            "channel": 0, "signalOpen": 45000, "signalClose": 50000}]},
         {"open_duration": {"value": 45.0},
          "close_duration": {"value": 50.0}}),
    ],
    "mts200": [
        (THERMOSTAT, {"mode": [{"channel": 0, "onoff": 1, "mode": 1,
                               "state": 1, "currentTemp": 177,
                               "targetTemp": 200, "min": 50, "max": 350}]},
         {"climate": {"current_temperature": 17.7,
                      "target_temperature": 20.0, "mode": 1}}),
    ],
    "mts300": [
        (THERMOSTAT, {"mode": [{"channel": 0, "onoff": 1, "mode": 1,
                               "state": 1, "currentTemp": 1770,
                               "targetTemp": 2000, "min": 500,
                               "max": 3500}]},
         {"climate": {"current_temperature": 17.7,
                      "target_temperature": 20.0,
                      "min_temp": 5.0, "max_temp": 35.0}}),
    ],
    "msxh0": [
        (SPRAY_CTL, {"spray": [{"channel": 0, "mode": 1}]},
         {"spray": {"onoff": True}, "spray_mode": {"value": 1}}),
        (SPRAY_CTL, {"spray": {"channel": 0, "mode": 0}},
         {"spray": {"onoff": False}, "spray_mode": {"value": 0}}),
        (LIGHT, {"channel": 0, "light": {"onoff": 1, "luminance": 50}},
         {"light": {"onoff": 1, "brightness": 50}}),
    ],
    "hp110": [
        (TOGGLE, {"channel": 0,
                  "togglex": [{"channel": 0, "onoff": 1}]},
         {"power": {"onoff": 1}}),
        (LIGHT, {"channel": 0, "light": {"onoff": 1, "luminance": 20}},
         {"light": {"onoff": 1, "brightness": 20}}),
    ],
    "map100": [
        (FAN, {"fan": [{"channel": 0, "speed": 1, "maxSpeed": 1}]},
         {"fan": {"speed": 1, "max_speed": 1}}),
        (FILTER_NS, {"filter": [{"channel": 0, "life": 73}]},
         {"filter": {"value": 73}}),
    ],
    "ms600": [
        (SENSOR_LATEST_X, {"latest": [{
            "channel": 0,
            "data": {"presence": [{"value": 2, "distance": 760,
                                   "times": 0}],
                     "light": [{"value": 24}]},
        }]}, {"presence": {"value": 2},
              "distance": {"value": 0.76},
              "illuminance": {"value": 24}}),
    ],
    "mfc": [
        (FAN, {"fan": [{"channel": 0, "speed": 2, "maxSpeed": 3}]},
         {"fan": {"speed": 2, "max_speed": 3}}),
    ],
    "mod": [
        (SPRAY, {"spray": {"channel": 0, "mode": 1}},
         {"spray": {"mode": 1}}),
        (DIFFUSER_LIGHT,
         {"channel": 0, "light": {"onoff": 1, "luminance": 50}},
         {"light": {"onoff": 1, "brightness": 50}}),
    ],
}


@pytest.mark.parametrize("name", sorted(SIMPLE_CASES))
def test_profile_golden_frames(name):
    profile = compiled(name)
    runtime = DeviceRuntime("u1", profile)

    for namespace, frame, expected in SIMPLE_CASES[name]:
        assert runtime.dispatch(namespace, "PUSH", frame) > 0
        for key, values in expected.items():
            assert runtime.entities[key].values.items() >= values.items()


def test_hub_profile_golden_frames():
    profile = compiled("msh300")
    runtime = DeviceRuntime("hub1", profile)
    templates = {template.name: template for template in profile.subdevices}
    runtime.add_subdevice("sub1", templates["ms100"])
    runtime.add_subdevice("sensor1", templates["ms130"])
    runtime.add_subdevice("valve1", templates["mts100"])
    runtime.add_subdevice("door1", templates["ms200"])
    runtime.add_subdevice("leak1", templates["ms400"])
    runtime.add_subdevice("smoke1", templates["gs559"])
    runtime.add_subdevice("mst1", templates["mst"])

    assert runtime.dispatch("Appliance.Hub.Sensor.TempHum", "PUSH", {
        "tempHum": [{"id": "sub1", "latestTemperature": 215,
                     "latestHumidity": 553, "voltage": 3000}],
    }) == 3
    assert runtime.dispatch("Appliance.Hub.Sensor.All", "PUSH", {
        "all": [{"id": "sensor1",
                 "temperature": {"latest": 215},
                 "humidity": {"latest": 553}}],
    }) == 2
    assert runtime.dispatch("Appliance.Hub.Mts100.All", "PUSH", {
        "all": [{"id": "valve1", "mode": {"state": 1},
                 "temperature": {"room": 44, "currentSet": 40,
                                 "heating": 1, "min": 10, "max": 70},
                 "togglex": {"onoff": 1}}],
    }) == 7
    assert runtime.dispatch("Appliance.Hub.Sensor.DoorWindow", "PUSH", {
        "doorWindow": [{"id": "door1", "status": 1}],
    }) == 1
    assert runtime.dispatch("Appliance.Hub.Sensor.WaterLeak", "PUSH", {
        "waterLeak": [{"id": "leak1", "latestWaterLeak": 1}],
    }) == 1
    assert runtime.dispatch("Appliance.Hub.Sensor.Smoke", "PUSH", {
        "smokeAlarm": [{"id": "smoke1", "status": 170,
                        "interConn": 0}],
    }) == 4
    assert runtime.dispatch("Appliance.Control.Water", "PUSH", {
        "control": [{"subId": "mst1", "onoff": 1, "dura": 1800}],
    }) == 1
    assert runtime.dispatch("Appliance.Config.DeviceCfg", "PUSH", {
        "config": [{"subId": "mst1", "mstCfg": {"dura": 1800}}],
    }) == 1
    assert runtime.dispatch("Appliance.Control.WaterEvent", "PUSH", {
        "waterEvent": [{"subId": "mst1", "wflow": 2}],
    }) == 1

    ms100 = runtime.subdevices["sub1"].entities
    assert ms100["temperature"].values["value"] == pytest.approx(21.5)
    assert ms100["humidity"].values["value"] == pytest.approx(55.3)
    assert ms100["voltage"].values["value"] == pytest.approx(3.0)
    assert runtime.subdevices["sensor1"].entities[
        "temperature"].values["value"] == pytest.approx(21.5)
    climate = runtime.subdevices["valve1"].entities["climate"].values
    assert climate["current_temperature"] == pytest.approx(22.0)
    assert climate["target_temperature"] == pytest.approx(20.0)
    smoke = runtime.subdevices["smoke1"].entities
    assert smoke["smoke"].values["value"] is False
    assert smoke["fault"].values["value"] is False
    assert smoke["muted"].values["value"] is False

    assert runtime.dispatch("Appliance.Hub.Sensor.Smoke", "PUSH", {
        "smokeAlarm": [{"id": "smoke1", "status": 27,
                        "interConn": 1}],
    }) == 4
    assert smoke["smoke"].values["value"] is True
    assert smoke["muted"].values["value"] is True
    assert smoke["interconnect"].values["value"] == 1

    mst = runtime.subdevices["mst1"].entities
    assert mst["watering"].values["onoff"] is True
    assert mst["duration"].values["value"] == 1800
    assert mst["water_flow"].values["value"] is True


def test_multisocket_profile_expands_and_selects_channels():
    profile = expand_channel_entities(compiled("mss425"), [0, 1, 2])
    runtime = DeviceRuntime("strip1", profile)

    assert set(profile.entities) == {"outlet_0", "outlet_1", "outlet_2"}

    assert runtime.dispatch(TOGGLE, "PUSH", {"togglex": [
        {"channel": 2, "onoff": 1},
        {"channel": 0, "onoff": 0},
    ]}) == 2
    assert runtime.entities["outlet_0"].values == {"onoff": 0}
    assert runtime.entities["outlet_2"].values == {"onoff": 1}
    assert runtime.entities["outlet_1"].values == {}

    command = profile.entities["outlet_1"].commands["turn_on"].payload
    assert command["channel"] == "$channel"
    assert substitute(command, {"channel": 1}) == {
        "channel": 1, "togglex": [{"channel": 1, "onoff": 1}]}


def test_mss425f_profile_defines_six_named_channels_with_object_commands():
    profile = compiled("mss425f")
    runtime = DeviceRuntime("strip1", profile)

    expected = {
        "outlet_1": (0, "Master"),
        "outlet_2": (1, "Outlet 1"),
        "outlet_3": (2, "Outlet 2"),
        "outlet_4": (3, "Outlet 3"),
        "outlet_5": (4, "Outlet 4"),
        "outlet_6": (5, "USB"),
    }
    assert set(profile.entities) == set(expected)
    for key, (channel, name) in expected.items():
        entity = profile.entities[key]
        assert entity.channel == channel
        assert entity.name == name
        assert entity.channel_template is False
        assert entity.state.channel == channel

    assert runtime.dispatch(TOGGLE, "PUSH", {"togglex": [
        {"channel": 0, "onoff": 1},
        {"channel": 2, "onoff": 0},
        {"channel": 5, "onoff": 1},
    ]}) == 3
    assert runtime.entities["outlet_1"].values == {"onoff": 1}
    assert runtime.entities["outlet_2"].values == {}
    assert runtime.entities["outlet_3"].values == {"onoff": 0}
    assert runtime.entities["outlet_6"].values == {"onoff": 1}

    for key, (channel, _name) in expected.items():
        for command, onoff in (("turn_on", 1), ("turn_off", 0)):
            payload = profile.entities[key].commands[command].payload
            assert "channel" not in payload
            assert payload["togglex"] == {
                "channel": "$channel", "onoff": onoff}
            assert substitute(payload, {"channel": channel}) == {
                "togglex": {"channel": channel, "onoff": onoff}}
    assert "GET" not in profile.namespaces[TOGGLE].methods
    assert "GETACK" not in profile.namespaces[TOGGLE].methods


def test_garage_profile_accepts_a_single_object_state():
    runtime = DeviceRuntime("g1", compiled("garage"))

    assert runtime.dispatch("Appliance.GarageDoor.State", "PUSH", {
        "state": {"channel": 0, "open": 1}}) == 1
    assert runtime.entities["door"].values == {"open": 1}


def test_em_profile_expands_sensors_per_channel():
    profile = expand_channel_entities(compiled("em"), [1, 2])
    runtime = DeviceRuntime("em1", profile)

    assert runtime.dispatch(ELECTRICITY_X, "PUSH", {"electricityx": [
        {"channel": 2, "power": 1200, "voltage": 230000,
         "current": 5200, "mConsume": 45000, "factor": 0.98},
        {"channel": 1, "power": 300, "voltage": 229000,
         "current": 1300, "mConsume": 12000, "factor": 0.95},
    ]}) == 10

    assert runtime.entities["power_1"].values["value"] == 0.3
    assert runtime.entities["voltage_2"].values["value"] == 230.0
    assert runtime.entities["current_2"].values["value"] == 5.2
    assert runtime.entities["consumption_2"].values["value"] == 45.0
    assert runtime.entities["power_factor_1"].values["value"] == 0.95


def test_compiled_specs_default_to_no_requirements():
    profile = compiled("mss")

    assert profile.entities["switch"].requires == ()
    assert profile.namespaces[TOGGLE].requires == ()


def test_compiled_profiles_use_no_behavior_modules_by_default():
    for name in ("mss", "mss310", "msl610", "mrs100"):
        assert compiled(name).modules == ()


def test_compiled_entity_identity_is_profile_independent():
    data = compiled("mss310")
    assert data.entities["switch"].uid == "switch:switch:0"
    for entity in data.entities.values():
        assert "meross.mss310" not in entity.uid


def test_compiled_profile_exposes_exception_records():
    data = compiled("mss310")
    assert hasattr(data, "exceptions")
    assert isinstance(data.exceptions, tuple)

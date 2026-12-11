"""Schema 4 roller-shutter capabilities."""
from __future__ import annotations

from dataclasses import replace

from .capabilities import CapabilityDefinition


def _field(path: str, scale: float | None = None) -> dict:
    return {"path": path, **({"scale": scale} if scale is not None else {})}


COVER_ROLLERSHUTTER = CapabilityDefinition(
    name="meross.cap.cover.rollershutter",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.RollerShutter.State",),
    consumes_namespaces=(
        "Appliance.RollerShutter.State",
        "Appliance.RollerShutter.Position",
    ),
    fields={"position": {"type": "number", "unit": "%"},
            "movement": {"type": "string"}},
    state={
        "namespace": "Appliance.RollerShutter.Position",
        "fields": {"position": _field("position[0].position")},
    },
    commands={
        "open": {"namespace": "Appliance.RollerShutter.Position",
                 "payload": {"position": {"channel": "$channel",
                                          "position": 100}}},
        "close": {"namespace": "Appliance.RollerShutter.Position",
                  "payload": {"position": {"channel": "$channel",
                                           "position": 0}}},
        "stop": {"namespace": "Appliance.RollerShutter.Position",
                 "payload": {"position": {"channel": "$channel",
                                          "position": -1}}},
        "set_position": {
            "namespace": "Appliance.RollerShutter.Position",
            "payload": {"position": {"channel": "$channel",
                                     "position": "$value"}},
        },
    },
    contract_semantics="roller shutter position and movement",
)

COVER_CONFIG = CapabilityDefinition(
    name="meross.cap.cover.config",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.RollerShutter.State",),
    consumes_namespaces=(
        "Appliance.RollerShutter.Config",
        "Appliance.RollerShutter.Adjust",
    ),
    fields={"open_duration": {"type": "number", "unit": "s"},
            "close_duration": {"type": "number", "unit": "s"}},
    state={
        "namespace": "Appliance.RollerShutter.Config",
        "fields": {
            "open_duration": _field("config[0].signalOpen", 0.001),
            "close_duration": _field("config[0].signalClose", 0.001),
        },
    },
    commands={
        "set_open_duration": {
            "namespace": "Appliance.RollerShutter.Config",
            "payload": {"config": {"channel": "$channel",
                                   "signalOpen": "$value"}},
            "value_scale": 1000,
        },
        "set_close_duration": {
            "namespace": "Appliance.RollerShutter.Config",
            "payload": {"config": {"channel": "$channel",
                                   "signalClose": "$value"}},
            "value_scale": 1000,
        },
        "calibrate": {
            "namespace": "Appliance.RollerShutter.Adjust",
            "payload": {"adjust": {"channel": "$channel", "value": 1}},
        },
    },
    contract_semantics="roller shutter config and calibration",
)

COVER_BACKLIGHT = CapabilityDefinition(
    name="meross.cap.light.backlight",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.Control.Light",),
    consumes_namespaces=("Appliance.Control.Light",),
    fields={"onoff": {"type": "boolean"},
            "brightness": {"type": "number", "unit": "%"}},
    state={
        "namespace": "Appliance.Control.Light",
        "fields": {"onoff": "light.onoff",
                   "brightness": "light.luminance"},
    },
    commands={
        "turn_on": {"namespace": "Appliance.Control.Light",
                    "payload": {"light": {"channel": "$channel", "onoff": 1,
                                          "luminance": 100, "capacity": 4}}},
        "turn_off": {"namespace": "Appliance.Control.Light",
                     "payload": {"light": {"channel": "$channel",
                                           "onoff": 0}}},
        "set_brightness": {
            "namespace": "Appliance.Control.Light",
            "payload": {"light": {"channel": "$channel", "onoff": 1,
                                  "luminance": "$value", "capacity": 4}},
        },
    },
    contract_semantics="roller shutter backlight",
)

_STATE_PAYLOAD = {
    "methods": ["GETACK", "PUSH"],
    "content": "state",
    "fields": {
        "channel": {"type": "integer"},
        "state": {"type": "integer"},
        "timestamp": {"type": "integer"},
        "stoppedBy": {"type": "integer"},
    },
}
_POSITION_PAYLOAD = {
    "methods": ["GETACK", "SETACK", "PUSH"],
    "content": "control",
    "fields": {
        "channel": {"type": "integer"},
        "position": {"type": "integer", "unit": "%"},
    },
}
_CONFIG_PAYLOAD = {
    "methods": ["SET", "SETACK", "PUSH"],
    "content": "config",
    "fields": {
        "channel": {"type": "integer"},
        "signalOpen": {"type": "integer", "unit": "ms"},
        "signalClose": {"type": "integer", "unit": "ms"},
        "autoAdjust": {"type": "integer"},
    },
}
_ADJUST_PAYLOAD = {
    "methods": ["SET", "SETACK", "PUSH"],
    "content": "control",
    "fields": {
        "channel": {"type": "integer"},
        "value": {"type": "integer"},
        "status": {"type": "integer"},
    },
}
_LIGHT_PAYLOAD = {
    "methods": ["SET", "SETACK", "PUSH"],
    "content": "control",
    "fields": {
        "channel": {"type": "integer"},
        "light": {
            "type": "object",
            "fields": {
                "channel": {"type": "integer"},
                "onoff": {"type": "integer"},
                "luminance": {"type": "integer", "unit": "%"},
                "capacity": {"type": "integer"},
            },
        },
    },
}

COVER_ROLLERSHUTTER_V2 = replace(
    COVER_ROLLERSHUTTER,
    version="2.0.0",
    movement={
        "namespace": "Appliance.RollerShutter.State",
        "channel": "$channel",
        "fields": {
            "movement": "state[0].state",
            "stopped_by": "state[0].stoppedBy",
        },
    },
    payloads={
        "Appliance.RollerShutter.State": _STATE_PAYLOAD,
        "Appliance.RollerShutter.Position": _POSITION_PAYLOAD,
    },
)
COVER_CONFIG_V2 = replace(
    COVER_CONFIG,
    version="2.0.0",
    state={
        "namespace": "Appliance.RollerShutter.Config",
        "scale": 0.001,
        "fields": {
            "open_duration": "config[0].signalOpen",
            "close_duration": "config[0].signalClose",
        },
    },
    payloads={
        "Appliance.RollerShutter.Config": _CONFIG_PAYLOAD,
        "Appliance.RollerShutter.Adjust": _ADJUST_PAYLOAD,
    },
)
COVER_BACKLIGHT_V2 = replace(
    COVER_BACKLIGHT,
    version="2.0.0",
    payloads={"Appliance.Control.Light": _LIGHT_PAYLOAD},
)

COVER_CAPABILITIES = (
    COVER_ROLLERSHUTTER, COVER_CONFIG, COVER_BACKLIGHT,
    COVER_ROLLERSHUTTER_V2, COVER_CONFIG_V2, COVER_BACKLIGHT_V2,
)

__all__ = [
    "COVER_BACKLIGHT",
    "COVER_BACKLIGHT_V2",
    "COVER_CAPABILITIES",
    "COVER_CONFIG",
    "COVER_CONFIG_V2",
    "COVER_ROLLERSHUTTER",
    "COVER_ROLLERSHUTTER_V2",
]

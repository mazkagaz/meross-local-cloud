"""Schema 4 roller-shutter capabilities."""
from __future__ import annotations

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

COVER_CAPABILITIES = (COVER_ROLLERSHUTTER, COVER_CONFIG, COVER_BACKLIGHT)

__all__ = [
    "COVER_BACKLIGHT",
    "COVER_CAPABILITIES",
    "COVER_CONFIG",
    "COVER_ROLLERSHUTTER",
]

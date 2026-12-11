"""Schema 4 garage-door capabilities."""
from __future__ import annotations

from dataclasses import replace as _replace

from .capabilities import CapabilityDefinition

GARAGE_DOOR = CapabilityDefinition(
    name="meross.cap.garage.door",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.GarageDoor.State",),
    consumes_namespaces=("Appliance.GarageDoor.State",),
    fields={"open": {"type": "boolean"}},
    state={
        "namespace": "Appliance.GarageDoor.State",
        "fields": {"open": "open"},
        "select_path": "state",
        "select_key": "channel",
    },
    commands={
        "open": {"namespace": "Appliance.GarageDoor.State",
                 "payload": {"state": {"channel": "$channel", "open": 1}}},
        "close": {"namespace": "Appliance.GarageDoor.State",
                  "payload": {"state": {"channel": "$channel", "open": 0}}},
    },
    contract_semantics="garage door open/close and state",
)

GARAGE_CONFIG = CapabilityDefinition(
    name="meross.cap.garage.config",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.GarageDoor.State",),
    consumes_namespaces=("Appliance.GarageDoor.MultipleConfig",),
    fields={"buzzer": {"type": "boolean"},
            "door_enable": {"type": "boolean"}},
    state={"namespace": "Appliance.GarageDoor.MultipleConfig",
           "fields": {"buzzer": "multipleConfig[0].buzzerEnable",
                      "door_enable": "multipleConfig[0].doorEnable"}},
    commands={
        "set_buzzer": {"namespace": "Appliance.GarageDoor.MultipleConfig",
                       "payload": {"multipleConfig": [{"channel": "$channel",
                                                       "buzzerEnable": "$value"}]}},
        "set_door_enable": {
            "namespace": "Appliance.GarageDoor.MultipleConfig",
            "payload": {"multipleConfig": [{"channel": "$channel",
                                            "doorEnable": "$value"}]},
        },
    },
    contract_semantics="garage door configuration",
)

GARAGE_CAPABILITIES = (GARAGE_DOOR, GARAGE_CONFIG)

__all__ = ["GARAGE_CAPABILITIES", "GARAGE_CONFIG", "GARAGE_DOOR"]



_DOOR_PAYLOAD = {
    "methods": ["GET", "GETACK", "PUSH"],
    "content": "state",
    "fields": {
        "state": {
            "type": "object",
            "fields": {
                "channel": {"type": "integer"},
                "open": {"type": "integer", "values": {0: "closed", 1: "open"}},
                "lmTime": {"type": "integer"},
                "execute": {"type": "integer"},
            },
        },
    },
}
_CONFIG_PAYLOAD = {
    "methods": ["GET", "SET", "GETACK", "SETACK", "PUSH"],
    "content": "config",
    "fields": {
        "config": {
            "type": "array",
            "items": {
                "type": "object",
                "fields": {
                    "channel": {"type": "integer"},
                    "doorEnable": {"type": "integer"},
                    "timestamp": {"type": "integer"},
                    "timestampMs": {"type": "integer"},
                    "doorCloseDuration": {"type": "integer"},
                    "doorOpenDuration": {"type": "integer"},
                    "signalClose": {"type": "integer"},
                    "signalOpen": {"type": "integer"},
                    "buzzerEnable": {"type": "integer"},
                },
            },
        },
    },
}
_CONFIG_STATE = {
    "namespace": "Appliance.GarageDoor.MultipleConfig",
    "select_path": "config",
    "select_key": "channel",
    "fields": {
        "buzzer": "buzzerEnable",
        "door_enable": "doorEnable",
    },
}
_CONFIG_COMMANDS = {
    "set_buzzer": {
        "namespace": "Appliance.GarageDoor.MultipleConfig",
        "payload": {"config": [{"channel": "$channel",
                                "buzzerEnable": "$value"}]},
    },
    "set_door_enable": {
        "namespace": "Appliance.GarageDoor.MultipleConfig",
        "payload": {"config": [{"channel": "$channel",
                                "doorEnable": "$value"}]},
    },
}

GARAGE_DOOR_V2 = _replace(
    GARAGE_DOOR, version="2.0.0",
    payloads={"Appliance.GarageDoor.State": _DOOR_PAYLOAD})
GARAGE_CONFIG_V2 = _replace(
    GARAGE_CONFIG, version="2.0.0",
    state=_CONFIG_STATE,
    commands=_CONFIG_COMMANDS,
    payloads={"Appliance.GarageDoor.MultipleConfig": _CONFIG_PAYLOAD})

GARAGE_CAPABILITIES = (
    GARAGE_DOOR, GARAGE_CONFIG, GARAGE_DOOR_V2, GARAGE_CONFIG_V2)

__all__ += ["GARAGE_DOOR_V2", "GARAGE_CONFIG_V2"]

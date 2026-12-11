"""Schema 4 thermostat capabilities."""
from __future__ import annotations

from dataclasses import replace as _replace

from .capabilities import CapabilityDefinition

THERMOSTAT_MODE = CapabilityDefinition(
    name="meross.cap.thermostat.mode",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.Control.Thermostat.Mode",),
    consumes_namespaces=("Appliance.Control.Thermostat.Mode",),
    fields={
        "current_temperature": {"type": "number", "unit": "°C"},
        "target_temperature": {"type": "number", "unit": "°C"},
        "mode": {"type": "integer"},
        "onoff": {"type": "integer"},
    },
    state={
        "namespace": "Appliance.Control.Thermostat.Mode",
        "fields": {
            "current_temperature": "mode[0].currentTemp",
            "target_temperature": "mode[0].targetTemp",
            "mode": "mode[0].mode",
            "onoff": "mode[0].onoff",
            "state": "mode[0].state",
            "min_temp": "mode[0].min",
            "max_temp": "mode[0].max",
        },
    },
    commands={
        "turn_on": {"namespace": "Appliance.Control.Thermostat.Mode",
                    "payload": {"mode": [{"channel": "$channel",
                                          "onoff": 1}]}},
        "turn_off": {"namespace": "Appliance.Control.Thermostat.Mode",
                     "payload": {"mode": [{"channel": "$channel",
                                           "onoff": 0}]}},
        "set_temperature": {
            "namespace": "Appliance.Control.Thermostat.Mode",
            "payload": {"mode": [{"channel": "$channel",
                                  "targetTemp": "$value"}]},
        },
    },
    contract_semantics="thermostat mode and target temperature",
)

THERMOSTAT_SCHEDULE = CapabilityDefinition(
    name="meross.cap.thermostat.schedule",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.Control.Thermostat.Mode",),
    consumes_namespaces=(
        "Appliance.Control.Thermostat.Schedule",
        "Appliance.Control.Thermostat.ScheduleB",
    ),
    fields={"schedule": {"type": "object"}},
    state={"namespace": "Appliance.Control.Thermostat.Schedule",
           "fields": {"schedule": "schedule"}},
    contract_semantics="thermostat weekly schedule runtime",
)

THERMOSTAT_CAPABILITIES = (THERMOSTAT_MODE, THERMOSTAT_SCHEDULE)

__all__ = ["THERMOSTAT_CAPABILITIES", "THERMOSTAT_MODE",
           "THERMOSTAT_SCHEDULE"]



_MODE_PAYLOAD = {
    "methods": ["GET", "SET", "GETACK", "SETACK", "PUSH"],
    "content": "control",
    "fields": {
        "mode": {
            "type": "array",
            "items": {
                "type": "object",
                "fields": {
                    "channel": {"type": "integer"},
                    "onoff": {"type": "integer", "values": {0: False, 1: True}},
                    "mode": {"type": "integer"},
                    "state": {"type": "integer"},
                    "currentTemp": {"type": "integer", "unit": "°C"},
                    "targetTemp": {"type": "integer", "unit": "°C"},
                    "min": {"type": "integer"},
                    "max": {"type": "integer"},
                },
            },
        },
    },
}
_SCHEDULE_FIELDS = {
    day: {"type": "array", "items": {
        "type": "array", "items": {"type": "integer"}}}
    for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
}
_SCHEDULE_PAYLOAD = {
    "methods": ["GET", "SET", "GETACK", "SETACK", "PUSH"],
    "content": "control",
    "fields": _SCHEDULE_FIELDS,
}

THERMOSTAT_MODE_V2 = _replace(
    THERMOSTAT_MODE, version="2.0.0",
    payloads={"Appliance.Control.Thermostat.Mode": _MODE_PAYLOAD})
THERMOSTAT_SCHEDULE_V2 = _replace(
    THERMOSTAT_SCHEDULE, version="2.0.0",
    payloads={
        "Appliance.Control.Thermostat.Schedule": _SCHEDULE_PAYLOAD,
        "Appliance.Control.Thermostat.ScheduleB": _SCHEDULE_PAYLOAD,
    })

THERMOSTAT_CAPABILITIES = (
    THERMOSTAT_MODE, THERMOSTAT_SCHEDULE,
    THERMOSTAT_MODE_V2, THERMOSTAT_SCHEDULE_V2,
)

__all__ += ["THERMOSTAT_MODE_V2", "THERMOSTAT_SCHEDULE_V2"]

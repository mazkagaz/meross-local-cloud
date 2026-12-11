"""Schema 4 thermostat capabilities."""
from __future__ import annotations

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

"""Schema 4 thermostat entity module."""
from __future__ import annotations

from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    EntityModuleBuildContext,
    EntityModuleDefinition,
    EntityTemplate,
    ModuleBuild,
)
from .family_helpers import raw_identity
from .thermostat import THERMOSTAT_MODULE
from .thermostat_caps import THERMOSTAT_MODE, THERMOSTAT_SCHEDULE


def _build_thermostat(context: EntityModuleBuildContext) -> ModuleBuild:
    if "climate" not in context.identities:
        return ModuleBuild()
    family = context.options.get("family", "mts200")
    scale = 0.01 if family == "mts300" else 0.1
    raw = raw_identity(context, "climate", "climate")
    raw["capabilities"] = {
        "hvac_modes": ["off", "heat", "cool", "auto"],
        "min_temp": 5,
        "max_temp": 35,
        "temp_step": 0.5,
    }
    raw["state"] = {
        "namespace": "Appliance.Control.Thermostat.Mode",
        "channel": "$channel",
        "fields": {
            "current_temperature": {
                "path": "mode[0].currentTemp", "scale": scale},
            "target_temperature": {
                "path": "mode[0].targetTemp", "scale": scale},
            "mode": "mode[0].mode",
            "onoff": "mode[0].onoff",
            "state": "mode[0].state",
            "min_temp": {"path": "mode[0].min", "scale": scale},
            "max_temp": {"path": "mode[0].max", "scale": scale},
        },
    }
    raw["commands"] = {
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
            "value_scale": 10 if family != "mts300" else 100,
        },
    }
    return ModuleBuild(entities=(raw,))


THERMOSTAT_ENTITY_MODULE = EntityModuleDefinition(
    name="meross.thermostat",
    version="2",
    min_engine=">=3.2",
    entities=(EntityTemplate(
        key="climate", platform="climate",
        defaults={
            "name": "Thermostat",
            "capabilities": {
                "hvac_modes": ["off", "heat", "cool", "auto"],
                "min_temp": 5, "max_temp": 35, "temp_step": 0.5,
            },
        }),),
    composes=(
        CapabilityGroup("mode", (CapabilityCandidate(
            name=THERMOSTAT_MODE.name, range="^1", priority=10),)),
        CapabilityGroup("schedule", (CapabilityCandidate(
            name=THERMOSTAT_SCHEDULE.name, range="^1", priority=10),)),
    ),
    options_schema={
        "type": "object",
        "properties": {
            "family": {"type": "string", "enum": ["mts200", "mts300"]},
            "channel": {"type": "integer"},
        },
        "required": ["family"],
        "additionalProperties": True,
    },
    runtime="thermostat_runtime@2",
    builder=_build_thermostat,
    runtime_fn=THERMOSTAT_MODULE.runtime,
)

__all__ = ["THERMOSTAT_ENTITY_MODULE"]

"""Schema 4 thermostat entity module."""
from __future__ import annotations

from dataclasses import replace as _replace

from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    CommandBinding,
    EntityModuleBuildContext,
    EntityModuleDefinition,
    EntityTemplate,
    FieldBinding,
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



def _thermostat_transform(plan, options):
    family = options.get("family", "mts200")
    scale = 0.01 if family == "mts300" else 0.1
    command_scale = 100 if family == "mts300" else 10
    if plan.state is not None:
        fields = {
            name: _replace(field, scale=scale)
            if name in ("current_temperature", "target_temperature",
                        "min_temp", "max_temp")
            else field
            for name, field in plan.state.fields.items()
        }
        state = _replace(plan.state, fields=fields)
    else:
        state = None
    commands = dict(plan.commands)
    if "set_temperature" in commands:
        commands["set_temperature"] = _replace(
            commands["set_temperature"], value_scale=command_scale)
    return _replace(plan, state=state, commands=commands)


THERMOSTAT_ENTITY_MODULE_V3 = EntityModuleDefinition(
    name="meross.thermostat",
    version="3",
    min_engine=">=3.3",
    entities=(
        EntityTemplate(
            key="climate", platform="climate",
            defaults={
                "name": "Thermostat",
                "capabilities": {
                    "hvac_modes": ["off", "heat", "cool", "auto"],
                    "min_temp": 5, "max_temp": 35, "temp_step": 0.5,
                },
            },
            state=(
                FieldBinding("mode", "current_temperature",
                             "current_temperature"),
                FieldBinding("mode", "target_temperature",
                             "target_temperature"),
                FieldBinding("mode", "mode", "mode"),
                FieldBinding("mode", "onoff", "onoff"),
                FieldBinding("mode", "state", "state"),
                FieldBinding("mode", "min_temp", "min_temp"),
                FieldBinding("mode", "max_temp", "max_temp"),
            ),
            commands=(
                CommandBinding("mode", "turn_on"),
                CommandBinding("mode", "turn_off"),
                CommandBinding("mode", "set_temperature"),
            ),
        ),
    ),
    composes=(
        CapabilityGroup("mode", (CapabilityCandidate(
            name="meross.cap.thermostat.mode", range="^2", priority=10),)),
        CapabilityGroup("schedule", (CapabilityCandidate(
            name="meross.cap.thermostat.schedule", range="^2",
            priority=10),)),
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
    plan_transform=_thermostat_transform,
    runtime_fn=THERMOSTAT_MODULE.runtime,
)

__all__ = ["THERMOSTAT_ENTITY_MODULE", "THERMOSTAT_ENTITY_MODULE_V3"]

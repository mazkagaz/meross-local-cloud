"""Built-in thermostat behavior module.

The first version covers the common Thermostat.Mode climate entity. It keeps
the profile as owner of the namespace and polling; configuration and schedules
will be added only after their captures are validated.
"""
from __future__ import annotations

from typing import Any, Mapping

from .models import (
    CommandSpec,
    EntitySpec,
    FieldSpec,
    NamespaceSpec,
    StateSpec,
)
from .modules import CompileContext, ModuleDefinition

THERMOSTAT_MODULE_NAME = "meross.thermostat"
THERMOSTAT_MODULE_VERSION = "1"
MODE_NS = "Appliance.Control.Thermostat.Mode"

THERMOSTAT_OPTIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "family": {"type": "string", "enum": ["mts200", "mts300"]},
        "channel": {"type": "integer"},
        "configuration": {"type": "boolean"},
        "diagnostics": {"type": "boolean"},
    },
    "required": ["family"],
    "additionalProperties": False,
}

_FAMILY_SCALE = {
    "mts200": (0.1, 10),
    "mts300": (0.01, 100),
}


def _field(path: str, scale: float | None = None) -> FieldSpec:
    return FieldSpec(path=path, scale=scale)


def _field_at(path: str, scale: float | None = None,
              on_values: tuple | None = None) -> FieldSpec:
    return FieldSpec(path=path, scale=scale, on_values=on_values)


def _ensure_namespace(context: CompileContext, namespace: str,
                      fields: dict) -> None:
    if namespace not in context.compiled.namespaces:
        context.add_namespace(NamespaceSpec(
            namespace=namespace,
            methods=("GET", "SET", "GETACK", "SETACK", "PUSH"),
            content="config",
            fields=fields,
        ))


def _number(context: CompileContext, key: str, namespace: str,
            payload_key: str, path: str, scale: float, value_scale: float,
            min_value: float, max_value: float) -> None:
    context.add_entity(EntitySpec(
        uid="ignored",
        key=key,
        platform="number",
        name=key.replace("_", " ").title(),
        min_value=min_value,
        max_value=max_value,
        step=0.5,
        entity_category="config",
        state=StateSpec(namespace=namespace,
                        fields={"value": _field_at(path, scale)}),
        commands={
            "set_value": CommandSpec(
                namespace=namespace,
                payload={payload_key: [{
                    "channel": 0, "value": "$value"}]},
                value_scale=value_scale,
            ),
        },
    ))


def _compile_thermostat(context: CompileContext,
                        options: Mapping[str, Any]) -> None:
    family = options.get("family")
    if family not in _FAMILY_SCALE:
        context.error(f"unsupported thermostat family {family!r}")
        return
    if context.require_namespace(MODE_NS) is None:
        return
    channel = options.get("channel", 0)
    if not isinstance(channel, int) or isinstance(channel, bool) or channel < 0:
        context.error("thermostat channel must be a non-negative integer")
        return
    scale, value_scale = _FAMILY_SCALE[family]
    context.add_entity(EntitySpec(
        uid="ignored",
        key="climate",
        platform="climate",
        channel=channel,
        name="Thermostat",
        capabilities={
            "hvac_modes": ["off", "heat", "cool", "auto"],
            "min_temp": 5,
            "max_temp": 35,
            "temp_step": 0.5,
        },
        state=StateSpec(
            namespace=MODE_NS,
            channel=channel,
            fields={
                "current_temperature": _field(
                    "mode[0].currentTemp", scale),
                "target_temperature": _field(
                    "mode[0].targetTemp", scale),
                "mode": _field("mode[0].mode"),
                "onoff": _field("mode[0].onoff"),
                "state": _field("mode[0].state"),
                "min_temp": _field("mode[0].min", scale),
                "max_temp": _field("mode[0].max", scale),
            },
        ),
        commands={
            "turn_on": CommandSpec(
                namespace=MODE_NS,
                payload={"mode": [{"channel": channel, "onoff": 1}]},
            ),
            "turn_off": CommandSpec(
                namespace=MODE_NS,
                payload={"mode": [{"channel": channel, "onoff": 0}]},
            ),
            "set_temperature": CommandSpec(
                namespace=MODE_NS,
                payload={"mode": [{"channel": channel,
                                   "targetTemp": "$value"}]},
                value_scale=value_scale,
            ),
        },
    ))
    if options.get("configuration"):
        calibration_ns = "Appliance.Control.Thermostat.Calibration"
        _ensure_namespace(context, calibration_ns, {
            "calibration": {"type": "array", "items": {"type": "object", "fields": {
                "channel": {"type": "integer"},
                "value": {"type": "integer"},
                "min": {"type": "integer"},
                "max": {"type": "integer"},
            }}},
        })
        _number(context, "calibration", calibration_ns, "calibration",
                "calibration[0].value", scale, value_scale, -5, 5)
        deadzone_ns = "Appliance.Control.Thermostat.DeadZone"
        _ensure_namespace(context, deadzone_ns, {
            "deadZone": {"type": "array", "items": {"type": "object", "fields": {
                "channel": {"type": "integer"},
                "value": {"type": "integer"},
                "min": {"type": "integer"},
                "max": {"type": "integer"},
            }}},
        })
        _number(context, "dead_zone", deadzone_ns, "deadZone",
                "deadZone[0].value", scale, value_scale, 0.5, 5)
    if options.get("diagnostics"):
        window_ns = "Appliance.Control.Thermostat.WindowOpened"
        _ensure_namespace(context, window_ns, {
            "windowOpened": {"type": "array", "items": {"type": "object", "fields": {
                "channel": {"type": "integer"},
                "status": {"type": "integer"},
            }}},
        })
        context.add_entity(EntitySpec(
            uid="ignored",
            key="window",
            platform="binary_sensor",
            name="Window",
            device_class="window",
            entity_category="diagnostic",
            state=StateSpec(
                namespace=window_ns,
                fields={"value": _field_at(
                    "windowOpened[0].status", on_values=(1,))},
            ),
        ))


THERMOSTAT_MODULE = ModuleDefinition(
    name=THERMOSTAT_MODULE_NAME,
    version=THERMOSTAT_MODULE_VERSION,
    min_engine=">=2.8.0",
    options_schema=THERMOSTAT_OPTIONS_SCHEMA,
    compile_fn=_compile_thermostat,
)

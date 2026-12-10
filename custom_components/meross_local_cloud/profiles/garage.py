"""Built-in garage-door configuration module."""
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

GARAGE_MODULE_NAME = "meross.garage"
GARAGE_MODULE_VERSION = "1"
CONFIG_NS = "Appliance.GarageDoor.MultipleConfig"
GARAGE_OPTIONS_SCHEMA = {
    "type": "object",
    "properties": {"configuration": {"type": "boolean"}},
    "additionalProperties": False,
}


def _field(path: str, scale: float | None = None,
           on_values: tuple | None = None) -> FieldSpec:
    return FieldSpec(path=path, scale=scale, on_values=on_values)


def _ensure_config_namespace(context: CompileContext) -> None:
    if CONFIG_NS not in context.compiled.namespaces:
        context.add_namespace(NamespaceSpec(
            namespace=CONFIG_NS,
            methods=("GET", "SET", "GETACK", "SETACK", "PUSH"),
            content="config",
            fields={"multipleConfig": {"type": "array"}},
        ))


def _switch(context: CompileContext, key: str, field: str,
            name: str) -> None:
    context.add_entity(EntitySpec(
        uid="ignored",
        key=key,
        platform="switch",
        name=name,
        entity_category="config",
        state=StateSpec(
            namespace=CONFIG_NS,
            fields={"onoff": _field(
                f"multipleConfig[0].{field}", on_values=(1,))},
        ),
        commands={
            "turn_on": CommandSpec(
                namespace=CONFIG_NS,
                payload={"multipleConfig": [{"channel": 0, field: 1}]},
            ),
            "turn_off": CommandSpec(
                namespace=CONFIG_NS,
                payload={"multipleConfig": [{"channel": 0, field: 0}]},
            ),
        },
    ))


def _number(context: CompileContext, key: str, field: str, name: str) -> None:
    context.add_entity(EntitySpec(
        uid="ignored",
        key=key,
        platform="number",
        name=name,
        entity_category="config",
        unit="s",
        min_value=1,
        max_value=60,
        step=1,
        state=StateSpec(
            namespace=CONFIG_NS,
            fields={"value": _field(
                f"multipleConfig[0].{field}", scale=0.001)},
        ),
        commands={
            "set_value": CommandSpec(
                namespace=CONFIG_NS,
                payload={"multipleConfig": [{"channel": 0, field: "$value"}]},
                value_scale=1000,
            ),
        },
    ))


def _compile_garage(context: CompileContext,
                    options: Mapping[str, Any]) -> None:
    if not options.get("configuration"):
        return
    _ensure_config_namespace(context)
    _switch(context, "buzzer", "buzzerEnable", "Buzzer")
    _switch(context, "door_enable", "doorEnable", "Door enabled")
    _number(context, "signal_duration", "signalDuration",
            "Signal duration")
    _number(context, "door_open_duration", "doorOpenDuration",
            "Door open duration")
    _number(context, "door_close_duration", "doorCloseDuration",
            "Door close duration")


GARAGE_MODULE = ModuleDefinition(
    name=GARAGE_MODULE_NAME,
    version=GARAGE_MODULE_VERSION,
    min_engine=">=2.8.0",
    options_schema=GARAGE_OPTIONS_SCHEMA,
    compile_fn=_compile_garage,
)

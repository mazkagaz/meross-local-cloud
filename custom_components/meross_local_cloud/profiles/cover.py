"""Built-in roller-shutter configuration module."""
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

COVER_MODULE_NAME = "meross.cover"
COVER_MODULE_VERSION = "1"
CONFIG_NS = "Appliance.RollerShutter.Config"
ADJUST_NS = "Appliance.RollerShutter.Adjust"
COVER_OPTIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "configuration": {"type": "boolean"},
        "signal_durations": {"type": "boolean"},
        "adjust": {"type": "boolean"},
    },
    "additionalProperties": False,
}


def _compile_cover(context: CompileContext,
                   options: Mapping[str, Any]) -> None:
    if not options.get("configuration"):
        return
    if CONFIG_NS not in context.compiled.namespaces:
        context.add_namespace(NamespaceSpec(
            namespace=CONFIG_NS,
            methods=("SET", "SETACK", "PUSH"),
            content="config",
            fields={"config": {"type": "array"}},
        ))
    context.add_entity(EntitySpec(
        uid="ignored",
        key="auto_adjust",
        platform="switch",
        name="Automatic adjustment",
        entity_category="config",
        state=StateSpec(
            namespace=CONFIG_NS,
            fields={"onoff": FieldSpec(
                path="config[0].autoAdjust", on_values=(1,))},
        ),
        commands={
            "turn_on": CommandSpec(
                namespace=CONFIG_NS,
                payload={"config": {"channel": 0, "autoAdjust": 1}},
            ),
            "turn_off": CommandSpec(
                namespace=CONFIG_NS,
                payload={"config": {"channel": 0, "autoAdjust": 0}},
            ),
        },
    ))
    if options.get("signal_durations"):
        for key, field, name in (
                ("signal_open", "signalOpen", "Open signal duration"),
                ("signal_close", "signalClose", "Close signal duration")):
            context.add_entity(EntitySpec(
                uid="ignored", key=key, platform="number",
                name=name, entity_category="config",
                unit="s", min_value=1, max_value=60, step=1,
                state=StateSpec(
                    namespace=CONFIG_NS,
                    fields={"value": FieldSpec(
                        path=f"config[0].{field}", scale=0.001)},
                ),
                commands={"set_value": CommandSpec(
                    namespace=CONFIG_NS,
                    payload={"config": {"channel": 0, field: "$value"}},
                    value_scale=1000,
                )},
            ))
    if options.get("adjust"):
        if ADJUST_NS not in context.compiled.namespaces:
            context.add_namespace(NamespaceSpec(
                namespace=ADJUST_NS, methods=("SET", "SETACK", "PUSH"),
                content="control", fields={"adjust": {"type": "array"}},
            ))
        context.add_entity(EntitySpec(
            uid="ignored", key="adjust", platform="button",
            name="Adjust", entity_category="config",
            commands={"press": CommandSpec(
                namespace=ADJUST_NS,
                payload={"adjust": {"channel": 0, "value": 1}},
            )},
        ))


COVER_MODULE = ModuleDefinition(
    name=COVER_MODULE_NAME,
    version=COVER_MODULE_VERSION,
    min_engine=">=2.8.0",
    options_schema=COVER_OPTIONS_SCHEMA,
    compile_fn=_compile_cover,
)

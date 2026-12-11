"""Schema 4 toggle entity module."""
from __future__ import annotations

from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    CommandBinding,
    EntityModuleDefinition,
    EntityTemplate,
    FieldBinding,
)

TOGGLE_MODULE = EntityModuleDefinition(
    name="meross.toggle",
    version="2",
    min_engine=">=3.0",
    entities=(
        EntityTemplate(key="switch", platform="switch", field="onoff", state_key="onoff"),
    ),
    composes=(
        CapabilityGroup(
            group="onoff",
            candidates=(
                CapabilityCandidate(
                    name="meross.cap.onoff.togglex", range="^1", priority=20),
            ),
        ),
    ),
    options_schema={
        "type": "object",
        "properties": {
            "entity": {"type": "string"},
            "capabilities": {"type": "object"},
        },
        "additionalProperties": True,
    },
    runtime="toggle_runtime@1",
)

TOGGLE_MODULE_V3 = EntityModuleDefinition(
    name="meross.toggle",
    version="3",
    min_engine=">=3.3",
    entities=(
        EntityTemplate(
            key="switch", platform="switch", expose_capabilities=True,
            state=(FieldBinding("onoff", "onoff", "onoff"),),
            commands=(
                CommandBinding("onoff", "turn_on"),
                CommandBinding("onoff", "turn_off"),
            ),
        ),
    ),
    composes=(
        CapabilityGroup(
            group="onoff",
            candidates=(
                CapabilityCandidate(
                    name="meross.cap.onoff.togglex", range="^2", priority=20),
            ),
        ),
    ),
    options_schema={
        "type": "object",
        "properties": {
            "entity": {"type": "string"},
            "capabilities": {"type": "object"},
        },
        "additionalProperties": True,
    },
    runtime="toggle_runtime@1",
)

__all__ = ["TOGGLE_MODULE", "TOGGLE_MODULE_V3"]

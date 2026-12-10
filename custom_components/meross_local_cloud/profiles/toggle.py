"""Schema 4 toggle entity module."""
from __future__ import annotations

from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    EntityModuleDefinition,
    EntityTemplate,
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

__all__ = ["TOGGLE_MODULE"]

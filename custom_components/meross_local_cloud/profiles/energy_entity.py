"""Schema 4 energy entity module."""
from __future__ import annotations

from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    EntityModuleDefinition,
    EntityTemplate,
    FieldBinding,
)

ENERGY_ENTITY_MODULE = EntityModuleDefinition(
    name="meross.energy",
    version="2",
    min_engine=">=3.1",
    entities=(
        EntityTemplate(
            key="power", platform="sensor", field="power",
            defaults={"device_class": "power", "unit": "W"}),
        EntityTemplate(
            key="voltage", platform="sensor", field="voltage",
            defaults={"device_class": "voltage", "unit": "V"}),
        EntityTemplate(
            key="current", platform="sensor", field="current",
            defaults={"device_class": "current", "unit": "A"}),
        EntityTemplate(
            key="consumption", platform="sensor", field="consumption",
            optional=True,
            defaults={"device_class": "energy", "unit": "kWh"}),
    ),
    composes=(
        CapabilityGroup(
            group="electricity",
            candidates=(
                CapabilityCandidate(
                    name="meross.cap.energy.electricityx", range="^1",
                    priority=20),
                CapabilityCandidate(
                    name="meross.cap.energy.electricity", range="^1",
                    priority=10),
            ),
        ),
    ),
    options_schema={
        "type": "object",
        "properties": {
            "entities": {"type": "object"},
            "capabilities": {"type": "object"},
        },
        "additionalProperties": True,
    },
    runtime="energy_runtime@2",
)

ENERGY_ENTITY_MODULE_V3 = EntityModuleDefinition(
    name="meross.energy",
    version="3",
    min_engine=">=3.3",
    entities=(
        EntityTemplate(
            key="power", platform="sensor",
            defaults={"device_class": "power", "unit": "W"},
            state=(FieldBinding("electricity", "power", "value"),)),
        EntityTemplate(
            key="voltage", platform="sensor",
            defaults={"device_class": "voltage", "unit": "V"},
            state=(FieldBinding("electricity", "voltage", "value"),)),
        EntityTemplate(
            key="current", platform="sensor",
            defaults={"device_class": "current", "unit": "A"},
            state=(FieldBinding("electricity", "current", "value"),)),
        EntityTemplate(
            key="consumption", platform="sensor", optional=True,
            defaults={"device_class": "energy", "unit": "kWh"},
            state=(FieldBinding("electricity", "consumption", "value"),)),
    ),
    composes=(
        CapabilityGroup(
            group="electricity",
            candidates=(
                CapabilityCandidate(
                    name="meross.cap.energy.electricityx", range="^2",
                    priority=20),
                CapabilityCandidate(
                    name="meross.cap.energy.electricity", range="^2",
                    priority=10),
            ),
        ),
    ),
    options_schema={
        "type": "object",
        "properties": {
            "entities": {"type": "object"},
            "capabilities": {"type": "object"},
        },
        "additionalProperties": True,
    },
    runtime="energy_runtime@2",
)

__all__ = ["ENERGY_ENTITY_MODULE", "ENERGY_ENTITY_MODULE_V3"]

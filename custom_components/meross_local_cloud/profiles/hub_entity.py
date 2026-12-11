"""Schema 4 hub entity module."""
from __future__ import annotations

from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    EntityModuleBuildContext,
    EntityModuleDefinition,
    EntityTemplate,
    FieldBinding,
    ModuleBuild,
)
from .family_helpers import raw_identity
from .hub import HUB_MODULE
from .hub_caps import HUB_ONLINE


def _build_hub(context: EntityModuleBuildContext) -> ModuleBuild:
    if "online" not in context.identities:
        return ModuleBuild()
    raw = raw_identity(context, "online", "binary_sensor")
    raw["state"] = {
        "namespace": "Appliance.System.Online",
        "fields": {"value": "online.status"},
    }
    return ModuleBuild(entities=(raw,))


HUB_ENTITY_MODULE = EntityModuleDefinition(
    name="meross.hub",
    version="2",
    min_engine=">=3.2",
    entities=(EntityTemplate(
        key="online", platform="binary_sensor",
        defaults={"name": "Hub online", "device_class": "connectivity",
                  "entity_category": "diagnostic"}),),
    composes=(CapabilityGroup("online", (CapabilityCandidate(
        name=HUB_ONLINE.name, range="^1", priority=10),)),),
    options_schema={"type": "object", "additionalProperties": True},
    runtime="hub_discovery@2",
    builder=_build_hub,
    runtime_fn=HUB_MODULE.runtime,
)

HUB_ENTITY_MODULE_V3 = EntityModuleDefinition(
    name="meross.hub",
    version="3",
    min_engine=">=3.3",
    entities=(
        EntityTemplate(
            key="online", platform="binary_sensor",
            defaults={"name": "Hub online", "device_class": "connectivity",
                      "entity_category": "diagnostic"},
            state=(FieldBinding("online", "value", "value"),),
            channelless=True,
        ),
    ),
    composes=(CapabilityGroup("online", (CapabilityCandidate(
        name="meross.cap.hub.online", range="^2", priority=10),)),),
    options_schema={"type": "object", "additionalProperties": True},
    runtime="hub_discovery@2",
    runtime_fn=HUB_MODULE.runtime,
)

__all__ = ["HUB_ENTITY_MODULE", "HUB_ENTITY_MODULE_V3"]

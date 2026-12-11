"""Schema 4 garage-door entity module."""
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
from .garage_caps import GARAGE_DOOR


def _build_garage(context: EntityModuleBuildContext) -> ModuleBuild:
    if "door" not in context.identities:
        return ModuleBuild()
    raw = raw_identity(context, "door", "cover")
    raw["state"] = {
        "namespace": "Appliance.GarageDoor.State",
        "channel": "$channel",
        "select": {"path": "state", "key": "channel"},
        "fields": {"open": "open"},
    }
    raw["commands"] = {
        "open": {"namespace": "Appliance.GarageDoor.State",
                 "payload": {"state": {"channel": "$channel", "open": 1}}},
        "close": {"namespace": "Appliance.GarageDoor.State",
                  "payload": {"state": {"channel": "$channel", "open": 0}}},
    }
    raw["quirks"] = [{"name": "garage_door"}]
    return ModuleBuild(entities=(raw,))


GARAGE_ENTITY_MODULE = EntityModuleDefinition(
    name="meross.garage",
    version="2",
    min_engine=">=3.2",
    entities=(EntityTemplate(
        key="door", platform="cover",
        defaults={"name": "Garage door", "device_class": "garage"}),),
    composes=(CapabilityGroup("door", (CapabilityCandidate(
        name=GARAGE_DOOR.name, range="^1", priority=10),)),),
    options_schema={"type": "object", "additionalProperties": True},
    builder=_build_garage,
)

__all__ = ["GARAGE_ENTITY_MODULE"]

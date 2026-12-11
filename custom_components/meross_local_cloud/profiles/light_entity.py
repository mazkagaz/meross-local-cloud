"""Schema 4 light entity module."""
from __future__ import annotations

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
from .family_helpers import find_capability, raw_commands, raw_identity, raw_state
from .light_caps import LIGHT_LIGHT
from .onoff import TOGGLEX_ONOFF


def _build_light(context: EntityModuleBuildContext) -> ModuleBuild:
    identity = context.identities.get("light")
    if identity is None:
        return ModuleBuild()
    light = find_capability(context, LIGHT_LIGHT.name)
    onoff = find_capability(context, TOGGLEX_ONOFF.name)
    if light is None or onoff is None:
        return ModuleBuild()
    raw = raw_identity(context, "light", "light")
    raw["state"] = raw_state(light)
    raw["movement"] = {
        "namespace": "Appliance.Control.ToggleX",
        "channel": "$channel",
        "select": {"path": "togglex", "key": "channel"},
        "fields": {"onoff": "onoff"},
    }
    raw["commands"] = raw_commands(light)
    return ModuleBuild(entities=(raw,))


LIGHT_ENTITY_MODULE = EntityModuleDefinition(
    name="meross.light",
    version="2",
    min_engine=">=3.2",
    entities=(EntityTemplate(key="light", platform="light"),),
    composes=(
        CapabilityGroup("light", (CapabilityCandidate(
            name=LIGHT_LIGHT.name, range="^1", priority=10),)),
        CapabilityGroup("onoff", (CapabilityCandidate(
            name=TOGGLEX_ONOFF.name, range="^1", priority=20),)),
    ),
    options_schema={
        "type": "object",
        "properties": {"entity": {"type": "string"}},
        "additionalProperties": True,
    },
    builder=_build_light,
)

__all__ = ["LIGHT_ENTITY_MODULE"]


LIGHT_ENTITY_MODULE_V3 = EntityModuleDefinition(
    name="meross.light",
    version="3",
    min_engine=">=3.3",
    entities=(
        EntityTemplate(
            key="light",
            platform="light",
            state=(
                FieldBinding("light", "brightness", "brightness"),
                FieldBinding("light", "color_temp", "color_temp"),
            ),
            movement=(FieldBinding("onoff", "onoff", "onoff"),),
            commands=tuple(
                CommandBinding("light", name)
                for name in ("turn_on", "turn_off", "set_brightness",
                             "set_color_temp")),
        ),
    ),
    composes=(
        CapabilityGroup("light", (CapabilityCandidate(
            name="meross.cap.light.light", range="^2", priority=10),)),
        CapabilityGroup("onoff", (CapabilityCandidate(
            name="meross.cap.onoff.togglex", range="^2", priority=20),)),
    ),
    options_schema={"type": "object", "additionalProperties": True},
)

__all__ = ["LIGHT_ENTITY_MODULE", "LIGHT_ENTITY_MODULE_V3"]

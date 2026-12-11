"""Schema 4 roller-shutter entity module."""
from __future__ import annotations

from .cover_caps import COVER_BACKLIGHT, COVER_CONFIG, COVER_ROLLERSHUTTER
from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    EntityModuleBuildContext,
    EntityModuleDefinition,
    EntityTemplate,
    ModuleBuild,
)
from .family_helpers import find_capability, raw_identity


def _entity(context: EntityModuleBuildContext, key: str, platform: str,
            **values):
    raw = raw_identity(context, key, platform)
    raw.update(values)
    return raw


def _build_cover(context: EntityModuleBuildContext) -> ModuleBuild:
    if find_capability(context, COVER_ROLLERSHUTTER.name) is None:
        return ModuleBuild()
    config = find_capability(context, COVER_CONFIG.name)
    backlight = find_capability(context, COVER_BACKLIGHT.name)
    entities = [
        _entity(
            context, "cover", "cover",
            state={"namespace": "Appliance.RollerShutter.Position",
                   "channel": "$channel",
                   "fields": {"position": "position[0].position"}},
            movement={"namespace": "Appliance.RollerShutter.State",
                      "channel": "$channel",
                      "fields": {"movement": "state[0].state",
                                 "stopped_by": "state[0].stoppedBy"}},
            commands={
                "open": {"namespace": "Appliance.RollerShutter.Position",
                         "payload": {"position": {"channel": "$channel",
                                                  "position": 100}}},
                "close": {"namespace": "Appliance.RollerShutter.Position",
                          "payload": {"position": {"channel": "$channel",
                                                   "position": 0}}},
                "stop": {"namespace": "Appliance.RollerShutter.Position",
                         "payload": {"position": {"channel": "$channel",
                                                  "position": -1}}},
                "set_position": {
                    "namespace": "Appliance.RollerShutter.Position",
                    "payload": {"position": {"channel": "$channel",
                                             "position": "$value"}},
                },
            },
            quirks=[{"name": "roller_shutter_config_replay",
                     "params": {"cooldown_s": 300}}],
        ),
        _entity(
            context, "position", "number",
            state={"namespace": "Appliance.RollerShutter.Position",
                   "channel": "$channel",
                   "fields": {"value": "position[0].position"}},
            commands={"set_value": {
                "namespace": "Appliance.RollerShutter.Position",
                "payload": {"position": {"channel": "$channel",
                                         "position": "$value"}},
            }},
        ),
    ]
    if config is not None:
        for key, field, command_name in (
                ("open_duration", "signalOpen", "set_value"),
                ("close_duration", "signalClose", "set_value")):
            entities.append(_entity(
                context, key, "number",
                state={"namespace": "Appliance.RollerShutter.Config",
                       "channel": "$channel",
                       "scale": 0.001,
                       "fields": {"value": f"config[0].{field}"}},
                commands={command_name: {
                    "namespace": "Appliance.RollerShutter.Config",
                    "payload": {"config": {"channel": "$channel",
                                           field: "$value"}},
                    "value_scale": 1000,
                }},
                quirks=[{"name": "config_persist"}],
            ))
        entities.append(_entity(
            context, "start_calibration", "button",
            commands={"press": {
                "namespace": "Appliance.RollerShutter.Adjust",
                "payload": {"adjust": {"channel": "$channel", "value": 1}},
            }},
            quirks=[{"name": "adjust_start"}],
        ))
    if backlight is not None:
        entities.extend([
            _entity(
                context, "backlight", "switch",
                state={"namespace": "Appliance.Control.Light",
                       "channel": "$channel",
                       "fields": {"onoff": "light.onoff"}},
                commands={
                    "turn_on": {"namespace": "Appliance.Control.Light",
                                "payload": {"light": {
                                    "channel": "$channel", "onoff": 1,
                                    "luminance": 100, "capacity": 4}}},
                    "turn_off": {"namespace": "Appliance.Control.Light",
                                 "payload": {"light": {
                                     "channel": "$channel", "onoff": 0}}},
                },
            ),
            _entity(
                context, "backlight_level", "number",
                state={"namespace": "Appliance.Control.Light",
                       "channel": "$channel",
                       "fields": {"value": "light.luminance"}},
                commands={"set_value": {
                    "namespace": "Appliance.Control.Light",
                    "payload": {"light": {
                        "channel": "$channel", "onoff": 1,
                        "luminance": "$value", "capacity": 4}},
                }},
            ),
        ])
    return ModuleBuild(entities=tuple(entities))


COVER_ENTITY_MODULE = EntityModuleDefinition(
    name="meross.cover",
    version="2",
    min_engine=">=3.2",
    entities=tuple(EntityTemplate(key=key, platform=platform) for key, platform in (
        ("cover", "cover"), ("position", "number"),
        ("open_duration", "number"), ("close_duration", "number"),
        ("start_calibration", "button"), ("backlight", "switch"),
        ("backlight_level", "number"))),
    composes=(
        CapabilityGroup("cover", (CapabilityCandidate(
            name=COVER_ROLLERSHUTTER.name, range="^1", priority=10),)),
        CapabilityGroup("config", (CapabilityCandidate(
            name=COVER_CONFIG.name, range="^1", priority=10),)),
        CapabilityGroup("backlight", (CapabilityCandidate(
            name=COVER_BACKLIGHT.name, range="^1", priority=10),)),
    ),
    options_schema={"type": "object", "additionalProperties": True},
    builder=_build_cover,
)

__all__ = ["COVER_ENTITY_MODULE"]

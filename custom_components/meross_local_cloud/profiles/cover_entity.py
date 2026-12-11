"""Schema 4 roller-shutter entity module."""
from __future__ import annotations

from .cover_caps import COVER_BACKLIGHT, COVER_CONFIG, COVER_ROLLERSHUTTER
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

COVER_ENTITY_MODULE_V3 = EntityModuleDefinition(
    name="meross.cover",
    version="3",
    min_engine=">=3.3",
    entities=(
        EntityTemplate(
            key="cover", platform="cover",
            state=(FieldBinding("cover", "position", "position"),),
            movement=(
                FieldBinding("cover", "movement", "movement", movement=True),
                FieldBinding(
                    "cover", "stopped_by", "stopped_by", movement=True),
            ),
            commands=tuple(
                CommandBinding("cover", name)
                for name in ("open", "close", "stop", "set_position")),
            quirks=({"name": "roller_shutter_config_replay",
                     "params": {"cooldown_s": 300}},),
        ),
        EntityTemplate(
            key="position", platform="number",
            defaults={
                "name": "Position", "unit": "%", "min_value": 0,
                "max_value": 100, "step": 1, "mode": "slider",
            },
            state=(FieldBinding("cover", "position", "value"),),
            commands=(CommandBinding(
                "cover", "set_position", "set_value"),
            ),
        ),
        EntityTemplate(
            key="open_duration", platform="number",
            defaults={
                "name": "Open duration", "unit": "s",
                "device_class": "duration",
                "entity_category": "config",
                "min_value": 10, "max_value": 120, "step": 1,
                "mode": "box",
            },
            state=(FieldBinding("config", "open_duration", "value"),),
            commands=(CommandBinding(
                "config", "set_open_duration", "set_value"),
            ),
            quirks=({"name": "config_persist"},),
        ),
        EntityTemplate(
            key="close_duration", platform="number",
            defaults={
                "name": "Close duration", "unit": "s",
                "device_class": "duration",
                "entity_category": "config",
                "min_value": 10, "max_value": 120, "step": 1,
                "mode": "box",
            },
            state=(FieldBinding("config", "close_duration", "value"),),
            commands=(CommandBinding(
                "config", "set_close_duration", "set_value"),
            ),
            quirks=({"name": "config_persist"},),
        ),
        EntityTemplate(
            key="start_calibration", platform="button",
            defaults={"name": "Start calibration",
                      "entity_category": "config"},
            commands=(CommandBinding("config", "calibrate", "press"),),
            quirks=({"name": "adjust_start"},),
        ),
        EntityTemplate(
            key="backlight", platform="switch",
            defaults={"name": "Backlight"},
            state=(FieldBinding("backlight", "onoff", "onoff"),),
            commands=(
                CommandBinding("backlight", "turn_on"),
                CommandBinding("backlight", "turn_off"),
            ),
        ),
        EntityTemplate(
            key="backlight_level", platform="number",
            defaults={
                "name": "Backlight level", "unit": "%", "min_value": 1,
                "max_value": 100, "step": 1, "mode": "slider",
            },
            state=(FieldBinding("backlight", "brightness", "value"),),
            commands=(CommandBinding(
                "backlight", "set_brightness", "set_value"),
            ),
        ),
    ),
    composes=(
        CapabilityGroup("cover", (CapabilityCandidate(
            name="meross.cap.cover.rollershutter", range="^2", priority=10),)),
        CapabilityGroup("config", (CapabilityCandidate(
            name="meross.cap.cover.config", range="^2", priority=10),)),
        CapabilityGroup("backlight", (CapabilityCandidate(
            name="meross.cap.light.backlight", range="^2", priority=10),)),
    ),
    options_schema={"type": "object", "additionalProperties": True},
)

__all__ = ["COVER_ENTITY_MODULE", "COVER_ENTITY_MODULE_V3"]

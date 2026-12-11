"""Schema 4 light capabilities."""
from __future__ import annotations

from typing import Any, Mapping, Optional

from dataclasses import replace

from .capabilities import CapabilityDefinition


def _parse_light(payload: Mapping[str, Any],
                 options: Optional[Mapping[str, Any]] = None,
                 channel: Optional[int] = None) -> dict:
    body = payload.get("light")
    if isinstance(body, list):
        body = body[0] if body else None
    if not isinstance(body, dict):
        return {}
    if channel is not None and body.get("channel") not in (None, channel):
        return {}
    return {key: body[key] for key in ("onoff", "luminance", "temperature")
            if key in body}


LIGHT_LIGHT = CapabilityDefinition(
    name="meross.cap.light.light",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.Control.Light",),
    consumes_namespaces=("Appliance.Control.Light",),
    fields={
        "brightness": {"type": "number", "unit": "%"},
        "color_temp": {"type": "number"},
    },
    state={
        "namespace": "Appliance.Control.Light",
        "fields": {
            "brightness": "light.luminance",
            "color_temp": "light.temperature",
        },
    },
    commands={
        "turn_on": {
            "namespace": "Appliance.Control.Light",
            "payload": {"channel": "$channel",
                        "light": {"onoff": 1}},
        },
        "turn_off": {
            "namespace": "Appliance.Control.Light",
            "payload": {"channel": "$channel",
                        "light": {"onoff": 0}},
        },
        "set_brightness": {
            "namespace": "Appliance.Control.Light",
            "payload": {"channel": "$channel",
                        "light": {"capacity": 4, "luminance": "$value"}},
        },
        "set_color_temp": {
            "namespace": "Appliance.Control.Light",
            "payload": {
                "channel": "$channel",
                "light": {"capacity": 6, "temperature": "$value",
                          "luminance": "$brightness"},
            },
        },
    },
    contract_semantics="light on/off, brightness and color temperature",
    parse_fn=_parse_light,
)

LIGHT_LIGHT_V2 = replace(
    LIGHT_LIGHT,
    version="2.0.0",
    payloads={
        "Appliance.Control.Light": {
            "methods": ["SET", "SETACK", "PUSH"],
            "content": "control",
            "fields": {
                "channel": {"type": "integer"},
                "capacity": {"type": "integer"},
                "light": {
                    "type": "object",
                    "fields": {
                        "channel": {"type": "integer"},
                        "onoff": {"type": "integer"},
                        "luminance": {"type": "integer", "unit": "%"},
                        "temperature": {"type": "integer"},
                        "capacity": {"type": "integer"},
                        "effect": {"type": "integer"},
                    },
                },
            },
        },
    },
)

LIGHT_CAPABILITIES = (LIGHT_LIGHT, LIGHT_LIGHT_V2)

__all__ = ["LIGHT_CAPABILITIES", "LIGHT_LIGHT", "LIGHT_LIGHT_V2"]

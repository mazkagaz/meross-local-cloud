"""ToggleX on/off capability."""
from __future__ import annotations

from typing import Any, Mapping, Optional

from dataclasses import replace

from .capabilities import CapabilityDefinition


def _parse(payload: Mapping[str, Any],
           options: Optional[Mapping[str, Any]] = None,
           channel: Optional[int] = None) -> dict:
    values = payload.get("togglex")
    if isinstance(values, dict):
        values = [values]
    if not isinstance(values, list):
        return {}
    for item in values:
        if not isinstance(item, dict):
            continue
        if channel is not None and item.get("channel") not in (None, channel):
            continue
        onoff = item.get("onoff")
        if onoff in (0, 1):
            return {"onoff": int(onoff)}
    return {}


def _build(command: str,
           options: Optional[Mapping[str, Any]] = None,
           channel: Optional[int] = None) -> Mapping[str, Any]:
    if command not in ("turn_on", "turn_off"):
        return {}
    onoff = 1 if command == "turn_on" else 0
    item = {"channel": channel, "onoff": onoff}
    shape = (options or {}).get("payload_shape", "object")
    return {"togglex": [item] if shape == "array" else item}


TOGGLEX_ONOFF = CapabilityDefinition(
    name="meross.cap.onoff.togglex",
    version="1.0.0",
    priority=20,
    requires_abilities=("Appliance.Control.ToggleX",),
    consumes_namespaces=("Appliance.Control.ToggleX",),
    fields={
        "onoff": {"type": "integer", "values": [0, 1]},
    },
    commands={
        "turn_on": {
            "namespace": "Appliance.Control.ToggleX",
            "payload": {"togglex": {"channel": "$channel", "onoff": 1}},
        },
        "turn_off": {
            "namespace": "Appliance.Control.ToggleX",
            "payload": {"togglex": {"channel": "$channel", "onoff": 0}},
        },
    },
    state={
        "namespace": "Appliance.Control.ToggleX",
        "fields": {"onoff": "togglex[0].onoff"},
    },
    options_schema={
        "type": "object",
        "properties": {
            "payload_shape": {"type": "string", "enum": ["object", "array"]},
        },
        "additionalProperties": False,
    },
    contract_semantics="onoff via ToggleX; object or array payload",
    parse_fn=_parse,
    build_fn=_build,
)

TOGGLEX_ONOFF_V2 = replace(
    TOGGLEX_ONOFF,
    version="2.0.0",
    state={
        "namespace": "Appliance.Control.ToggleX",
        "select_path": "togglex",
        "select_key": "channel",
        "fields": {"onoff": "onoff"},
    },
    payloads={
        "Appliance.Control.ToggleX": {
            "methods": ["SET", "SETACK", "PUSH"],
            "content": "control",
            "fields": {
                "togglex": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "fields": {
                            "channel": {"type": "integer"},
                            "onoff": {"type": "integer"},
                            "lmTime": {"type": "integer"},
                        },
                    },
                },
            },
        },
    },
)

__all__ = ["TOGGLEX_ONOFF", "TOGGLEX_ONOFF_V2"]

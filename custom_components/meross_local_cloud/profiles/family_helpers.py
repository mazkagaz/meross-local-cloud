"""Helpers shared by schema 4 family entity-module builders."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

from .capabilities import CapabilityDefinition
from .entity_modules import EntityModuleBuildContext


def raw_identity(context: EntityModuleBuildContext, key: str,
                 platform: str, **defaults: Any) -> Dict[str, Any]:
    identity = context.identities.get(key) or {}
    raw: Dict[str, Any] = {
        "key": key,
        "platform": identity.get("platform", platform),
    }
    channel = identity.get("channel", defaults.pop("channel", None))
    if channel is not None:
        raw["channel"] = channel
    for field in (
            "name", "device_class", "entity_category", "unit", "min_value",
            "max_value", "step", "device", "mode", "legacy_classifiers"):
        value = identity.get(field)
        if value is not None:
            raw[field] = value
    raw.update({name: value for name, value in defaults.items()
                if value is not None})
    return raw


def raw_field(value: Any, default_path: str) -> Any:
    if isinstance(value, dict):
        return {
            key: item for key, item in value.items()
            if key in ("path", "scale", "offset", "on_values")
        }
    if isinstance(value, str):
        return value
    return default_path


def raw_state(capability: CapabilityDefinition, *,
              channel: Any = "$channel",
              fields: Optional[Mapping[str, str]] = None,
              select: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    state = capability.state or {}
    raw_fields = state.get("fields") or {}
    selected = fields or {name: name for name in raw_fields}
    result: Dict[str, Any] = {
        "namespace": state.get("namespace", ""),
        "channel": channel,
        "fields": {
            prop: raw_field(raw_fields.get(prop, prop), prop)
            for prop in selected
        },
    }
    if select is not None:
        result["select"] = dict(select)
    for key in ("digest", "scale"):
        if state.get(key) is not None:
            result[key] = state[key]
    return result


def raw_commands(capability: CapabilityDefinition) -> Dict[str, Any]:
    return {
        name: {
            "namespace": command.get("namespace", ""),
            "payload": dict(command.get("payload") or {}),
            **({"value_scale": command["value_scale"]}
               if command.get("value_scale") is not None else {}),
        }
        for name, command in (capability.commands or {}).items()
    }


def find_capability(context: EntityModuleBuildContext, name: str,
                    range_spec: str = "^1") -> Optional[CapabilityDefinition]:
    capability = context.capabilities.find(name, range_spec)
    if capability is None:
        return None
    if not set(capability.requires_abilities).issubset(context.abilities):
        return None
    return capability

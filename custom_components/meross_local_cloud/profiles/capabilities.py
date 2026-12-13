"""Typed, shared capabilities for the schema 4 profile engine.

A capability provides fields and commands. It never creates an entity; entity
modules compose capabilities and own the entity lifecycle.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Tuple


class CapabilityContractError(ValueError):
    """Raised when a capability violates its contract."""


ParseFn = Callable[[Mapping[str, Any], Optional[Mapping[str, Any]], Optional[int]],
                   Dict[str, Any]]
BuildFn = Callable[[str, Optional[Mapping[str, Any]], Optional[int]],
                   Mapping[str, Any]]


@dataclass(frozen=True)
class CapabilityDefinition:
    """One version of a shared capability."""

    name: str
    version: str
    priority: int = 0
    requires_abilities: Tuple[str, ...] = ()
    consumes_namespaces: Tuple[str, ...] = ()
    fields: Mapping[str, Any] = field(default_factory=dict)
    commands: Mapping[str, Any] = field(default_factory=dict)
    state: Mapping[str, Any] = field(default_factory=dict)
    movement: Mapping[str, Any] = field(default_factory=dict)
    payloads: Mapping[str, Any] = field(default_factory=dict)
    options_schema: Mapping[str, Any] = field(default_factory=dict)
    contract_semantics: str = ""
    parse_fn: Optional[ParseFn] = None
    build_fn: Optional[BuildFn] = None

    def parse(self, payload: Mapping[str, Any],
              options: Optional[Mapping[str, Any]] = None,
              channel: Optional[int] = None) -> Dict[str, Any]:
        if self.parse_fn is None:
            return {}
        return self.parse_fn(payload, options, channel)

    def build(self, command: str,
              options: Optional[Mapping[str, Any]] = None,
              channel: Optional[int] = None) -> Mapping[str, Any]:
        if self.build_fn is None:
            return {}
        return self.build_fn(command, options, channel)

    def contract(self) -> Dict[str, Any]:
        contract = {
            "fields": self.fields,
            "commands": self.commands,
            "state": self.state,
            "options": self.options_schema,
            "semantics": self.contract_semantics,
        }
        if self.movement:
            contract["movement"] = self.movement
        if self.payloads:
            contract["payloads"] = self.payloads
        return contract

    @property
    def contract_hash(self) -> str:
        body = json.dumps(
            self.contract(), sort_keys=True, separators=(",", ":"),
            ensure_ascii=False)
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def manifest(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "kind": "capability",
            "priority": self.priority,
            "requires": {"abilities": {"all": list(self.requires_abilities)}},
            "consumes": {"namespaces": list(self.consumes_namespaces)},
            "provides": {
                "fields": dict(self.fields),
                "commands": dict(self.commands),
            },
            "state": dict(self.state),
            **({"movement": dict(self.movement)} if self.movement else {}),
            **({"payloads": dict(self.payloads)} if self.payloads else {}),
            "options_schema": dict(self.options_schema),
            "contract": {
                "version": self.version,
                "semantics": self.contract_semantics,
                "compatibility": "additive-minor",
            },
            "contract_hash": self.contract_hash,
        }


class CapabilityRegistry:
    """Closed registry keyed by ``(name, version)``."""

    def __init__(self, capabilities: Iterable[CapabilityDefinition] = ()) -> None:
        self._capabilities: Dict[Tuple[str, str], CapabilityDefinition] = {}
        for capability in capabilities:
            self.add(capability)

    def add(self, capability: CapabilityDefinition) -> None:
        key = (capability.name, capability.version)
        if key in self._capabilities:
            raise CapabilityContractError(
                f"duplicate capability {capability.name}@{capability.version}")
        self._capabilities[key] = capability

    def get(self, name: str,
            version: str) -> Optional[CapabilityDefinition]:
        return self._capabilities.get((name, version))

    def find(self, name: str, range_spec: str) -> Optional[CapabilityDefinition]:
        from packaging.version import InvalidVersion, Version

        text = range_spec.strip().lstrip("^")
        try:
            major = Version(text).major
        except InvalidVersion:
            return None
        for (cap_name, version), capability in self._capabilities.items():
            if cap_name != name:
                continue
            try:
                if Version(version).major == major:
                    return capability
            except InvalidVersion:
                continue
        return None

    @property
    def identity(self) -> Tuple[Tuple[str, str], ...]:
        return tuple(sorted(self._capabilities))

    def manifest(self) -> Tuple[Dict[str, Any], ...]:
        return tuple(
            capability.manifest()
            for capability in sorted(
                self._capabilities.values(),
                key=lambda item: (item.name, item.version)))

    @property
    def fingerprint(self) -> str:
        body = json.dumps(
            list(self.manifest()), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(body.encode("utf-8")).hexdigest()


EMPTY_CAPABILITIES = CapabilityRegistry()

__all__ = [
    "CapabilityContractError",
    "CapabilityDefinition",
    "CapabilityRegistry",
    "EMPTY_CAPABILITIES",
]

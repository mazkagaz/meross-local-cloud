"""Entity module definitions for schema 4.

An entity module composes shared capabilities and owns the entity lifecycle.
It never provides fields directly; capabilities do.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field as dc_field
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Tuple


class EntityModuleContractError(ValueError):
    """Raised when an entity module violates its contract."""


@dataclass(frozen=True)
class FieldBinding:
    group: str
    field: str
    key: str = "value"
    movement: bool = False
    scale: Optional[float] = None
    offset: Optional[float] = None
    on_values: Optional[Tuple[Any, ...]] = None


@dataclass(frozen=True)
class CommandBinding:
    group: str
    command: str
    alias: str = ""


@dataclass(frozen=True)
class EntityTemplate:
    key: str
    platform: str
    field: str = ""
    state_key: str = "value"
    optional: bool = False
    defaults: Mapping[str, Any] = dc_field(default_factory=dict)
    state: Tuple[FieldBinding, ...] = ()
    movement: Tuple[FieldBinding, ...] = ()
    commands: Tuple[CommandBinding, ...] = ()
    quirks: Tuple[Mapping[str, Any], ...] = ()
    channelless: bool = False
    expose_capabilities: bool = False


@dataclass(frozen=True)
class CapabilityCandidate:
    name: str
    range: str
    priority: int = 0


@dataclass(frozen=True)
class CapabilityGroup:
    group: str
    candidates: Tuple[CapabilityCandidate, ...]


Composition = CapabilityGroup | CapabilityCandidate


@dataclass(frozen=True)
class EntityModuleBuildContext:
    """Inputs available to a module entity builder."""

    profile_id: str
    data: Mapping[str, Any]
    identities: Mapping[str, Mapping[str, Any]]
    options: Mapping[str, Any]
    abilities: frozenset[str]
    capabilities: Any


@dataclass(frozen=True)
class ModuleBuild:
    """Raw schema 3 style declarations produced by a module builder."""

    entities: Tuple[Mapping[str, Any], ...] = ()
    subdevices: Tuple[Mapping[str, Any], ...] = ()


EntityBuilder = Callable[[EntityModuleBuildContext], ModuleBuild]
PlanTransform = Callable[[Any, Mapping[str, Any]], Any]
RuntimeFactory = Callable[[Any, Mapping[str, Any]], Any]


@dataclass(frozen=True)
class EntityModuleDefinition:
    name: str
    version: str
    min_engine: str
    entities: Tuple[EntityTemplate, ...]
    composes: Tuple[Composition, ...] = ()
    options_schema: Mapping[str, Any] = dc_field(default_factory=dict)
    runtime: Optional[str] = None
    builder: Optional[EntityBuilder] = None
    plan_transform: Optional[PlanTransform] = None
    runtime_fn: Optional[RuntimeFactory] = None
    quirks: Tuple[Mapping[str, Any], ...] = ()

    def manifest(self) -> Dict[str, Any]:
        composes = []
        for item in self.composes:
            if isinstance(item, CapabilityGroup):
                composes.append({
                    "group": item.group,
                    "candidates": [
                        {"name": c.name, "range": c.range, "priority": c.priority}
                        for c in item.candidates
                    ],
                })
            else:
                composes.append({
                    "name": item.name,
                    "range": item.range,
                    "priority": item.priority,
                })
        return {
            "name": self.name,
            "version": self.version,
            "min_engine": self.min_engine,
            "provides": {
                "entities": [
                    {
                        "key": entity.key,
                        "platform": entity.platform,
                        **({"field": entity.field} if entity.field else {}),
                        "defaults": dict(entity.defaults),
                        **({"optional": True} if entity.optional else {}),
                    }
                    for entity in self.entities
                ],
            },
            "composes": composes,
            "options_schema": dict(self.options_schema),
            "runtime": self.runtime,
            "quirks": [dict(item) for item in self.quirks],
        }


class EntityModuleRegistry:
    """Closed registry keyed by ``(name, version)``."""

    def __init__(self, modules: Iterable[EntityModuleDefinition] = ()) -> None:
        self._modules: Dict[Tuple[str, str], EntityModuleDefinition] = {}
        for module in modules:
            self.add(module)

    def add(self, module: EntityModuleDefinition) -> None:
        key = (module.name, module.version)
        if key in self._modules:
            raise EntityModuleContractError(
                f"duplicate entity module {module.name}@{module.version}")
        self._modules[key] = module

    def get(self, name: str,
            version: str) -> Optional[EntityModuleDefinition]:
        return self._modules.get((name, version))

    @property
    def identity(self) -> Tuple[Tuple[str, str], ...]:
        return tuple(sorted(self._modules))

    def manifest(self) -> Tuple[Dict[str, Any], ...]:
        return tuple(
            module.manifest()
            for module in sorted(
                self._modules.values(), key=lambda item: (item.name, item.version)))

    @property
    def fingerprint(self) -> str:
        body = json.dumps(
            list(self.manifest()), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(body.encode("utf-8")).hexdigest()


EMPTY_ENTITY_MODULES = EntityModuleRegistry()

__all__ = [
    "CapabilityCandidate",
    "CapabilityGroup",
    "Composition",
    "EMPTY_ENTITY_MODULES",
    "EntityModuleContractError",
    "EntityModuleBuildContext",
    "EntityModuleDefinition",
    "EntityModuleRegistry",
    "EntityTemplate",
    "FieldBinding",
    "CommandBinding",
    "ModuleBuild",
    "PlanTransform",
]

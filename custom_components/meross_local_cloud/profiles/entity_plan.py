"""Intermediate EntityPlan produced before an EntitySpec.

The plan carries the provenance of every state field, command and option so
the compiler can reject collisions before emitting the runtime entity.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, Tuple


@dataclass(frozen=True)
class Provenance:
    """Where one piece of an entity plan came from."""

    source: str
    name: str
    detail: str = ""


@dataclass(frozen=True)
class PlanField:
    path: str
    provenance: Provenance
    scale: Optional[float] = None
    offset: Optional[float] = None
    on_values: Optional[Tuple[Any, ...]] = None


@dataclass(frozen=True)
class PlanState:
    namespace: str
    channel: Optional[int]
    fields: Mapping[str, PlanField]
    select_path: Optional[str] = None
    select_key: Optional[str] = None
    select_last: bool = False
    scale: Optional[float] = None


@dataclass(frozen=True)
class PlanCommand:
    namespace: str
    payload: Mapping[str, Any]
    provenance: Provenance
    value_scale: Optional[float] = None


@dataclass(frozen=True)
class EntityPlan:
    key: str
    platform: str
    channel: Optional[int]
    identity: Mapping[str, Any]
    state: Optional[PlanState] = None
    movement: Optional[PlanState] = None
    commands: Mapping[str, PlanCommand] = field(default_factory=dict)
    capabilities: Mapping[str, Any] = field(default_factory=dict)
    quirks: Tuple[Mapping[str, Any], ...] = ()
    provenance: Tuple[Provenance, ...] = ()

    def field_provenance(self, name: str, movement: bool = False) -> Provenance:
        state = self.movement if movement else self.state
        if state is None or name not in state.fields:
            raise KeyError(name)
        return state.fields[name].provenance

    def command_provenance(self, name: str) -> Provenance:
        return self.commands[name].provenance


__all__ = [
    "EntityPlan",
    "PlanCommand",
    "PlanField",
    "PlanState",
    "Provenance",
]

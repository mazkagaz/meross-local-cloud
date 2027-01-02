"""Runtime models for compiled device profiles."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple


def frozen_uid(platform: str, key: str, channel: Optional[int] = None,
               legacy_classifiers: Tuple[str, ...] = ()) -> str:
    """Return the profile-independent identity of a compiled entity."""
    parts = [str(platform), str(key)]
    if channel is not None:
        parts.append(str(channel))
    parts.extend(str(item) for item in legacy_classifiers)
    return ":".join(parts)


MAX_ENERGY_GAP_S = 3600.0


@dataclass(frozen=True)
class ProfileMeta:
    """A profile entry as served by the broker catalog."""

    id: str
    version: Optional[str]
    source: str
    digest: Optional[str]
    requires_engine: Optional[str]
    data: Dict[str, Any]

    @classmethod
    def from_entry(cls, entry: Dict[str, Any]) -> "ProfileMeta":
        data = entry.get("profile") or {}
        profile = data.get("profile") or {}
        return cls(
            id=entry["id"],
            version=profile.get("version") or entry.get("version"),
            source=entry.get("source") or "bundled",
            digest=entry.get("hash"),
            requires_engine=(
                profile.get("requires_engine")
                or entry.get("requires_engine")),
            data=data,
        )


@dataclass(frozen=True)
class PollingSpec:
    """How a namespace is polled by the (future) central scheduler."""

    strategy: str = "default"
    period_s: float = 60
    push: bool = False
    response_size: Optional[int] = None


@dataclass(frozen=True)
class NamespaceSpec:
    """A validated payload namespace declaration."""

    namespace: str
    methods: Tuple[str, ...]
    fields: Dict[str, Any] = field(default_factory=dict)
    digest: Optional[str] = None
    polling: PollingSpec = field(default_factory=PollingSpec)
    content: Optional[str] = None
    requires: Tuple[str, ...] = ()


@dataclass(frozen=True)
class FieldSpec:
    """A state field path with optional scaling or value mapping."""

    path: str
    scale: Optional[float] = None
    offset: Optional[float] = None
    on_values: Optional[Tuple[Any, ...]] = None


@dataclass(frozen=True)
class StateSpec:
    """Where an entity reads its state from."""

    namespace: str
    channel: Optional[int] = None
    fields: Dict[str, FieldSpec] = field(default_factory=dict)
    digest: Optional[str] = None
    scale: Optional[float] = None
    select_path: Optional[str] = None
    select_key: Optional[str] = None
    select_last: bool = False


@dataclass(frozen=True)
class CommandSpec:
    """One entity command, payload still carrying $channel/$value."""

    namespace: str
    payload: Dict[str, Any] = field(default_factory=dict)
    value_scale: Optional[float] = None


@dataclass(frozen=True)
class EntitySpec:
    """A compiled entity, ready for D3 without HA registration."""

    uid: str
    key: str
    platform: str
    channel: Optional[int] = None
    name: Optional[str] = None
    device_class: Optional[str] = None
    entity_category: Optional[str] = None
    unit: Optional[str] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    step: Optional[float] = None
    device: str = "hub"
    channel_template: bool = False
    mode: Optional[str] = None
    state: Optional[StateSpec] = None
    movement: Optional[StateSpec] = None
    commands: Dict[str, CommandSpec] = field(default_factory=dict)
    quirks: Tuple[Dict[str, Any], ...] = ()
    capabilities: Optional[Dict[str, Any]] = None
    legacy_classifiers: Tuple[str, ...] = ()
    requires: Tuple[str, ...] = ()


@dataclass(frozen=True)
class EnergyMeter:
    """One derived energy output declared by a profile."""

    key: str
    name: Optional[str] = None


@dataclass(frozen=True)
class EnergySpec:
    """Generic energy accumulator configuration."""

    source: str
    total: EnergyMeter
    today: EnergyMeter
    hour: EnergyMeter
    requires: Tuple[str, ...] = ()


@dataclass
class EnergyState:
    """Persistent trapezoidal accumulator state for one device."""

    total_kwh: float = 0.0
    day_key: str = ""
    day_kwh: float = 0.0
    hour_key: str = ""
    hour_kwh: float = 0.0
    last_sample_at: Optional[float] = None
    last_power_w: Optional[float] = None

    def observe(self, power_w: Any, sample_at: Any) -> bool:
        if (isinstance(power_w, bool)
                or not isinstance(power_w, (int, float))
                or not math.isfinite(float(power_w))):
            return False
        try:
            timestamp = float(sample_at)
        except (OverflowError, TypeError, ValueError):
            return False
        if not math.isfinite(timestamp):
            return False
        power = max(0.0, float(power_w))
        local = time.localtime(timestamp)
        day_key = time.strftime("%Y-%m-%d", local)
        hour_key = time.strftime("%Y-%m-%dT%H", local)

        if self.last_sample_at is None:
            self._reset_buckets(day_key, hour_key)
            self.last_sample_at = timestamp
            self.last_power_w = power
            return True

        elapsed = timestamp - self.last_sample_at
        if 0 < elapsed <= MAX_ENERGY_GAP_S:
            added = ((self.last_power_w or 0.0) + power) * 0.5
            added = added * elapsed / 3_600_000.0
            self._reset_buckets(day_key, hour_key)
            self.total_kwh += added
            self.day_kwh += added
            self.hour_kwh += added
        self.last_sample_at = timestamp
        self.last_power_w = power
        return True

    def _reset_buckets(self, day_key: str, hour_key: str) -> None:
        if day_key != self.day_key:
            self.day_key = day_key
            self.day_kwh = 0.0
        if hour_key != self.hour_key:
            self.hour_key = hour_key
            self.hour_kwh = 0.0

    def values(self) -> Dict[str, float]:
        return {
            "total": max(0.0, self.total_kwh),
            "today": max(0.0, self.day_kwh),
            "hour": max(0.0, self.hour_kwh),
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_kwh": self.total_kwh,
            "day_key": self.day_key,
            "day_kwh": self.day_kwh,
            "hour_key": self.hour_key,
            "hour_kwh": self.hour_kwh,
            "last_sample_at": self.last_sample_at,
            "last_power_w": self.last_power_w,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "EnergyState":
        if not isinstance(data, dict):
            return cls()
        state = cls()
        total = data.get("total_kwh")
        if isinstance(total, (int, float)) and not isinstance(total, bool):
            state.total_kwh = max(0.0, float(total))
        day = data.get("day_kwh")
        if isinstance(day, (int, float)) and not isinstance(day, bool):
            state.day_kwh = max(0.0, float(day))
        hour = data.get("hour_kwh")
        if isinstance(hour, (int, float)) and not isinstance(hour, bool):
            state.hour_kwh = max(0.0, float(hour))
        day_key = data.get("day_key")
        if isinstance(day_key, str):
            state.day_key = day_key
        hour_key = data.get("hour_key")
        if isinstance(hour_key, str):
            state.hour_key = hour_key
        last = data.get("last_sample_at")
        if isinstance(last, (int, float)) and not isinstance(last, bool):
            state.last_sample_at = float(last)
        power = data.get("last_power_w")
        if isinstance(power, (int, float)) and not isinstance(power, bool):
            state.last_power_w = float(power)
        return state


@dataclass(frozen=True)
class SubDeviceTemplate:
    """A compiled hub subdevice template."""

    uid: str
    name: Optional[str]
    match: Dict[str, Any] = field(default_factory=dict)
    namespaces: Dict[str, NamespaceSpec] = field(default_factory=dict)
    plans: Dict[str, Any] = field(default_factory=dict)
    entities: Dict[str, EntitySpec] = field(default_factory=dict)


EXCEPTION_RECORD_VERSION = 2
_LEGACY_EXCEPTION_RECORD_VERSION = 1
_MISSING_EXCEPTION_RECORD_VERSION = object()


def exception_record_contract(record: Dict[str, Any]) -> str:
    """Classify an exception record without coercing its declared version.

    Missing and exact integer 1 are legacy, exact integer 2 is V2, and every
    other value is unknown. In particular, bool, float, str and None never
    compare as valid versions here. Manual records are not migrated by this
    helper; callers decide how to handle each contract at their boundary.
    """
    value = record.get("record_version", _MISSING_EXCEPTION_RECORD_VERSION)
    if value is _MISSING_EXCEPTION_RECORD_VERSION:
        return "legacy"
    if type(value) is int:
        if value == _LEGACY_EXCEPTION_RECORD_VERSION:
            return "legacy"
        if value == EXCEPTION_RECORD_VERSION:
            return "v2"
    return "unknown"


@dataclass
class CompiledProfile:
    """Compilation result; entity errors are isolated."""

    profile_id: str
    version: Optional[str]
    schema_version: Optional[int]
    description: Optional[str] = None
    namespaces: Dict[str, NamespaceSpec] = field(default_factory=dict)
    plans: Dict[str, Any] = field(default_factory=dict)
    entities: Dict[str, EntitySpec] = field(default_factory=dict)
    subdevices: Tuple[SubDeviceTemplate, ...] = ()
    energy: Optional[EnergySpec] = None
    modules: Tuple[str, ...] = ()
    abilities: Tuple[str, ...] = ()
    module_behaviors: Tuple[Any, ...] = ()
    # Compiler-emitted schema-4 records use record_version=2. For those
    # records, "applied" is only the firmware-match result, "reason" and
    # "evidence" remain input provenance, late module/entity validation is
    # stored in "module_validation", and "used_by" is omitted. The helper V2
    # removes pre-existing used_by/module_validation before applying its
    # guards. Manual V2 records are not root-validated: they must already be
    # conformant to share these guarantees.
    # Missing/exact integer 1 records keep the legacy helper behavior. Any
    # other declared version is unknown. __post_init__ never classifies,
    # migrates or normalizes records, and absence of module_validation on a
    # manual/legacy/unknown record proves nothing. Dicts remain mutable:
    # detachment at creation/helper/diagnostics boundaries is not absolute
    # immutability against consumers that mutate CompiledProfile directly.
    exceptions: Tuple[Dict[str, Any], ...] = ()
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    # Raw/effective ability split. For compiler-emitted profiles, "abilities"
    # is the caller-supplied compiler input frozen BEFORE profile exceptions;
    # it is not necessarily a device-reported runtime fact.
    # "effective_abilities" is the set used for compilation AFTER exceptions.
    # It defaults to None so constructions unaware of the split fall back to
    # the raw snapshot in __post_init__. An explicit empty tuple stays empty.
    # Compilers emit tuples, but __post_init__ does not enforce types for
    # manual constructions or mocks. For compiler-emitted profiles,
    # "abilities_unknown" records that the compiler received abilities=None;
    # manual constructions and mocks can set the field independently.
    effective_abilities: Optional[Tuple[str, ...]] = None
    abilities_unknown: bool = False

    def __post_init__(self) -> None:
        if self.effective_abilities is None:
            self.effective_abilities = self.abilities

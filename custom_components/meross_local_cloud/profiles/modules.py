"""Typed behavior modules for the shared profile engine.

The registry is closed: profiles reference modules by name and version, but
module code is always shipped with the engine. Profiles never contain code.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Tuple

from .registry import engine_satisfies
from .models import (
    CompiledProfile,
    EnergySpec,
    EntitySpec,
    NamespaceSpec,
    SubDeviceTemplate,
    frozen_uid,
)


class ModuleContractError(ValueError):
    """Raised when a module violates the contract."""


@dataclass(frozen=True)
class ModuleDefinition:
    """One version of a behavior module.

    ``compile_fn`` is deliberately a callable rather than a profile fragment:
    the module can inspect the device abilities and build typed specs.
    """

    name: str
    version: str
    min_engine: str
    options_schema: Optional[Mapping[str, Any]] = None
    subdevice_discovery: bool = False
    compile_fn: Optional[Callable[["CompileContext", Mapping[str, Any]], None]] = None
    runtime_fn: Optional[Callable[["RuntimeContext", Mapping[str, Any]], Any]] = None

    def compile(self, context: "CompileContext",
                options: Mapping[str, Any]) -> None:
        if self.compile_fn is None:
            raise ModuleContractError(f"{self.name}: no compile function")
        self.compile_fn(context, options)

    def runtime(self, context: "RuntimeContext",
                options: Mapping[str, Any]) -> Any:
        if self.runtime_fn is None:
            return None
        return self.runtime_fn(context, options)


class ModuleRegistry:
    """Closed registry keyed by ``(name, version)``."""

    def __init__(self, modules: Iterable[ModuleDefinition] = ()) -> None:
        self._modules: Dict[Tuple[str, str], ModuleDefinition] = {}
        for module in modules:
            self.add(module)

    def add(self, module: ModuleDefinition) -> None:
        key = (module.name, module.version)
        if key in self._modules:
            raise ModuleContractError(
                f"duplicate module {module.name}@{module.version}")
        self._modules[key] = module

    def get(self, name: str, version: str) -> Optional[ModuleDefinition]:
        return self._modules.get((name, version))

    @property
    def identity(self) -> Tuple[Tuple[str, str], ...]:
        return tuple(sorted(self._modules))

    def manifest(self) -> Tuple[Dict[str, Any], ...]:
        return tuple({
            "name": module.name,
            "version": module.version,
            "min_engine": module.min_engine,
            "subdevice_discovery": module.subdevice_discovery,
        } for module in sorted(
            self._modules.values(), key=lambda item: (item.name, item.version)))

    @property
    def fingerprint(self) -> str:
        body = json.dumps(
            list(self.manifest()), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(body.encode("utf-8")).hexdigest()


EMPTY_REGISTRY = ModuleRegistry()


@dataclass(frozen=True)
class RuntimeContext:
    """Per-device context passed to a module runtime factory.

    ``abilities`` is the profile's *effective* ability set (after profile
    exceptions), i.e. the set used at compilation time. The raw caller-supplied
    compiler input remains available as ``compiled.abilities``. For compiler-
    emitted profiles, ``compiled.abilities_unknown`` records that the compiler
    received ``abilities=None``; manual constructions and mocks can set the
    flag independently. It does not establish device facts for tuning, lint or
    manual constructions.
    """

    uuid: str
    profile_id: str
    abilities: Tuple[str, ...]
    compiled: CompiledProfile
    device_state: Any = None
    request_poll: Optional[Callable[[str], None]] = None
    register_subdevice: Optional[Callable[[str, str], None]] = None


@dataclass(frozen=True)
class CommandRequest:
    """A command returned by a module; the integration performs the I/O."""

    namespace: str
    payload: Mapping[str, Any]
    method: str = "SET"


@dataclass(frozen=True)
class CalendarEventView:
    """A calendar event produced by a behavior runtime."""

    start: Any
    end: Any
    summary: str
    uid: str
    description: str = ""
    rrule: Optional[str] = None


@dataclass(frozen=True)
class SubDeviceDiscovery:
    """A discovered subdevice, always backed by a registered template."""

    template_name: str
    subdevice_id: str


class CompileContext:
    """Typed builder exposed to a module during compilation."""

    def __init__(self, profile_id: str, profile_version: Optional[str],
                 abilities: Iterable[str], compiled: CompiledProfile,
                 module: ModuleDefinition) -> None:
        self.profile_id = profile_id
        self.profile_version = profile_version
        self.abilities = frozenset(abilities)
        self.compiled = compiled
        self.module = module
        self._module_entities: set[str] = set()

    def require_namespace(self, namespace: str) -> Optional[NamespaceSpec]:
        spec = self.compiled.namespaces.get(namespace)
        if spec is None:
            self.error(f"namespace {namespace!r} is not declared by the profile")
        return spec

    def add_namespace(self, spec: NamespaceSpec) -> None:
        if not isinstance(spec, NamespaceSpec):
            self.error("add_namespace expects a NamespaceSpec")
            return
        if spec.namespace in self.compiled.namespaces:
            self.error(f"namespace {spec.namespace!r} is already declared")
            return
        self.compiled.namespaces[spec.namespace] = spec

    def add_entity(self, spec: EntitySpec) -> None:
        if not isinstance(spec, EntitySpec):
            self.error("add_entity expects an EntitySpec")
            return
        if spec.requires and not set(spec.requires) <= self.abilities:
            return
        if spec.key in self.compiled.entities:
            self.error(f"entity key {spec.key!r} is already used")
            return
        if spec.key in self._module_entities:
            self.error(f"module entity key {spec.key!r} is duplicated")
            return
        normalized = replace(
            spec,
            uid=frozen_uid(
                spec.platform, spec.key, spec.channel,
                spec.legacy_classifiers))
        self.compiled.entities[normalized.key] = normalized
        self._module_entities.add(normalized.key)

    def add_subdevice(self, template: SubDeviceTemplate) -> None:
        if not isinstance(template, SubDeviceTemplate):
            self.error("add_subdevice expects a SubDeviceTemplate")
            return
        if any(item.uid == template.uid for item in self.compiled.subdevices):
            self.error(f"subdevice template {template.uid!r} is already used")
            return
        self.compiled.subdevices = self.compiled.subdevices + (template,)

    def set_energy(self, spec: EnergySpec) -> None:
        if not isinstance(spec, EnergySpec):
            self.error("set_energy expects an EnergySpec")
            return
        if self.compiled.energy is not None:
            self.error("energy is already declared")
            return
        for meter in (spec.total, spec.today, spec.hour):
            if meter.key in self.compiled.entities:
                self.error(f"energy entity key {meter.key!r} is already used")
                return
        self.compiled.energy = spec
        for meter in (spec.total, spec.today, spec.hour):
            self.compiled.entities[meter.key] = EntitySpec(
                uid=frozen_uid(
                    "sensor", meter.key,
                    self.compiled.entities[spec.source].channel
                    if spec.source in self.compiled.entities else None,
                    (meter.key,)),
                key=meter.key,
                platform="sensor",
                name=meter.name or meter.key,
                device_class="energy",
                unit="kWh",
                legacy_classifiers=(meter.key,),
                requires=spec.requires,
            )

    def warn(self, message: str) -> None:
        self.compiled.warnings.append(f"{self.module.name}: {message}")

    def error(self, message: str) -> None:
        self.compiled.errors.append(f"{self.module.name}: {message}")


_REQUIRED_PROFILE_FIELDS = frozenset({"name", "version", "requires", "options"})


def _validate_options(schema: Optional[Mapping[str, Any]],
                      options: Any) -> list[str]:
    """Validate the small JSON-schema subset allowed for module options."""
    errors: list[str] = []
    if schema is None:
        return errors
    if not isinstance(schema, Mapping):
        return ["module options_schema must be an object"]
    if schema.get("type") == "object":
        if not isinstance(options, Mapping):
            return ["options must be an object"]
        properties = schema.get("properties") or {}
        if not isinstance(properties, Mapping):
            return ["options_schema.properties must be an object"]
        required = schema.get("required") or ()
        for key in required:
            if key not in options:
                errors.append(f"options.{key} is required")
        if schema.get("additionalProperties") is False:
            for key in options:
                if key not in properties:
                    errors.append(f"options.{key} is not allowed")
        for key, subschema in properties.items():
            if key not in options or not isinstance(subschema, Mapping):
                continue
            value = options[key]
            expected = subschema.get("type")
            if expected == "string" and not isinstance(value, str):
                errors.append(f"options.{key} must be a string")
            elif expected == "integer" and (
                    not isinstance(value, int) or isinstance(value, bool)):
                errors.append(f"options.{key} must be an integer")
            elif expected == "number" and (
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)):
                errors.append(f"options.{key} must be a number")
            elif expected == "boolean" and not isinstance(value, bool):
                errors.append(f"options.{key} must be a boolean")
            elif expected == "array" and not isinstance(value, (list, tuple)):
                errors.append(f"options.{key} must be an array")
            enum = subschema.get("enum")
            if enum is not None and value not in enum:
                errors.append(f"options.{key} is not in enum")
            minimum = subschema.get("minimum")
            if (minimum is not None and isinstance(value, (int, float))
                    and not isinstance(value, bool) and value < minimum):
                errors.append(f"options.{key} is below minimum")
            maximum = subschema.get("maximum")
            if (maximum is not None and isinstance(value, (int, float))
                    and not isinstance(value, bool) and value > maximum):
                errors.append(f"options.{key} is above maximum")
    return errors


def apply_behaviors(profile_id: str, profile_version: Optional[str],
                    data: Mapping[str, Any], compiled: CompiledProfile,
                    abilities: Iterable[str],
                    registry: ModuleRegistry) -> None:
    """Apply the profile's ``behavior`` declarations in order."""
    raw = data.get("behavior")
    if raw is None:
        return
    if not isinstance(raw, (list, tuple)):
        compiled.errors.append(f"{profile_id}: behavior must be a list")
        return
    ability_set = frozenset(abilities)
    for index, entry in enumerate(raw):
        prefix = f"{profile_id}: behavior[{index}]"
        if not isinstance(entry, Mapping):
            compiled.errors.append(f"{prefix}: must be an object")
            continue
        unknown = {
            key for key in entry
            if key not in _REQUIRED_PROFILE_FIELDS and not key.startswith("x-")
        }
        if unknown:
            compiled.errors.append(
                f"{prefix}: unknown field(s): " + ", ".join(sorted(unknown)))
            continue
        name = entry.get("name")
        version = entry.get("version")
        if not isinstance(name, str) or not name:
            compiled.errors.append(f"{prefix}: name is required")
            continue
        if not isinstance(version, str) or not version:
            compiled.errors.append(f"{prefix}: version is required")
            continue
        requires = entry.get("requires")
        required_abilities: Tuple[str, ...] = ()
        if requires is not None:
            if not isinstance(requires, Mapping):
                compiled.errors.append(f"{prefix}: requires must be an object")
                continue
            unknown_requires = set(requires) - {"abilities"}
            if unknown_requires:
                compiled.errors.append(
                    f"{prefix}: unknown requires field(s): "
                    + ", ".join(sorted(unknown_requires)))
                continue
            abilities_value = requires.get("abilities")
            if abilities_value is not None:
                if (not isinstance(abilities_value, (list, tuple))
                        or not all(isinstance(item, str) and item
                                   for item in abilities_value)):
                    compiled.errors.append(
                        f"{prefix}: requires.abilities must be a list of strings")
                    continue
                required_abilities = tuple(abilities_value)
        if required_abilities and not set(required_abilities) <= ability_set:
            continue
        module = registry.get(name, version)
        if module is None:
            compiled.errors.append(
                f"{prefix}: unknown module {name}@{version}")
            continue
        if not engine_satisfies(module.min_engine):
            compiled.errors.append(
                f"{prefix}: module requires engine {module.min_engine}")
            continue
        options = entry.get("options", {})
        options_errors = _validate_options(module.options_schema, options)
        for message in options_errors:
            compiled.errors.append(f"{prefix}: {message}")
        if options_errors:
            continue
        context = CompileContext(
            profile_id, profile_version, ability_set, compiled, module)
        try:
            module.compile(context, options if isinstance(options, Mapping) else {})
        except Exception as ex:  # noqa: BLE001 - a module never breaks the device
            compiled.errors.append(f"{prefix}: {type(ex).__name__}: {ex}")
            continue
        compiled.modules = compiled.modules + (f"{name}@{version}",)
        compiled.module_behaviors = compiled.module_behaviors + ((module, options),)


__all__ = [
    "CalendarEventView",
    "CommandRequest",
    "CompileContext",
    "ModuleContractError",
    "ModuleDefinition",
    "ModuleRegistry",
    "RuntimeContext",
    "SubDeviceDiscovery",
    "apply_behaviors",
]

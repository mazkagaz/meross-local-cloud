"""Schema 4 compiler: entity modules + shared capabilities."""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional

from .capabilities import CapabilityDefinition, CapabilityRegistry
from .compiler import _compile_entities, _compile_namespaces, _compile_subdevices
from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    EntityModuleBuildContext,
    EntityModuleDefinition,
    EntityModuleRegistry,
    ModuleBuild,
)
from .models import (
    CommandSpec,
    CompiledProfile,
    EnergyMeter,
    EnergySpec,
    EntitySpec,
    FieldSpec,
    ProfileMeta,
    StateSpec,
)


def _candidate_capability(
        group: CapabilityGroup,
        options: Mapping[str, Any],
        abilities: frozenset[str],
        capabilities: CapabilityRegistry,
) -> Optional[CapabilityDefinition]:
    if options.get("enabled") is False:
        return None
    selected = options.get("select")
    candidates = list(group.candidates)
    if selected:
        candidates = [item for item in candidates if item.name == selected]
    candidates.sort(key=lambda item: item.priority, reverse=True)
    for candidate in candidates:
        capability = capabilities.find(candidate.name, candidate.range)
        if capability is None:
            continue
        if not set(capability.requires_abilities).issubset(abilities):
            continue
        return capability
    return None


def _field_spec(value: Any, default_path: str) -> FieldSpec:
    if isinstance(value, dict):
        return FieldSpec(
            path=str(value.get("path", default_path)),
            scale=value.get("scale"),
            offset=value.get("offset"),
            on_values=tuple(value["on_values"])
            if value.get("on_values") else None,
        )
    if isinstance(value, str):
        return FieldSpec(path=value)
    return FieldSpec(path=default_path)


def _state_spec(capability: CapabilityDefinition, channel: int,
                field: str = "", state_key: str = "value") -> Optional[StateSpec]:
    state = capability.state or {}
    raw_fields = state.get("fields")
    if raw_fields is None:
        raw_fields = {name: name for name in (capability.fields or {})}
    if field:
        if field not in raw_fields:
            return None
        fields = {state_key: _field_spec(raw_fields[field], field)}
    else:
        fields = {
            name: _field_spec(value, name)
            for name, value in raw_fields.items()
        }
    return StateSpec(
        namespace=state.get("namespace", ""),
        channel=channel,
        fields=fields,
        select_path=state.get("select_path"),
        select_key=state.get("select_key"),
    )


class _RuntimeAdapter:
    """Adapt an entity-module runtime factory to the legacy runtime hook."""

    def __init__(self, factory):
        self._factory = factory

    def runtime(self, context, options):
        return self._factory(context, options)


def _build_module(
        profile: ProfileMeta,
        module: EntityModuleDefinition,
        data: Mapping[str, Any],
        identities: Mapping[str, Mapping[str, Any]],
        options: Mapping[str, Any],
        abilities: frozenset[str],
        capabilities: CapabilityRegistry,
        compiled: CompiledProfile,
) -> None:
    context = EntityModuleBuildContext(
        profile_id=profile.id,
        data=data,
        identities=identities,
        options=options,
        abilities=abilities,
        capabilities=capabilities,
    )
    result = module.builder(context) if module.builder is not None else None
    if result is None:
        return
    if not isinstance(result, ModuleBuild):
        compiled.errors.append(f"{module.name}: builder must return ModuleBuild")
        return
    generated = {
        "entities": [dict(item) for item in result.entities if isinstance(item, dict)],
    }
    compiled.entities.update(_compile_entities(
        profile.id, generated, compiled.namespaces, compiled,
        uid_prefix=profile.id, default_device="hub",
        allow_subdevice=False, abilities=abilities))
    if result.subdevices:
        compiled.subdevices = tuple(compiled.subdevices) + _compile_subdevices(
            profile.id, {"subdevices": list(result.subdevices)},
            compiled, abilities)
    if module.runtime_fn is not None:
        compiled.module_behaviors = tuple(compiled.module_behaviors) + (
            (_RuntimeAdapter(module.runtime_fn), dict(options)),)


def _commands(capability: CapabilityDefinition) -> Dict[str, CommandSpec]:
    return {
        name: CommandSpec(
            namespace=command.get("namespace", ""),
            payload=dict(command.get("payload") or {}),
        )
        for name, command in (capability.commands or {}).items()
    }


def _identity(profile: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {
        item.get("key"): item
        for item in profile.get("entities") or []
        if isinstance(item, dict) and item.get("key")
    }


def _module_options(module: Mapping[str, Any]) -> Mapping[str, Any]:
    options = module.get("options")
    return options if isinstance(options, dict) else {}


def _select_capability(
        module: EntityModuleDefinition,
        options: Mapping[str, Any],
        abilities: frozenset[str],
        capabilities: CapabilityRegistry,
) -> Optional[CapabilityDefinition]:
    for composition in module.composes:
        if isinstance(composition, CapabilityGroup):
            group_options = (options.get("capabilities") or {}).get(
                composition.group) or {}
            capability = _candidate_capability(
                composition, group_options, abilities, capabilities)
            if capability is not None:
                return capability
        else:
            capability = capabilities.find(
                composition.name, composition.range)
            if (capability is not None
                    and set(capability.requires_abilities).issubset(abilities)):
                return capability
    return None


def compile_profile_v4(
        profile: ProfileMeta,
        abilities: Optional[Iterable[str]] = None,
        capabilities: Optional[CapabilityRegistry] = None,
        entity_modules: Optional[EntityModuleRegistry] = None,
) -> CompiledProfile:
    from .builtin import DEFAULT_CAPABILITIES, DEFAULT_ENTITY_MODULES

    ability_set = frozenset(abilities or ())
    data = profile.data if isinstance(profile.data, dict) else {}
    compiled = CompiledProfile(
        profile_id=profile.id,
        version=profile.version,
        schema_version=4,
        abilities=tuple(sorted(ability_set)),
    )
    compiled.namespaces = _compile_namespaces(
        profile.id, data, compiled, ability_set)
    identities = _identity(data)
    cap_registry = capabilities or DEFAULT_CAPABILITIES
    module_registry = entity_modules or DEFAULT_ENTITY_MODULES
    module_names = []

    for module_entry in data.get("modules") or []:
        if not isinstance(module_entry, dict):
            compiled.errors.append("module entry is not an object")
            continue
        name = module_entry.get("name")
        version = module_entry.get("version")
        module = module_registry.get(str(name), str(version))
        if module is None:
            compiled.errors.append(f"unknown entity module {name}@{version}")
            continue
        module_names.append(f"{name}@{version}")
        options = _module_options(module_entry)
        if module.builder is not None:
            _build_module(
                profile, module, data, identities, options, ability_set,
                cap_registry, compiled)
            continue
        selected = None
        for template in module.entities:
            mapped = (options.get("entities") or {}).get(template.key)
            if mapped is None:
                mapped = (options.get("entity")
                          if len(module.entities) == 1 else template.key)
            key = mapped or template.key
            identity = identities.get(key)
            if identity is None:
                if template.optional:
                    continue
                compiled.errors.append(
                    f"{module.name}: missing entity identity {key!r}")
                continue
            platform = identity.get("platform", template.platform)
            if platform != template.platform:
                compiled.errors.append(
                    f"{module.name}: entity {key!r} platform {platform!r} "
                    f"does not match {template.platform!r}")
                continue
            if selected is None:
                selected = _select_capability(
                    module, options, ability_set, cap_registry)
            if selected is None:
                compiled.errors.append(
                    f"{module.name}: no capability selected for {key!r}")
                continue
            channel = identity.get("channel")
            channel_int = int(channel) if isinstance(channel, int) else 0
            state = _state_spec(
                selected, channel_int, template.field, template.state_key)
            if state is None:
                if template.optional:
                    continue
                compiled.errors.append(
                    f"{module.name}: capability {selected.name} has no field "
                    f"{template.field!r}")
                continue
            entity = EntitySpec(
                uid=key,
                key=key,
                platform=platform,
                channel=channel_int,
                name=identity.get("name") or template.defaults.get("name"),
                device_class=identity.get("device_class")
                or template.defaults.get("device_class"),
                entity_category=identity.get("entity_category"),
                unit=identity.get("unit") or template.defaults.get("unit"),
                min_value=identity.get("min_value"),
                max_value=identity.get("max_value"),
                step=identity.get("step"),
                device=identity.get("device", "hub"),
                channel_template=channel == "$channels",
                mode=identity.get("mode"),
                state=state,
                commands=_commands(selected),
                capabilities=dict(selected.fields),
                legacy_classifiers=tuple(identity.get("legacy_classifiers") or ()),
                requires=tuple(selected.requires_abilities),
            )
            compiled.entities[key] = entity

    compiled.subdevices = tuple(compiled.subdevices) + _compile_subdevices(
        profile.id, data, compiled, ability_set)

    for module_entry in data.get("modules") or []:
        if not isinstance(module_entry, dict):
            continue
        if module_entry.get("name") != "meross.energy":
            continue
        options = _module_options(module_entry)
        source = options.get("source", "power")
        if source not in compiled.entities:
            compiled.errors.append(
                f"meross.energy: missing source entity {source!r}")
            continue
        compiled.energy = EnergySpec(
            source=source,
            total=EnergyMeter(key="energy_total", name="Energy total"),
            today=EnergyMeter(key="energy_today", name="Energy today"),
            hour=EnergyMeter(key="energy_hour", name="Energy hour"),
        )
        source_spec = compiled.entities[source]
        for key, name in (
                ("energy_total", "Energy total"),
                ("energy_today", "Energy today"),
                ("energy_hour", "Energy hour")):
            compiled.entities[key] = EntitySpec(
                uid=f"{profile.id}:energy:{key}",
                key=key,
                platform="sensor",
                channel=source_spec.channel,
                name=name,
                device_class="energy",
                unit="kWh",
                legacy_classifiers=(key,),
            )
        break
    compiled.modules = tuple(module_names)
    return compiled


__all__ = ["compile_profile_v4"]

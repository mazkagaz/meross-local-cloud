"""Schema 4 compiler: entity modules + shared capabilities."""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional

from .capabilities import CapabilityDefinition, CapabilityRegistry
from .compiler import _compile_namespaces
from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    EntityModuleDefinition,
    EntityModuleRegistry,
)
from .models import (
    CommandSpec,
    CompiledProfile,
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


def _state_spec(capability: CapabilityDefinition,
                channel: int) -> StateSpec:
    state = capability.state or {}
    fields = {
        name: FieldSpec(path=path)
        for name, path in (state.get("fields") or {}).items()
    }
    if not fields:
        fields = {
            name: FieldSpec(path=name)
            for name in (capability.fields or {})
        }
    return StateSpec(
        namespace=state.get("namespace", ""),
        channel=channel,
        fields=fields,
        select_path=state.get("select_path"),
        select_key=state.get("select_key"),
    )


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
        for template in module.entities:
            key = options.get("entity") or template.key
            identity = identities.get(key)
            if identity is None:
                compiled.errors.append(
                    f"{module.name}: missing entity identity {key!r}")
                continue
            platform = identity.get("platform", template.platform)
            if platform != template.platform:
                compiled.errors.append(
                    f"{module.name}: entity {key!r} platform {platform!r} "
                    f"does not match {template.platform!r}")
                continue
            selected = None
            for composition in module.composes:
                if isinstance(composition, CapabilityGroup):
                    group_options = (options.get("capabilities") or {}).get(
                        composition.group) or {}
                    capability = _candidate_capability(
                        composition, group_options, ability_set, cap_registry)
                    if capability is not None:
                        selected = capability
                        break
                else:
                    capability = cap_registry.find(
                        composition.name, composition.range)
                    if (capability is not None
                            and set(capability.requires_abilities).issubset(
                                ability_set)):
                        selected = capability
                        break
            if selected is None:
                compiled.errors.append(
                    f"{module.name}: no capability selected for {key!r}")
                continue
            channel = identity.get("channel")
            channel_int = int(channel) if isinstance(channel, int) else 0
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
                state=_state_spec(selected, channel_int),
                commands=_commands(selected),
                capabilities=dict(selected.fields),
                legacy_classifiers=tuple(identity.get("legacy_classifiers") or ()),
                requires=tuple(selected.requires_abilities),
            )
            compiled.entities[key] = entity

    compiled.modules = tuple(module_names)
    return compiled


__all__ = ["compile_profile_v4"]

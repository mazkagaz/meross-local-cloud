"""Schema 4 compiler: entity modules + shared capabilities."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import re
from typing import Any, Dict, Iterable, Mapping, Optional

from packaging.version import InvalidVersion, Version

from .capabilities import CapabilityDefinition, CapabilityRegistry
from .compiler import (
    _compile_entities, _compile_entity, _compile_namespaces,
    _compile_subdevices,
)
from .entity_plan import (
    EntityPlan,
    PlanCommand,
    PlanField,
    PlanState,
    Provenance,
)
from .registry import engine_satisfies
from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    CommandBinding,
    EntityModuleBuildContext,
    EntityModuleDefinition,
    EntityModuleRegistry,
    EntityTemplate,
    FieldBinding,
    ModuleBuild,
)
from .models import (
    EXCEPTION_RECORD_VERSION,
    CommandSpec,
    CompiledProfile,
    EnergyMeter,
    EnergySpec,
    EntitySpec,
    FieldSpec,
    NamespaceSpec,
    frozen_uid,
    ProfileMeta,
    StateSpec,
    exception_record_contract,
)


def _schema_errors(schema: Mapping[str, Any], value: Any,
                   path: str = "") -> list[str]:
    """Validate the small JSON-schema subset used by module options."""
    if not isinstance(schema, dict):
        return []
    errors: list[str] = []
    expected = schema.get("type")
    type_ok = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float))
        and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
    }
    if expected in type_ok and not type_ok[expected]:
        return [f"{path + ': ' if path else ''}expected {expected}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path + ': ' if path else ''}not in enum")
    if isinstance(value, str) and isinstance(schema.get("pattern"), str):
        import re
        if re.search(schema["pattern"], value) is None:
            errors.append(f"{path + ': ' if path else ''}does not match pattern")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path + ': ' if path else ''}below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path + ': ' if path else ''}above maximum")
    if isinstance(value, dict):
        required = schema.get("required") or []
        for key in required:
            if key not in value:
                errors.append(
                    f"{path + '.' if path else ''}{key}: required")
        properties = schema.get("properties") or {}
        for key, item in value.items():
            child = path + "." + key if path else key
            if key in properties:
                errors.extend(_schema_errors(properties[key], item, child))
                continue
            additional = schema.get("additionalProperties", True)
            if additional is False:
                errors.append(f"{child}: additional property not allowed")
            elif isinstance(additional, dict):
                errors.extend(_schema_errors(additional, item, child))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            child = f"{path}[{index}]" if path else f"[{index}]"
            errors.extend(_schema_errors(schema["items"], item, child))
    return errors


def _option_errors(schema: Mapping[str, Any], options: Mapping[str, Any],
                   prefix: str, errors: list) -> bool:
    if not schema:
        return True
    found = _schema_errors(schema, options)
    errors.extend(f"{prefix}: {error}" for error in found)
    return not found


_FIRMWARE_WHITESPACE = " \t\n\r\v\f"
_FIRMWARE_SEPARATOR_RE = re.compile(r"[ \t\n\r\v\f]+")
_FIRMWARE_CLAUSE_RE = re.compile(
    r"(>=|<=|==|>|<)?([0-9]\S*)", re.ASCII)


def _firmware_matches(
        spec: Any, firmware: Optional[str], *, errors: list, path: str) -> bool:
    if spec is None:
        return True
    if not isinstance(spec, str):
        errors.append(f"{path}: invalid firmware constraint")
        return False
    text = spec.strip(_FIRMWARE_WHITESPACE)
    if any(char.isspace() and char not in _FIRMWARE_WHITESPACE
           for char in text):
        errors.append(f"{path}: invalid firmware constraint")
        return False
    if text in ("", "*"):
        return True
    parsed = []
    for clause in _FIRMWARE_SEPARATOR_RE.split(text):
        match = _FIRMWARE_CLAUSE_RE.fullmatch(clause)
        if match is None:
            errors.append(f"{path}: invalid firmware constraint")
            return False
        try:
            required = Version(match.group(2))
        except InvalidVersion:
            errors.append(f"{path}: invalid firmware constraint")
            return False
        parsed.append((match.group(1) or "==", required))
    if firmware is None:
        return False
    try:
        current = Version(str(firmware))
    except InvalidVersion:
        return False
    for operator, required in parsed:
        if operator == ">=" and not current >= required:
            return False
        if operator == "<=" and not current <= required:
            return False
        if operator == ">" and not current > required:
            return False
        if operator == "<" and not current < required:
            return False
        if operator == "==" and current != required:
            return False
    return True


def _capability_admission(
        capability: CapabilityDefinition, *,
        abilities: frozenset[str],
        unknown_abilities: bool = False,
        observed_caps: frozenset[str] = frozenset(),
        ignored_namespaces: frozenset[str] = frozenset(),
        ignored_abilities: frozenset[str] = frozenset(),
        errors: Optional[list] = None,
) -> bool:
    namespaces = sorted(
        set(capability.consumes_namespaces) & ignored_namespaces)
    if namespaces:
        if errors is not None:
            errors.append(
                f"{capability.name}: ignored namespace {namespaces[0]!r} "
                "is required")
        return False
    if unknown_abilities:
        return True
    ignored = sorted(
        set(capability.requires_abilities) & ignored_abilities)
    if ignored:
        if errors is not None:
            errors.append(
                f"{capability.name}: explicitly ignored ability "
                f"{ignored[0]!r} is required")
        return False
    if capability.name in observed_caps:
        return True
    return set(capability.requires_abilities).issubset(abilities)


def _exception_record(
        kind: str, target: str, action: str, entry: Mapping[str, Any],
        matched: bool) -> Dict[str, Any]:
    """Build one detached V2 record without running late validation."""
    provenance = deepcopy({
        key: entry.get(key)
        for key in ("firmware", "evidence", "activate", "entities", "reason")
    })
    return {
        "kind": kind,
        "target": target,
        "action": action,
        **provenance,
        "applied": matched,
        "record_version": EXCEPTION_RECORD_VERSION,
    }


def _namespace_exceptions(
        data: Mapping[str, Any], errors: list,
        firmware: Optional[str] = None,
        records: Optional[list] = None,
) -> tuple[list[dict], set[str]]:
    exceptions = data.get("exceptions")
    if not isinstance(exceptions, dict):
        return [], set()
    section = exceptions.get("namespaces") or {}
    if not isinstance(section, dict):
        errors.append("exceptions.namespaces must be an object")
        return [], set()
    observed, ignored = [], set()
    for action in ("observe", "ignore"):
        entries = section.get(action) or []
        if not isinstance(entries, list):
            errors.append(f"exceptions.namespaces.{action} must be a list")
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict) or not isinstance(
                    entry.get("namespace"), str):
                errors.append(
                    f"exceptions.namespaces.{action}: namespace is required")
                continue
            matched = _firmware_matches(
                entry.get("firmware"), firmware, errors=errors,
                path=f"exceptions.namespaces.{action}[{index}].firmware")
            if records is not None:
                records.append(_exception_record(
                    "namespace", entry["namespace"], action, entry, matched))
            if not matched:
                continue
            if action == "observe":
                observed.append(entry)
            else:
                ignored.add(entry["namespace"])
    return observed, ignored


def _candidate_capability(
        group: CapabilityGroup,
        options: Mapping[str, Any],
        abilities: frozenset[str],
        capabilities: CapabilityRegistry,
        unknown_abilities: bool = False,
        errors: Optional[list] = None,
        observed_caps: frozenset[str] = frozenset(),
        ignored_namespaces: frozenset[str] = frozenset(),
        ignored_abilities: frozenset[str] = frozenset(),
) -> Optional[CapabilityDefinition]:
    if options.get("enabled") is False:
        return None
    selected = options.get("select")
    candidates = list(group.candidates)
    if selected:
        candidates = [item for item in candidates if item.name == selected]
        if not candidates:
            if errors is not None:
                errors.append(
                    f"capability select {selected!r} is not in group "
                    f"{group.group!r}")
            return None
    viable = []
    for candidate in candidates:
        capability = capabilities.find(candidate.name, candidate.range)
        if capability is None:
            continue
        if not _capability_admission(
                capability, abilities=abilities,
                unknown_abilities=unknown_abilities,
                observed_caps=observed_caps,
                ignored_namespaces=ignored_namespaces,
                ignored_abilities=ignored_abilities, errors=errors):
            continue
        cap_options = options.get("options") or {}
        if errors is not None and not _option_errors(
                capability.options_schema, cap_options,
                f"{capability.name} options", errors):
            continue
        priority = (candidate.priority + capability.priority
                    + int(options.get("priority", 0)))
        viable.append((priority, candidate.name, capability))
    if not viable:
        return None
    viable.sort(key=lambda item: (item[0], item[1]), reverse=True)
    if len(viable) > 1 and viable[0][0] == viable[1][0]:
        if errors is not None:
            errors.append(
                f"capability priority tie in group {group.group!r} at "
                f"priority {viable[0][0]}")
        return None
    return viable[0][2]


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
        select_last=bool(state.get("select_last")),
    )


class _RuntimeAdapter:
    """Adapt an entity-module runtime factory to the legacy runtime hook."""

    def __init__(self, factory):
        self._factory = factory

    def runtime(self, context, options):
        return self._factory(context, options)


def _module_capabilities(
        module: EntityModuleDefinition,
        options: Mapping[str, Any],
        abilities: frozenset[str],
        capabilities: CapabilityRegistry,
        unknown_abilities: bool = False,
        errors: Optional[list] = None,
        observed_caps: frozenset[str] = frozenset(),
        ignored_namespaces: frozenset[str] = frozenset(),
        ignored_abilities: frozenset[str] = frozenset(),
) -> Dict[str, CapabilityDefinition]:
    selected: Dict[str, CapabilityDefinition] = {}
    for composition in module.composes:
        if isinstance(composition, CapabilityGroup):
            group_options = (options.get("capabilities") or {}).get(
                composition.group) or {}
            capability = _candidate_capability(
                composition, group_options, abilities, capabilities,
                unknown_abilities, errors, observed_caps,
                ignored_namespaces, ignored_abilities)
            if capability is not None:
                selected[composition.group] = capability
        else:
            capability = capabilities.find(
                composition.name, composition.range)
            if capability is not None and _capability_admission(
                    capability, abilities=abilities,
                    unknown_abilities=unknown_abilities,
                    observed_caps=observed_caps,
                    ignored_namespaces=ignored_namespaces,
                    ignored_abilities=ignored_abilities, errors=errors):
                selected[composition.name] = capability
    return selected


_REQUIREMENT_RE = re.compile(
    r"^\s*(>=|<=|==|>|<)?\s*([0-9][0-9A-Za-z.\-]*)\s*$")
_OPTIONAL_MIN_ENGINE = Version("3.4.0")


def _module_supports_optional(module: EntityModuleDefinition) -> bool:
    return (module.builder is None
            and any(template.state or template.movement or template.commands
                    for template in module.entities))


def _module_is_active(
        module: EntityModuleDefinition,
        selected: Mapping[str, CapabilityDefinition],
) -> bool:
    for composition in module.composes:
        key = (composition.group
               if isinstance(composition, CapabilityGroup)
               else composition.name)
        if key not in selected:
            return False
    return True


def _optional_requires_engine_ok(requirement: Any) -> bool:
    if not isinstance(requirement, str):
        return False
    match = _REQUIREMENT_RE.fullmatch(requirement)
    if match is None:
        return False
    operator = match.group(1) or ">="
    if operator not in (">=", ">", "=="):
        return False
    try:
        required = Version(match.group(2))
    except InvalidVersion:
        return False
    return required >= _OPTIONAL_MIN_ENGINE


def _reserve_inactive_identities(
        module: EntityModuleDefinition,
        options: Mapping[str, Any],
        identities: Mapping[str, Mapping[str, Any]],
        compiled: CompiledProfile,
        claimed: set[str],
        reserved: set[str],
) -> None:
    for template in module.entities:
        mapped = (options.get("entities") or {}).get(template.key)
        key = mapped or template.key
        if key not in identities:
            continue
        if key in compiled.entities or key in compiled.plans or key in reserved:
            compiled.errors.append(
                f"{compiled.profile_id}: collision on entity key {key!r}")
        claimed.add(key)
        reserved.add(key)


def _overlap_justification(payload: Any) -> str:
    reason = payload.get("x-allow-overlap") if isinstance(payload, dict) else None
    return reason.strip() if isinstance(reason, str) else ""


def _add_capability_payloads(
        profile: ProfileMeta,
        selected: Iterable[CapabilityDefinition],
        compiled: CompiledProfile,
        abilities: frozenset[str],
) -> None:
    profile_payloads = (profile.data or {}).get("payloads") or {}
    for capability in selected:
        if capability.payloads:
            namespaces = _compile_namespaces(
                f"{profile.id}:{capability.name}",
                {"payloads": dict(capability.payloads)}, compiled, abilities)
            for namespace, spec in namespaces.items():
                if namespace in profile_payloads:
                    payload = profile_payloads[namespace]
                    if _overlap_justification(payload):
                        continue
                    if isinstance(payload, dict) and "x-allow-overlap" in payload:
                        compiled.errors.append(
                            f"{capability.name}: namespace {namespace} requires "
                            "a non-empty x-allow-overlap justification")
                        continue
                    compiled.errors.append(
                        f"{capability.name}: namespace {namespace} belongs to the "
                        "capability and cannot be declared in profile payloads "
                        "without x-allow-overlap")
                    continue
                if namespace in compiled.namespaces:
                    compiled.errors.append(
                        f"{capability.name}: namespace {namespace} declared twice")
                    continue
                compiled.namespaces[namespace] = spec
        for namespace in capability.consumes_namespaces:
            if namespace not in compiled.namespaces:
                compiled.errors.append(
                    f"{capability.name}: consumes unknown namespace "
                    f"{namespace!r}")


def _check_global_payload_overlap(
        profile: ProfileMeta,
        capabilities: CapabilityRegistry,
        compiled: CompiledProfile,
) -> None:
    """Reject profile payloads that a capability owns, even if unused today."""
    profile_payloads = (profile.data or {}).get("payloads") or {}
    if not profile_payloads:
        return
    owners: Dict[str, str] = {}
    for item in capabilities.manifest():
        for namespace in (item.get("payloads") or {}):
            owners.setdefault(namespace, item["name"])
    for namespace, payload in profile_payloads.items():
        owner = owners.get(namespace)
        if owner is None:
            continue
        if _overlap_justification(payload):
            continue
        if isinstance(payload, dict) and "x-allow-overlap" in payload:
            compiled.errors.append(
                f"{owner}: namespace {namespace} requires a non-empty "
                "x-allow-overlap justification")
            continue
        compiled.errors.append(
            f"{owner}: namespace {namespace} belongs to the capability and "
            "cannot be declared in profile payloads without x-allow-overlap")


def _binding_state(
        template: EntityTemplate,
        bindings: Iterable[FieldBinding],
        selected: Mapping[str, CapabilityDefinition],
        compiled: CompiledProfile,
        with_channel: bool = True,
) -> Optional[tuple[Dict[str, Any], Dict[str, Provenance]]]:
    namespace = None
    fields: Dict[str, Any] = {}
    provenance: Dict[str, Provenance] = {}
    paths: Dict[str, Provenance] = {}
    select_path = select_key = None
    state_scale = None
    state_last = False
    for binding in bindings:
        capability = selected.get(binding.group)
        if capability is None:
            compiled.errors.append(
                f"{template.key}: capability group {binding.group!r} is not selected")
            return None
        state = capability.movement if binding.movement else capability.state
        if not state:
            compiled.errors.append(
                f"{template.key}: {capability.name} has no "
                f"{'movement' if binding.movement else 'state'}")
            return None
        current = state.get("namespace", "")
        if namespace is None:
            namespace = current
            select_path = state.get("select_path")
            select_key = state.get("select_key")
            state_last = bool(state.get("select_last"))
            state_scale = state.get("scale")
        elif (namespace != current
              or select_path != state.get("select_path")):
            compiled.errors.append(
                f"{template.key}: bindings span multiple state namespaces")
            return None
        raw_fields = state.get("fields") or {}
        raw = raw_fields.get(binding.field)
        if isinstance(raw, dict):
            field = dict(raw)
        elif isinstance(raw, str):
            field = {"path": raw}
        elif raw is None:
            compiled.errors.append(
                f"{template.key}: {capability.name} has no field "
                f"{binding.field!r}")
            return None
        else:
            field = {"path": str(raw)}
        if binding.scale is not None:
            field["scale"] = binding.scale
        if binding.offset is not None:
            field["offset"] = binding.offset
        if binding.on_values is not None:
            field["on_values"] = list(binding.on_values)
        origin = Provenance("capability", capability.name, binding.field)
        if binding.key in fields:
            compiled.errors.append(
                f"{template.key}: collision on state field {binding.key!r}")
            return None
        path = str(field.get("path", ""))
        if path in paths:
            compiled.errors.append(
                f"{template.key}: collision on state path {path!r} "
                f"({paths[path].name} and {capability.name})")
            return None
        paths[path] = origin
        provenance[binding.key] = origin
        fields[binding.key] = field
    raw: Dict[str, Any] = {
        "namespace": namespace,
        "fields": fields,
    }
    if with_channel:
        raw["channel"] = "$channel"
    if select_path is not None:
        raw["select"] = {
            "path": select_path, "key": select_key,
            **({"last": True} if state_last else {}),
        }
    if state_scale is not None:
        raw["scale"] = state_scale
    return raw, provenance


def _binding_commands(
        template: EntityTemplate,
        selected: Mapping[str, CapabilityDefinition],
        compiled: CompiledProfile,
) -> tuple[Dict[str, Any], Dict[str, Provenance]]:
    commands = {}
    provenance = {}
    for binding in template.commands:
        capability = selected.get(binding.group)
        if capability is None:
            compiled.errors.append(
                f"{template.key}: capability group {binding.group!r} is not selected")
            continue
        command = (capability.commands or {}).get(binding.command)
        if not isinstance(command, dict):
            compiled.errors.append(
                f"{template.key}: {capability.name} has no command "
                f"{binding.command!r}")
            continue
        alias = binding.alias or binding.command
        if alias in commands:
            compiled.errors.append(
                f"{template.key}: collision on command {alias!r}")
            continue
        commands[alias] = {
            "namespace": command.get("namespace", ""),
            "payload": dict(command.get("payload") or {}),
            **({"value_scale": command["value_scale"]}
               if command.get("value_scale") is not None else {}),
        }
        provenance[alias] = Provenance(
            "capability", capability.name, binding.command)
    return commands, provenance


def _plan_state(raw: Mapping[str, Any],
                provenance: Mapping[str, Provenance]) -> PlanState:
    fields = {}
    for name, field in raw["fields"].items():
        fields[name] = PlanField(
            path=str(field.get("path", "")),
            provenance=provenance[name],
            scale=field.get("scale"),
            offset=field.get("offset"),
            on_values=tuple(field["on_values"])
            if field.get("on_values") is not None else None,
        )
    select = raw.get("select") or {}
    return PlanState(
        namespace=str(raw.get("namespace", "")),
        channel=raw.get("channel"),
        fields=fields,
        select_path=select.get("path"),
        select_key=select.get("key"),
        select_last=bool(select.get("last")),
        scale=raw.get("scale"),
    )


def _plan_state_raw(state) -> Dict[str, Any]:
    fields = {}
    for name, field in state.fields.items():
        item = {"path": field.path}
        if field.scale is not None:
            item["scale"] = field.scale
        if field.offset is not None:
            item["offset"] = field.offset
        if field.on_values is not None:
            item["on_values"] = list(field.on_values)
        fields[name] = item
    raw = {"namespace": state.namespace, "channel": state.channel,
           "fields": fields}
    if state.select_path is not None:
        raw["select"] = {
            "path": state.select_path, "key": state.select_key,
            **({"last": True} if state.select_last else {}),
        }
    if state.scale is not None:
        raw["scale"] = state.scale
    return raw


def _apply_plan_raw(raw: Dict[str, Any], plan: EntityPlan) -> None:
    if plan.state is not None:
        raw["state"] = _plan_state_raw(plan.state)
    if plan.movement is not None:
        raw["movement"] = _plan_state_raw(plan.movement)
    if plan.commands:
        raw["commands"] = {
            name: {
                "namespace": command.namespace,
                "payload": dict(command.payload),
                **({"value_scale": command.value_scale}
                   if command.value_scale is not None else {}),
            }
            for name, command in plan.commands.items()
        }


def _compile_bound_entity(
        profile: ProfileMeta,
        template: EntityTemplate,
        identity: Mapping[str, Any],
        selected: Mapping[str, CapabilityDefinition],
        compiled: CompiledProfile,
        abilities: frozenset[str],
        options: Optional[Mapping[str, Any]] = None,
        plan_transform=None,
) -> None:
    key = identity.get("key") or template.key
    platform = identity.get("platform", template.platform)
    if platform != template.platform:
        compiled.errors.append(
            f"{profile.id}: entity {key!r} platform {platform!r} does not "
            f"match {template.platform!r}")
        return
    channel = identity.get("channel")
    if key in compiled.plans or key in compiled.entities:
        compiled.errors.append(
            f"{profile.id}: collision on entity key {key!r}")
        return

    def _optional_fields_available() -> bool:
        if not template.optional:
            return True
        for binding in (*template.state, *template.movement):
            capability = selected.get(binding.group)
            if capability is None:
                return False
            state = capability.movement if binding.movement else capability.state
            if not state or binding.field not in (state.get("fields") or {}):
                return False
        return True

    if not _optional_fields_available():
        return
    raw: Dict[str, Any] = dict(template.defaults)
    raw.update({"key": key, "platform": platform,
                "channel": channel})
    for field in (
            "name", "device_class", "entity_category", "unit", "min_value",
            "max_value", "step", "device", "mode", "legacy_classifiers"):
        value = identity.get(field)
        if value is not None:
            raw[field] = value
    state = state_provenance = None
    if template.state:
        pair = _binding_state(
            template, template.state, selected, compiled,
            with_channel=not template.channelless)
        if pair is None:
            return
        state, state_provenance = pair
        raw["state"] = state
    movement = movement_provenance = None
    if template.movement:
        pair = _binding_state(
            template, template.movement, selected, compiled,
            with_channel=not template.channelless)
        if pair is None:
            return
        movement, movement_provenance = pair
        raw["movement"] = movement
    commands, command_provenance = _binding_commands(
        template, selected, compiled)
    if commands:
        raw["commands"] = commands
    if template.quirks:
        raw["quirks"] = [dict(item) for item in template.quirks]
    if template.expose_capabilities:
        merged = {}
        for capability in selected.values():
            merged.update(capability.fields)
        if merged:
            raw["capabilities"] = merged
    provenance_items = [
        Provenance("profile", profile.id, key),
        *((state_provenance or {}).values()),
        *((movement_provenance or {}).values()),
        *command_provenance.values(),
    ]
    plan = EntityPlan(
        key=key,
        platform=platform,
        channel=channel,
        identity=dict(identity),
        state=_plan_state(state, state_provenance) if state else None,
        movement=(
            _plan_state(movement, movement_provenance) if movement else None),
        commands={
            name: PlanCommand(
                namespace=command["namespace"],
                payload=command["payload"],
                provenance=command_provenance[name],
                value_scale=command.get("value_scale"),
            )
            for name, command in commands.items()
        },
        capabilities=dict(template.defaults.get("capabilities") or {}),
        quirks=tuple(dict(item) for item in template.quirks),
        provenance=tuple(dict.fromkeys(provenance_items)),
    )
    if plan_transform is not None:
        plan = plan_transform(plan, options or {})
    _apply_plan_raw(raw, plan)
    errors: list = []
    entity = _compile_entity(
        profile.id, raw, compiled.namespaces, errors,
        default_device="hub",
        allow_subdevice=False,
        requires=tuple(sorted(set().union(*(
            capability.requires_abilities for capability in selected.values()
        )))),
    )
    if errors:
        compiled.errors.extend(errors)
        return
    compiled.plans[entity.key] = plan
    compiled.entities[entity.key] = entity


def _build_module(
        profile: ProfileMeta,
        module: EntityModuleDefinition,
        data: Mapping[str, Any],
        identities: Mapping[str, Mapping[str, Any]],
        options: Mapping[str, Any],
        abilities: frozenset[str],
        capabilities: CapabilityRegistry,
        compiled: CompiledProfile,
        active_quirks: Mapping[str, dict] = {},
        reserved: Optional[set[str]] = None,
) -> set[str]:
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
        return set()
    if not isinstance(result, ModuleBuild):
        compiled.errors.append(f"{module.name}: builder must return ModuleBuild")
        return set()
    declared = {template.key for template in module.entities}
    declared.update((options.get("entities") or {}).values())
    seen = set()
    emitted = set()
    for item in result.entities:
        if not isinstance(item, dict):
            compiled.errors.append(
                f"{module.name}: builder entity must be an object")
            continue
        key = item.get("key")
        if key not in declared:
            compiled.errors.append(
                f"{module.name}: undeclared builder entity {key!r}")
            continue
        if key in seen or key in compiled.entities or key in compiled.plans:
            compiled.errors.append(
                f"{module.name}: collision on entity key {key!r}")
            continue
        if reserved and key in reserved:
            compiled.errors.append(
                f"{module.name}: collision on entity key {key!r}")
            continue
        seen.add(key)
        item["quirks"] = _entity_quirks(
            item.get("quirks") or (), active_quirks, key, compiled.errors)
        generated = {"entities": [dict(item)]}
        entities = _compile_entities(
            profile.id, generated, compiled.namespaces, compiled,
            default_device="hub",
            allow_subdevice=False, abilities=abilities)
        for entity in entities.values():
            compiled.entities[entity.key] = entity
            emitted.add(entity.key)
            compiled.plans[entity.key] = EntityPlan(
                key=entity.key,
                platform=entity.platform,
                channel=entity.channel,
                identity=dict(item),
                provenance=(Provenance(
                    "module", module.name, entity.key),),
            )
    if result.subdevices:
        compiled.subdevices = tuple(compiled.subdevices) + _compile_subdevices(
            profile.id, {"subdevices": list(result.subdevices)},
            compiled, abilities)
    if module.runtime_fn is not None:
        compiled.module_behaviors = tuple(compiled.module_behaviors) + (
            (_RuntimeAdapter(module.runtime_fn), dict(options)),)
    return emitted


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


def _quirk_definitions(module: EntityModuleDefinition,
                       errors: list) -> dict[str, dict]:
    definitions = {}
    for raw in module.quirks:
        if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
            errors.append(f"{module.name}: quirk declaration is malformed")
            continue
        name = raw["name"]
        entities = raw.get("entities")
        if (not isinstance(entities, (list, tuple)) or not entities
                or not all(isinstance(item, str) for item in entities)):
            errors.append(
                f"{module.name}: quirk {name!r} requires entities")
            continue
        declared = {template.key for template in module.entities}
        for key in entities:
            if key not in declared:
                errors.append(
                    f"{module.name}: quirk {name!r} targets undeclared "
                    f"entity {key!r}")
        if name in definitions:
            errors.append(f"{module.name}: duplicate quirk {name!r}")
            continue
        definitions[name] = dict(raw)
    return definitions


def _invoked_quirks(module_entry: Mapping[str, Any],
                    definitions: Mapping[str, dict],
                    errors: list) -> dict[str, dict]:
    invocations = module_entry.get("quirks")
    if invocations is None:
        return {}
    if not isinstance(invocations, list):
        errors.append("modules[].quirks must be a list")
        return {}
    active = {}
    for raw in invocations:
        if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
            errors.append("modules[].quirks entry is malformed")
            continue
        name = raw["name"]
        if name not in definitions:
            errors.append(f"module quirk {name!r} is not declared")
            continue
        params = dict(definitions[name].get("params") or {})
        if isinstance(raw.get("params"), dict):
            params.update(raw["params"])
        active[name] = {
            "name": name,
            "version": definitions[name].get("version"),
            "entities": tuple(definitions[name]["entities"]),
            "params": params,
        }
    return active


def _entity_quirks(existing: Iterable[Mapping[str, Any]],
                   active: Mapping[str, dict],
                   key: str,
                   errors: list) -> list[dict]:
    result = [dict(item) for item in existing]
    for name, quirk in active.items():
        if key not in quirk["entities"]:
            continue
        prior = next((item for item in result
                      if item.get("name") == name), None)
        if prior is not None:
            if (prior.get("version") not in (None, quirk["version"])):
                errors.append(
                    f"quirk {name!r} version mismatch for {key!r}")
            result = [item for item in result if item.get("name") != name]
        result.append(dict(quirk))
    return result


def _select_capability(
        module: EntityModuleDefinition,
        options: Mapping[str, Any],
        abilities: frozenset[str],
        capabilities: CapabilityRegistry,
        unknown_abilities: bool = False,
        errors: Optional[list] = None,
        observed_caps: frozenset[str] = frozenset(),
        ignored_namespaces: frozenset[str] = frozenset(),
        ignored_abilities: frozenset[str] = frozenset(),
) -> Optional[CapabilityDefinition]:
    for composition in module.composes:
        if isinstance(composition, CapabilityGroup):
            group_options = (options.get("capabilities") or {}).get(
                composition.group) or {}
            capability = _candidate_capability(
                composition, group_options, abilities, capabilities,
                unknown_abilities, errors, observed_caps,
                ignored_namespaces, ignored_abilities)
            if capability is not None:
                return capability
        else:
            capability = capabilities.find(
                composition.name, composition.range)
            if capability is not None and _capability_admission(
                    capability, abilities=abilities,
                    unknown_abilities=unknown_abilities,
                    observed_caps=observed_caps,
                    ignored_namespaces=ignored_namespaces,
                    ignored_abilities=ignored_abilities, errors=errors):
                return capability
    return None


def _compile_exceptions(
        data: Mapping[str, Any], abilities: set[str], errors: list,
        firmware: Optional[str] = None,
        records: Optional[list] = None,
) -> set[str]:
    exceptions = data.get("exceptions")
    if exceptions is None:
        return set()
    if not isinstance(exceptions, dict):
        errors.append("exceptions must be an object")
        return set()
    abilities_section = exceptions.get("abilities") or {}
    if not isinstance(abilities_section, dict):
        errors.append("exceptions.abilities must be an object")
        return set()
    ignored_abilities = set()
    for action in ("add", "ignore"):
        entries = abilities_section.get(action) or []
        if not isinstance(entries, list):
            errors.append(f"exceptions.abilities.{action} must be a list")
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict) or not isinstance(
                    entry.get("ability"), str):
                errors.append(
                    f"exceptions.abilities.{action}: ability is required")
                continue
            matched = _firmware_matches(
                entry.get("firmware"), firmware, errors=errors,
                path=f"exceptions.abilities.{action}[{index}].firmware")
            if records is not None:
                records.append(_exception_record(
                    "ability", entry["ability"], action, entry, matched))
            if not matched:
                continue
            if action == "add":
                abilities.add(entry["ability"])
            else:
                abilities.discard(entry["ability"])
                ignored_abilities.add(entry["ability"])
    namespaces_section = exceptions.get("namespaces") or {}
    if not isinstance(namespaces_section, dict):
        errors.append("exceptions.namespaces must be an object")
    return ignored_abilities


def _apply_legacy_activation(
        record: Dict[str, Any], activate: str,
        declared: Dict[str, EntityModuleDefinition], compiled: CompiledProfile,
        inactive_modules: Optional[frozenset[str]]) -> None:
    """Preserve the historical manual/legacy record contract."""
    module = declared.get(activate)
    if module is None:
        compiled.errors.append(
            f"exception activate: module {activate!r} is not declared")
        record["applied"] = False
        record["reason"] = "module not declared"
        return
    entities = record.get("entities")
    if (not isinstance(entities, (list, tuple)) or not entities
            or not all(isinstance(item, str) for item in entities)):
        compiled.errors.append(
            f"exception activate {activate!r}: entities are required")
        record["applied"] = False
        record["reason"] = "invalid entities"
        return
    templates = {item.key: item for item in module.entities}
    inactive = activate in (inactive_modules or frozenset())
    for key in entities:
        if key not in templates:
            compiled.errors.append(
                f"exception activate {activate!r}: entity {key!r} "
                "is not declared")
            record["applied"] = False
            record["reason"] = "entity not declared"
        elif inactive:
            compiled.errors.append(
                f"exception activate {activate!r}: entity {key!r} "
                "is not active")
            record["applied"] = False
            record["reason"] = "entity not active"
        elif key not in compiled.entities:
            if templates[key].optional:
                record["reason"] = "optional entity absent"
            else:
                compiled.errors.append(
                    f"exception activate {activate!r}: entity {key!r} "
                    "is not active")
                record["applied"] = False
                record["reason"] = "entity not active"
    record["used_by"] = [activate]


def _validate_module_activation_v2(
        record: Dict[str, Any], activate: str,
        declared: Dict[str, EntityModuleDefinition], compiled: CompiledProfile,
        inactive_modules: Optional[frozenset[str]]) -> Dict[str, Any]:
    """Validate late module/entities without mutating root provenance."""
    module = declared.get(activate)
    if module is None:
        compiled.errors.append(
            f"exception activate: module {activate!r} is not declared")
        return {
            "status": "error",
            "reason": "module_not_declared",
            "entities": [],
        }
    entities = record.get("entities")
    if (not isinstance(entities, (list, tuple)) or not entities
            or not all(isinstance(item, str) for item in entities)):
        compiled.errors.append(
            f"exception activate {activate!r}: entities are required")
        return {
            "status": "error",
            "reason": "invalid_entities",
            "entities": [],
        }

    templates = {item.key: item for item in module.entities}
    inactive = activate in (inactive_modules or frozenset())
    results = []
    first_error = None
    for key in entities:
        category = None
        if key not in templates:
            status = "not_declared"
            category = "entity_not_declared"
        elif inactive:
            status = "not_active"
            category = "entity_not_active"
        elif key not in compiled.entities:
            if templates[key].optional:
                status = "optional_absent"
            else:
                status = "not_active"
                category = "entity_not_active"
        else:
            status = "present"
        results.append({"key": key, "status": status})
        if category is not None and first_error is None:
            first_error = category
        if status == "not_declared":
            compiled.errors.append(
                f"exception activate {activate!r}: entity {key!r} "
                "is not declared")
        elif status == "not_active":
            compiled.errors.append(
                f"exception activate {activate!r}: entity {key!r} "
                "is not active")

    if first_error is not None:
        status = "error"
        reason = first_error
    elif any(item["status"] == "present" for item in results) and any(
            item["status"] == "optional_absent" for item in results):
        status = "partial"
        reason = "optional_entity_absent"
    elif all(item["status"] == "optional_absent" for item in results):
        status = "noop"
        reason = "optional_entity_absent"
    else:
        status = "valid"
        reason = None
    return {
        "status": status,
        "reason": reason,
        "entities": results,
    }


def _apply_module_activations(
        data: Mapping[str, Any], registry: EntityModuleRegistry,
        compiled: CompiledProfile,
        capabilities: Optional[CapabilityRegistry] = None,
        inactive_modules: Optional[frozenset[str]] = None) -> None:
    declared = {}
    for entry in data.get("modules") or []:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        version = entry.get("version")
        module = registry.get(str(name), str(version))
        if module is not None:
            declared[str(name)] = module
    capability_names = {
        item["name"] for item in (capabilities.manifest() if capabilities else ())}

    # Copy every record before validation or error emission. A deepcopy
    # failure therefore leaves compiled.errors and compiled.exceptions intact.
    copied_records = []
    for item in compiled.exceptions:
        contract = exception_record_contract(item)
        if contract == "v2":
            record = deepcopy(item)
            record.pop("used_by", None)
            record.pop("module_validation", None)
        else:
            record = dict(item)
        copied_records.append((contract, record))

    records = []
    for contract, record in copied_records:
        activate = record.get("activate")
        if (not isinstance(activate, str)
                or activate.startswith("meross.cap.")
                or activate in capability_names):
            records.append(record)
            continue
        if not record.get("applied", True):
            records.append(record)
            continue
        if contract == "unknown":
            compiled.errors.append(
                f"exception activate {activate!r}: unsupported record_version")
        elif contract == "legacy":
            _apply_legacy_activation(
                record, activate, declared, compiled, inactive_modules)
        else:
            record["module_validation"] = _validate_module_activation_v2(
                record, activate, declared, compiled, inactive_modules)
        records.append(record)
    compiled.exceptions = tuple(records)


def compile_profile_v4(
        profile: ProfileMeta,
        abilities: Optional[Iterable[str]] = None,
        capabilities: Optional[CapabilityRegistry] = None,
        entity_modules: Optional[EntityModuleRegistry] = None,
        firmware: Optional[str] = None,
) -> CompiledProfile:
    from .builtin import DEFAULT_CAPABILITIES, DEFAULT_ENTITY_MODULES

    abilities_unknown = abilities is None
    ability_set = set(abilities or ())
    data = profile.data if isinstance(profile.data, dict) else {}
    compiled = CompiledProfile(
        profile_id=profile.id,
        version=profile.version,
        schema_version=4,
        abilities=tuple(sorted(ability_set)),
        effective_abilities=tuple(sorted(ability_set)),
        abilities_unknown=abilities_unknown,
    )
    requirement = (data.get("profile") or {}).get("requires_engine")
    if (not isinstance(requirement, str)
            or not engine_satisfies(requirement)):
        compiled.errors.append(
            f"{profile.id}: requires_engine {requirement!r} is missing, "
            "invalid or not satisfied")
        return compiled
    module_entries = data.get("modules") or []
    if isinstance(module_entries, (list, tuple)) and any(
            isinstance(entry, dict) and "optional" in entry
            for entry in module_entries):
        if not _optional_requires_engine_ok(requirement):
            compiled.errors.append(
                f"{profile.id}: optional modules require "
                "requires_engine >=3.4.0")
    exception_records = []
    ignored_abilities = _compile_exceptions(
        data, ability_set, compiled.errors, firmware, exception_records)
    observed_entries, ignored_namespaces = _namespace_exceptions(
        data, compiled.errors, firmware, exception_records)
    compiled.exceptions = tuple(exception_records)
    ignored_namespaces = frozenset(ignored_namespaces)
    ignored_abilities = frozenset(ignored_abilities)
    observed_caps = frozenset(
        entry.get("activate") for entry in observed_entries
        if isinstance(entry.get("activate"), str)
        and entry["namespace"] not in ignored_namespaces)
    effective_abilities = frozenset(ability_set)
    compiled.effective_abilities = tuple(sorted(effective_abilities))
    compiled.namespaces = _compile_namespaces(
        profile.id, data, compiled, effective_abilities)
    cap_registry = capabilities or DEFAULT_CAPABILITIES
    for namespace in ignored_namespaces:
        compiled.namespaces.pop(namespace, None)
    manifest_fields = {}
    for item in cap_registry.manifest():
        manifest_fields[item["name"]] = (
            (item.get("provides") or {}).get("fields") or {})
    for entry in observed_entries:
        namespace = entry["namespace"]
        if namespace in ignored_namespaces:
            continue
        if namespace in compiled.namespaces:
            continue
        activated = entry.get("activate")
        compiled.namespaces[namespace] = NamespaceSpec(
            namespace=namespace,
            methods=("PUSH",),
            fields=dict(manifest_fields.get(activated) or {}),
        )
    ability_set = effective_abilities
    identities = _identity(data)
    _check_global_payload_overlap(profile, cap_registry, compiled)
    module_registry = entity_modules or DEFAULT_ENTITY_MODULES
    module_names = []
    claimed = set()
    reserved = set()
    inactive_optional_modules = set()

    for module_entry in module_entries:
        if not isinstance(module_entry, dict):
            compiled.errors.append("module entry is not an object")
            continue
        name = module_entry.get("name")
        version = module_entry.get("version")
        module = module_registry.get(str(name), str(version))
        if module is None:
            compiled.errors.append(f"unknown entity module {name}@{version}")
            continue
        if not engine_satisfies(module.min_engine):
            compiled.errors.append(
                f"{module.name}: min_engine {module.min_engine!r} is not "
                f"satisfied")
            continue
        optional_declared = "optional" in module_entry
        optional_value = module_entry.get("optional", False)
        optional = False
        if optional_declared:
            if not isinstance(optional_value, bool):
                compiled.errors.append(
                    f"{module.name}: optional must be a boolean")
            if not _module_supports_optional(module):
                compiled.errors.append(
                    f"{module.name}: optional is not supported for this module")
            elif optional_value:
                optional = True
        if not optional:
            module_names.append(f"{name}@{version}")
        options = _module_options(module_entry)
        if not _option_errors(
                module.options_schema, options,
                f"{module.name} options", compiled.errors):
            continue
        quirk_definitions = _quirk_definitions(module, compiled.errors)
        active_quirks = _invoked_quirks(
            module_entry, quirk_definitions, compiled.errors)
        if any(template.state or template.movement or template.commands
               for template in module.entities):
            selected_caps = _module_capabilities(
                module, options, ability_set, cap_registry,
                abilities_unknown, compiled.errors,
                observed_caps, ignored_namespaces, ignored_abilities)
            if optional and not _module_is_active(module, selected_caps):
                _reserve_inactive_identities(
                    module, options, identities, compiled, claimed, reserved)
                inactive_optional_modules.add(str(name))
                continue
            if optional:
                module_names.append(f"{name}@{version}")
            _add_capability_payloads(
                profile, selected_caps.values(), compiled, ability_set)
            for template in module.entities:
                mapped = (options.get("entities") or {}).get(template.key)
                key = mapped or template.key
                identity = identities.get(key)
                if identity is None:
                    if template.optional:
                        continue
                    compiled.errors.append(
                        f"{module.name}: missing entity identity {key!r}")
                    continue
                claimed.add(key)
                if key in reserved:
                    compiled.errors.append(
                        f"{profile.id}: collision on entity key {key!r}")
                    continue
                identity = dict(identity)
                identity.setdefault("key", key)
                template = replace(
                    template,
                    quirks=tuple(_entity_quirks(
                        template.quirks, active_quirks, key,
                        compiled.errors)))
                _compile_bound_entity(
                    profile, template, identity, selected_caps, compiled,
                    ability_set, options, module.plan_transform)
            if module.runtime_fn is not None:
                compiled.module_behaviors = tuple(
                    compiled.module_behaviors) + (
                        (_RuntimeAdapter(module.runtime_fn),
                         dict(options)),)
            continue
        if module.builder is not None:
            claimed.update(_build_module(
                profile, module, data, identities, options, ability_set,
                cap_registry, compiled, active_quirks, reserved))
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
            claimed.add(key)
            if key in reserved:
                compiled.errors.append(
                    f"{module.name}: collision on entity key {key!r}")
                continue
            platform = identity.get("platform", template.platform)
            if platform != template.platform:
                compiled.errors.append(
                    f"{module.name}: entity {key!r} platform {platform!r} "
                    f"does not match {template.platform!r}")
                continue
            if selected is None:
                selected = _select_capability(
                    module, options, ability_set, cap_registry,
                    abilities_unknown, compiled.errors,
                    observed_caps, ignored_namespaces, ignored_abilities)
            if selected is None:
                compiled.errors.append(
                    f"{module.name}: no capability selected for {key!r}")
                continue
            channel = identity.get("channel")
            channel_int = int(channel) if isinstance(channel, int) else 0
            if key in compiled.entities or key in compiled.plans:
                compiled.errors.append(
                    f"{module.name}: collision on entity key {key!r}")
                continue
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
                uid=frozen_uid(
                    template.platform, key, channel_int,
                    tuple(identity.get("legacy_classifiers") or ())),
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
                quirks=tuple(_entity_quirks(
                    (), active_quirks, key, compiled.errors)),
            )
            compiled.entities[key] = entity

    _apply_module_activations(
        data, module_registry, compiled, cap_registry,
        frozenset(inactive_optional_modules))

    compiled.subdevices = tuple(compiled.subdevices) + _compile_subdevices(
        profile.id, data, compiled, ability_set)

    for key, identity in identities.items():
        if key in reserved:
            if identity.get("raw") is True:
                compiled.errors.append(
                    f"{profile.id}: collision on entity key {key!r}")
            continue
        if key in claimed:
            continue
        if identity.get("raw") is True:
            raw = dict(identity)
            raw["key"] = key
            entities = _compile_entities(
                profile.id, {"entities": [raw]}, compiled.namespaces,
                compiled, default_device="hub", allow_subdevice=False,
                abilities=ability_set)
            for entity in entities.values():
                compiled.entities[entity.key] = entity
                compiled.plans[entity.key] = EntityPlan(
                    key=entity.key, platform=entity.platform,
                    channel=entity.channel, identity=dict(identity),
                    provenance=(Provenance("raw", "profile", key),))
            continue
        compiled.errors.append(
            f"{profile.id}: unowned identity {key!r}")

    for module_entry in module_entries:
        if not isinstance(module_entry, dict):
            continue
        if module_entry.get("name") != "meross.energy":
            continue
        if str(module_entry.get("name")) in inactive_optional_modules:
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
            if (key in compiled.entities or key in compiled.plans
                    or key in reserved):
                compiled.errors.append(
                    f"meross.energy: collision on entity key {key!r}")
                continue
            compiled.entities[key] = EntitySpec(
                uid=frozen_uid("sensor", key, source_spec.channel, (key,)),
                key=key,
                platform="sensor",
                channel=source_spec.channel,
                name=name,
                device_class="energy",
                unit="kWh",
                legacy_classifiers=(key,),
            )
            compiled.plans[key] = EntityPlan(
                key=key,
                platform="sensor",
                channel=source_spec.channel,
                identity={"key": key, "source": source},
                provenance=(Provenance(
                    "energy", "meross.energy", key),),
            )
        break
    compiled.modules = tuple(module_names)
    return compiled


__all__ = ["compile_profile_v4"]

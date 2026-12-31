"""Contract tests for typed profile behavior modules."""
from __future__ import annotations

from dataclasses import dataclass

from custom_components.meross_local_cloud.profiles.compiler import (
    ProfileCompiler,
    compile_profile,
)
from custom_components.meross_local_cloud.profiles.models import (
    CompiledProfile,
    EntitySpec,
    FieldSpec,
    NamespaceSpec,
    ProfileMeta,
    StateSpec,
)
from custom_components.meross_local_cloud.profiles.modules import (
    ModuleDefinition,
    ModuleRegistry,
    RuntimeContext,
)
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime

TOGGLE_NS = "Appliance.Control.ToggleX"
MODULE_NS = "Appliance.Control.Module"


def profile(behavior=None, entities=None, abilities=None):
    data = {
        "schema_version": 2,
        "profile": {"id": "test.module", "version": "1"},
        "match": {"type": ["test"]},
        "payloads": {
            TOGGLE_NS: {
                "methods": ["GETACK", "PUSH"],
                "fields": {
                    "channel": {"type": "integer"},
                    "onoff": {"type": "integer"},
                },
            },
        },
        "entities": entities if entities is not None else [{
            "key": "switch",
            "platform": "switch",
            "state": {
                "namespace": TOGGLE_NS,
                "fields": {"onoff": "onoff"},
            },
        }],
    }
    if behavior is not None:
        data["behavior"] = behavior
    return data


def meta(data):
    return ProfileMeta(
        id=data["profile"]["id"],
        version=data["profile"]["version"],
        source="test",
        digest=None,
        requires_engine=None,
        data=data,
    )


def behavior(module="test.module", version="1", **overrides):
    entry = {"name": module, "version": version}
    entry.update(overrides)
    return entry


def module_entity(key="module_switch"):
    return EntitySpec(
        uid="ignored",
        key=key,
        platform="switch",
        state=StateSpec(
            namespace=TOGGLE_NS,
            fields={"onoff": FieldSpec(path="onoff")},
        ),
    )


def fake_module(compiled_key="module_switch", options_schema=None):
    def compile_fn(context, options):
        context.add_entity(module_entity(compiled_key))

    return ModuleDefinition(
        name="test.module",
        version="1",
        min_engine=">=2.8.0",
        options_schema=options_schema,
        compile_fn=compile_fn,
    )


def test_module_adds_an_entity_and_uses_engine_identity():
    compiled = compile_profile(
        meta(profile([behavior()])),
        modules=ModuleRegistry([fake_module()]),
    )

    assert compiled.errors == []
    assert compiled.modules == ("test.module@1",)
    assert compiled.entities["module_switch"].uid == "switch:module_switch"
    assert compiled.entities["switch"].uid == "switch:switch"


def test_module_requires_skips_contributions_without_ability():
    data = profile([
        behavior(requires={"abilities": ["Appliance.Control.Electricity"]}),
    ])
    compiled = compile_profile(
        meta(data),
        abilities=[TOGGLE_NS],
        modules=ModuleRegistry([fake_module()]),
    )

    assert compiled.errors == []
    assert compiled.modules == ()
    assert "module_switch" not in compiled.entities


def test_module_requires_activates_when_ability_is_present():
    data = profile([
        behavior(requires={"abilities": [TOGGLE_NS]}),
    ])
    compiled = compile_profile(
        meta(data),
        abilities=[TOGGLE_NS],
        modules=ModuleRegistry([fake_module()]),
    )

    assert "module_switch" in compiled.entities


def test_unknown_module_is_an_error():
    compiled = compile_profile(
        meta(profile([behavior(module="missing.module")])),
        modules=ModuleRegistry([fake_module()]),
    )

    assert any("unknown module" in error for error in compiled.errors)
    assert "module_switch" not in compiled.entities


def test_module_cannot_replace_a_profile_entity():
    compiled = compile_profile(
        meta(profile([behavior()], entities=[{
            "key": "module_switch",
            "platform": "switch",
            "state": {"namespace": TOGGLE_NS, "fields": {"onoff": "onoff"}},
        }])),
        modules=ModuleRegistry([fake_module()]),
    )

    assert any("already used" in error for error in compiled.errors)
    assert compiled.entities["module_switch"].uid == "switch:module_switch"


def test_module_options_are_validated():
    schema = {
        "type": "object",
        "properties": {"mode": {"type": "string", "enum": ["a", "b"]}},
        "required": ["mode"],
        "additionalProperties": False,
    }
    compiled = compile_profile(
        meta(profile([behavior(options={"mode": "c"})])),
        modules=ModuleRegistry([fake_module(options_schema=schema)]),
    )

    assert any("enum" in error for error in compiled.errors)


def test_module_cache_is_keyed_by_registry_identity():
    data = profile([behavior()])
    compiler = ProfileCompiler(ModuleRegistry([fake_module()]))

    first = compiler.compile(meta(data))
    second = compiler.compile(meta(data))

    assert first is second
    assert first.modules == ("test.module@1",)


@dataclass
class FakeRuntime:
    context: RuntimeContext

    def dispatch(self, namespace, method, payload, sample_time):
        if namespace == MODULE_NS and method in ("GETACK", "PUSH"):
            return 1
        return 0


def test_module_runtime_receives_typed_context():
    data = profile([behavior()])
    compiled = compile_profile(
        meta(data), modules=ModuleRegistry([fake_module()]))
    seen = {}

    def runtime_fn(context, options):
        seen["context"] = context
        return FakeRuntime(context)

    module = ModuleDefinition(
        name="test.module",
        version="1",
        min_engine=">=2.8.0",
        runtime_fn=runtime_fn,
    )
    runtime = module.runtime(
        RuntimeContext("uuid", "test.module", (TOGGLE_NS,), compiled),
        {},
    )

    assert isinstance(runtime, FakeRuntime)
    assert seen["context"].compiled is compiled
    assert runtime.dispatch(MODULE_NS, "PUSH", {}, None) == 1


def test_module_registry_fingerprint_is_stable():
    registry = ModuleRegistry([fake_module()])

    assert len(registry.fingerprint) == 64
    assert registry.fingerprint == ModuleRegistry([fake_module()]).fingerprint


def test_module_min_engine_is_enforced():
    module = ModuleDefinition(
        name="test.module", version="1", min_engine=">=99.0",
        compile_fn=lambda context, options: None)
    compiled = compile_profile(
        meta(profile([behavior()])), modules=ModuleRegistry([module]))

    assert any("module requires engine" in error for error in compiled.errors)


def test_module_can_add_a_namespace():
    def compile_fn(context, options):
        context.add_namespace(NamespaceSpec(
            namespace=MODULE_NS,
            methods=("GETACK", "PUSH"),
            fields={"value": {"type": "integer"}},
        ))
        context.add_entity(EntitySpec(
            uid="ignored", key="module_value", platform="sensor",
            state=StateSpec(namespace=MODULE_NS,
                            fields={"value": FieldSpec(path="value")}),
        ))

    module = ModuleDefinition(
        name="test.module", version="1", min_engine=">=2.8.0",
        compile_fn=compile_fn)
    compiled = compile_profile(
        meta(profile([behavior()])), modules=ModuleRegistry([module]))

    assert MODULE_NS in compiled.namespaces
    assert "module_value" in compiled.entities


def test_module_cannot_replace_a_profile_namespace():
    def compile_fn(context, options):
        context.add_namespace(NamespaceSpec(
            namespace=TOGGLE_NS,
            methods=("GETACK", "PUSH"),
            fields={},
        ))

    module = ModuleDefinition(
        name="test.module", version="1", min_engine=">=2.8.0",
        compile_fn=compile_fn)
    compiled = compile_profile(
        meta(profile([behavior()])), modules=ModuleRegistry([module]))

    assert any("already declared" in error for error in compiled.errors)


class CountingRuntime:
    def __init__(self, context):
        self.context = context
        self.calls = []

    def dispatch(self, namespace, method, payload, sample_time):
        self.calls.append((namespace, method, payload))
        return 1


def test_device_runtime_attaches_and_dispatches_module_runtime():
    def runtime_fn(context, options):
        return CountingRuntime(context)

    module = ModuleDefinition(
        name="test.module", version="1", min_engine=">=2.8.0",
        compile_fn=lambda context, options: None,
        runtime_fn=runtime_fn,
    )
    compiled = compile_profile(
        meta(profile([behavior()])), modules=ModuleRegistry([module]))
    runtime = DeviceRuntime("u1", compiled)

    assert len(runtime.module_runtimes) == 1
    assert runtime.dispatch(TOGGLE_NS, "PUSH", {"onoff": 1}) == 2
    assert runtime.module_runtimes[0].calls == [
        (TOGGLE_NS, "PUSH", {"onoff": 1})]


def test_module_runtime_context_receives_effective_abilities():
    """DeviceRuntime passe l'effectif (post-exceptions) au contexte module."""
    seen = {}

    def runtime_fn(context, options):
        seen["context"] = context
        return FakeRuntime(context)

    module = ModuleDefinition(
        name="test.module",
        version="1",
        min_engine=">=2.8.0",
        runtime_fn=runtime_fn,
    )
    compiled = CompiledProfile(
        profile_id="test.module", version="1", schema_version=2,
        abilities=(TOGGLE_NS,),
        effective_abilities=(TOGGLE_NS, "Appliance.Control.ElectricityX"),
        abilities_unknown=True,
        module_behaviors=((module, {}),),
    )

    DeviceRuntime("u1", compiled)

    assert seen["context"].abilities == (
        TOGGLE_NS, "Appliance.Control.ElectricityX")
    assert seen["context"].abilities != compiled.abilities
    assert seen["context"].compiled is compiled
    # Flag manuel indépendant, préservé sans être déduit du brut/effectif.
    assert seen["context"].compiled.abilities_unknown is True
    assert seen["context"].compiled.abilities == (TOGGLE_NS,)

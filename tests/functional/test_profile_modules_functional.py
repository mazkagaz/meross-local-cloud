"""Functional entity creation from a compiled profile behavior module."""
from helpers import FakeAdapter, entry, setup_entities

from custom_components.meross_local_cloud.common import HA_SWITCH
from custom_components.meross_local_cloud.profiles import (
    DeviceRuntime,
    EntitySpec,
    FieldSpec,
    ModuleDefinition,
    ModuleRegistry,
    ProfileMeta,
    StateSpec,
    compile_profile,
)

TOGGLE = "Appliance.Control.ToggleX"


def _profile():
    return {
        "schema_version": 2,
        "profile": {"id": "test.module.functional", "version": "1"},
        "match": {"type": ["mss310"]},
        "payloads": {
            TOGGLE: {
                "methods": ["GETACK", "PUSH"],
                "fields": {"channel": {"type": "integer"},
                           "onoff": {"type": "integer"}},
            },
        },
        "entities": [{
            "key": "base_switch",
            "platform": "switch",
            "state": {"namespace": TOGGLE, "fields": {"onoff": "onoff"}},
        }],
        "behavior": [{"name": "test.module", "version": "1"}],
    }


def _module():
    def compile_fn(context, options):
        context.add_entity(EntitySpec(
            uid="ignored",
            key="module_switch",
            platform="switch",
            state=StateSpec(
                namespace=TOGGLE,
                fields={"onoff": FieldSpec(path="onoff")},
            ),
        ))

    return ModuleDefinition(
        name="test.module", version="1", min_engine=">=2.8.0",
        compile_fn=compile_fn)


async def test_f_behavior_module_entity_is_created(hass):
    data = _profile()
    compiled = compile_profile(
        ProfileMeta("test.module.functional", "1", "test", None, None, data),
        modules=ModuleRegistry([_module()]),
    )
    assert compiled.errors == []
    assert set(compiled.entities) == {"base_switch", "module_switch"}

    runtime_obj = DeviceRuntime("u1", compiled)
    adapter = FakeAdapter(runtime_obj)

    switches = await setup_entities(hass, adapter, HA_SWITCH, entry())

    assert sorted(entity.unique_id for entity in switches.entities) == [
        "switch:#BASE:u1:0",
        "switch:#BASE:u1:0:module_switch",
    ]

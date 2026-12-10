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


async def test_f_energy_module_creates_energy_entities(hass):
    import yaml
    from pathlib import Path

    from custom_components.meross_local_cloud.profiles import compile_profile

    fixture = Path(__file__).parent.parent / "fixtures" / "profiles" / "mss305.yaml"
    data = yaml.safe_load(fixture.read_text())
    data.pop("energy")
    data["behavior"] = [{
        "name": "meross.energy",
        "version": "1",
        "requires": {"abilities": ["Appliance.Control.Electricity"]},
        "options": {"source": "power"},
    }]
    compiled = compile_profile(
        ProfileMeta("meross.mss305", data["profile"]["version"],
                    "test", None, None, data),
        abilities=["Appliance.Control.ToggleX",
                   "Appliance.Control.Electricity"],
    )
    assert compiled.errors == []
    runtime_obj = DeviceRuntime("u1", compiled)
    adapter = FakeAdapter(runtime_obj)

    sensors = await setup_entities(hass, adapter, "sensor", entry())

    ids = {entity.unique_id for entity in sensors.entities}
    assert "sensor:#BASE:u1:0:energy_total" in ids
    assert "sensor:#BASE:u1:0:energy_today" in ids
    assert "sensor:#BASE:u1:0:energy_hour" in ids


async def test_f_thermostat_module_creates_climate_entity(hass):
    import yaml
    from pathlib import Path

    from custom_components.meross_local_cloud.common import HA_CLIMATE
    from custom_components.meross_local_cloud.profiles import compile_profile

    fixture = Path(__file__).parent.parent / "fixtures" / "profiles" / "mts200.yaml"
    data = yaml.safe_load(fixture.read_text())
    data["entities"] = [
        entity for entity in data["entities"] if entity["key"] != "climate"
    ]
    data["behavior"] = [{
        "name": "meross.thermostat",
        "version": "1",
        "options": {"family": "mts200"},
    }]
    compiled = compile_profile(
        ProfileMeta("meross.mts200", data["profile"]["version"],
                    "test", None, None, data),
        abilities=["Appliance.Control.Thermostat.Mode"],
    )
    assert compiled.errors == []
    runtime_obj = DeviceRuntime("u1", compiled)
    adapter = FakeAdapter(runtime_obj)

    entities = await setup_entities(hass, adapter, HA_CLIMATE, entry())

    assert [entity.unique_id for entity in entities.entities] == [
        "climate:#BASE:u1:0"]


async def test_f_thermostat_calendar_entity_is_created(hass):
    import yaml
    from pathlib import Path

    from custom_components.meross_local_cloud.common import HA_CALENDAR
    from custom_components.meross_local_cloud.profiles import compile_profile

    fixture = Path(__file__).parent.parent / "fixtures" / "profiles" / "mts200.yaml"
    data = yaml.safe_load(fixture.read_text())
    data["entities"] = [
        entity for entity in data["entities"] if entity["key"] != "climate"
    ]
    data["behavior"] = [{
        "name": "meross.thermostat",
        "version": "1",
        "options": {"family": "mts200", "calendar": True},
    }]
    compiled = compile_profile(
        ProfileMeta("meross.mts200", data["profile"]["version"],
                    "test", None, None, data),
        abilities=["Appliance.Control.Thermostat.Mode"],
    )
    assert compiled.errors == []
    runtime_obj = DeviceRuntime("u1", compiled)
    adapter = FakeAdapter(runtime_obj)

    entities = await setup_entities(hass, adapter, HA_CALENDAR, entry())

    assert [entity.unique_id for entity in entities.entities] == [
        "calendar:#BASE:u1:0"]


async def test_f_hub_module_discovers_registered_subdevice(hass):
    from custom_components.meross_local_cloud.profiles.hub import HUB_MODULE
    from custom_components.meross_local_cloud.profiles.modules import (
        ModuleRegistry,
    )

    data = {
        "schema_version": 3,
        "profile": {"id": "test.hub.functional", "version": "1"},
        "match": {"kind": "hub", "type": ["msh"]},
        "payloads": {
            "Appliance.System.Online": {
                "methods": ["GETACK", "PUSH"],
                "content": "state",
                "fields": {"online": {"type": "object"}},
            },
        },
        "entities": [],
        "subdevices": [{
            "name": "ms100",
            "match": {"type": ["ms1"]},
            "payloads": {
                "Appliance.Hub.Sensor.All": {
                    "methods": ["GET", "GETACK", "PUSH"],
                    "content": "sensor_slow",
                    "fields": {"all": {"type": "array"}},
                },
            },
            "entities": [{
                "key": "temperature", "platform": "sensor",
                "state": {"namespace": "Appliance.Hub.Sensor.All",
                          "fields": {"value": "temperature.latest"}},
            }],
        }],
        "behavior": [{"name": "meross.hub", "version": "1"}],
    }
    compiled = compile_profile(
        ProfileMeta("test.hub.functional", "1", "test", None, None, data),
        modules=ModuleRegistry([HUB_MODULE]),
    )
    runtime_obj = DeviceRuntime("hub1", compiled)
    adapter = FakeAdapter(runtime_obj)

    runtime_obj.dispatch("Appliance.Hub.Sensor.All", "PUSH", {
        "all": [{"id": "s1", "ms1": {}}],
    })

    assert "s1" in runtime_obj.subdevices
    entities = await setup_entities(hass, adapter, "sensor", entry())
    adapter._notify_entity_refresh()
    assert any("s1" in entity.unique_id for entity in entities.entities)


async def test_f_garage_configuration_module_creates_entities(hass):
    import yaml
    from pathlib import Path

    from custom_components.meross_local_cloud.profiles import compile_profile

    data = yaml.safe_load((
        Path(__file__).parent.parent / "fixtures" / "profiles" / "garage.yaml"
    ).read_text())
    data["behavior"] = [{
        "name": "meross.garage", "version": "1",
        "options": {"configuration": True},
    }]
    compiled = compile_profile(
        ProfileMeta("meross.garage", data["profile"]["version"],
                    "test", None, None, data),
        abilities=["Appliance.GarageDoor.State"],
    )
    assert compiled.errors == []
    runtime_obj = DeviceRuntime("g1", compiled)
    adapter = FakeAdapter(runtime_obj)

    switches = await setup_entities(hass, adapter, "switch", entry())

    ids = {entity.unique_id for entity in switches.entities}
    assert "switch:#BASE:g1:0" in ids

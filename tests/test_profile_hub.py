"""Contract tests for controlled hub subdevice discovery."""
from custom_components.meross_local_cloud.profiles.builtin import DEFAULT_REGISTRY
from custom_components.meross_local_cloud.profiles.compiler import compile_profile
from custom_components.meross_local_cloud.profiles.models import ProfileMeta
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime

HUB_NS = "Appliance.Hub.Sensor.All"


def _profile():
    return {
        "schema_version": 3,
        "profile": {"id": "test.hub", "version": "1"},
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
                HUB_NS: {
                    "methods": ["GET", "GETACK", "PUSH"],
                    "content": "sensor_slow",
                    "fields": {"all": {"type": "array"}},
                },
            },
            "entities": [{
                "key": "temperature", "platform": "sensor",
                "state": {
                    "namespace": HUB_NS,
                    "fields": {"value": "temperature.latest"},
                },
            }],
        }],
        "behavior": [{
            "name": "meross.hub",
            "version": "1",
            "options": {"discovery": True},
        }],
    }


def test_hub_module_discovers_a_registered_template():
    compiled = compile_profile(ProfileMeta(
        "test.hub", "1", "test", None, None, _profile()))
    assert compiled.errors == []
    runtime = DeviceRuntime("hub1", compiled)

    discovered = []
    runtime.add_discovery_listener(lambda: discovered.append(True))
    applied = runtime.dispatch(HUB_NS, "PUSH", {
        "all": [{"id": "s1", "ms1": {}}],
    })

    assert applied == 1
    assert discovered == [True]
    assert "s1" in runtime.subdevices
    assert runtime.subdevices["s1"].template.name == "ms100"


def test_hub_module_ignores_unknown_types():
    compiled = compile_profile(ProfileMeta(
        "test.hub", "1", "test", None, None, _profile()))
    runtime = DeviceRuntime("hub1", compiled)

    applied = runtime.dispatch(HUB_NS, "PUSH", {
        "all": [{"id": "s2", "unknown": {}}],
    })

    assert applied == 0
    assert runtime.subdevices == {}


def test_default_registry_exposes_the_hub_module():
    assert DEFAULT_REGISTRY.get("meross.hub", "1") is not None

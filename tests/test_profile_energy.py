"""Contract tests for the built-in energy behavior module."""
from custom_components.meross_local_cloud.profiles.builtin import DEFAULT_REGISTRY
from custom_components.meross_local_cloud.profiles.compiler import compile_profile
from custom_components.meross_local_cloud.profiles.models import ProfileMeta
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime

ELECTRICITY = "Appliance.Control.Electricity"


def _profile(behavior=None, energy=None):
    data = {
        "schema_version": 2,
        "profile": {"id": "test.energy.module", "version": "1"},
        "match": {"type": ["mss305"]},
        "payloads": {
            ELECTRICITY: {
                "methods": ["GETACK", "PUSH"],
                "fields": {
                    "electricity": {
                        "type": "object",
                        "fields": {
                            "power": {"type": "number", "unit": "W"},
                        },
                    },
                },
            },
        },
        "entities": [{
            "key": "power",
            "platform": "sensor",
            "unit": "W",
            "device_class": "power",
            "state": {
                "namespace": ELECTRICITY,
                "fields": {"value": "electricity.power"},
            },
        }],
        "behavior": behavior if behavior is not None else [{
            "name": "meross.energy",
            "version": "1",
            "requires": {"abilities": [ELECTRICITY]},
            "options": {"source": "power"},
        }],
    }
    if energy is not None:
        data["energy"] = energy
    return data


def _meta(data):
    return ProfileMeta("test.energy.module", "1", "test", None, None, data)


def test_energy_module_creates_generic_energy_entities():
    compiled = compile_profile(
        _meta(_profile()), abilities=[ELECTRICITY])

    assert compiled.errors == []
    assert compiled.modules == ("meross.energy@1",)
    assert compiled.energy is not None
    assert compiled.energy.source == "power"
    assert set(compiled.entities) == {
        "power", "energy_total", "energy_today", "energy_hour"}


def test_energy_module_accumulates_at_runtime():
    compiled = compile_profile(
        _meta(_profile()), abilities=[ELECTRICITY])
    runtime = DeviceRuntime("u1", compiled)
    start = 1_700_000_000

    assert runtime.dispatch(ELECTRICITY, "PUSH", {
        "electricity": {"power": 1000},
    }, sample_time=start) == 4
    assert runtime.dispatch(ELECTRICITY, "PUSH", {
        "electricity": {"power": 1000},
    }, sample_time=start + 3600) == 4

    assert runtime.entities["energy_total"].values["value"] == 1
    assert runtime.energy_state.total_kwh == 1


def test_energy_module_does_not_replace_profile_energy():
    energy = {
        "source": "power",
        "total": {"key": "energy_total"},
        "today": {"key": "energy_today"},
        "hour": {"key": "energy_hour"},
    }
    compiled = compile_profile(
        _meta(_profile(energy=energy)), abilities=[ELECTRICITY])

    assert any("energy is already declared" in error
               for error in compiled.errors)


def test_energy_module_is_not_applied_without_its_requirement():
    compiled = compile_profile(_meta(_profile()), abilities=[])
    assert compiled.modules == ()
    assert compiled.energy is None


def test_default_registry_exposes_the_energy_module():
    assert DEFAULT_REGISTRY.get("meross.energy", "1") is not None
    assert "meross.energy" in {
        item["name"] for item in DEFAULT_REGISTRY.manifest()}


def test_energy_module_matches_the_mss305_pilot_identity():
    import copy
    import yaml
    from pathlib import Path

    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile,
    )
    from custom_components.meross_local_cloud.profiles.models import ProfileMeta

    fixture = Path(__file__).parent / "fixtures" / "profiles" / "mss305.yaml"
    baseline_data = yaml.safe_load(fixture.read_text())
    baseline = compile_profile(ProfileMeta(
        "meross.mss305", baseline_data["profile"]["version"],
        "test", None, None, baseline_data))

    module_data = copy.deepcopy(baseline_data)
    module_data.pop("energy")
    module_data["behavior"] = [{
        "name": "meross.energy",
        "version": "1",
        "requires": {"abilities": [ELECTRICITY]},
        "options": {"source": "power"},
    }]
    module = compile_profile(
        ProfileMeta("meross.mss305", baseline_data["profile"]["version"],
                    "test", None, None, module_data),
        abilities=["Appliance.Control.ToggleX", ELECTRICITY],
    )

    assert module.errors == []
    assert module.modules == ("meross.energy@1",)
    assert set(module.entities) == set(baseline.entities)
    assert {key: entity.uid for key, entity in module.entities.items()} == {
        key: entity.uid for key, entity in baseline.entities.items()}
    assert module.energy.total.key == baseline.energy.total.key


def test_generic_mss_uses_builtin_energy_module():
    import yaml
    from pathlib import Path

    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile,
    )
    from custom_components.meross_local_cloud.profiles.models import ProfileMeta

    data = yaml.safe_load(
        (Path(__file__).parent / "fixtures" / "profiles" / "mss.yaml").read_text())
    compiled = compile_profile(ProfileMeta(
        "meross.mss", data["profile"]["version"], "test", None, None, data),
        abilities=["Appliance.Control.ToggleX", ELECTRICITY])

    assert compiled.errors == []
    assert {"switch", "power", "voltage", "current", "consumption",
            "energy_total", "energy_today", "energy_hour"} <= set(
        compiled.entities)
    assert compiled.modules == ("meross.energy@1",)


def test_mss_without_electricity_keeps_only_the_switch():
    import yaml
    from pathlib import Path

    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile,
    )
    from custom_components.meross_local_cloud.profiles.models import ProfileMeta

    data = yaml.safe_load(
        (Path(__file__).parent / "fixtures" / "profiles" / "mss.yaml").read_text())
    compiled = compile_profile(ProfileMeta(
        "meross.mss", data["profile"]["version"], "test", None, None, data),
        abilities=["Appliance.Control.ToggleX"])

    assert set(compiled.entities) == {"switch"}
    assert compiled.modules == ()

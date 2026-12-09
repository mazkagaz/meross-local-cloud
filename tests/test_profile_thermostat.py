"""Contract tests for the built-in thermostat behavior module."""
from pathlib import Path

import yaml

from custom_components.meross_local_cloud.profiles.compiler import compile_profile
from custom_components.meross_local_cloud.profiles.models import ProfileMeta

FIXTURES = Path(__file__).parent / "fixtures" / "profiles"
MODE = "Appliance.Control.Thermostat.Mode"


def _fixture(name):
    return yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())


def _module_profile(name, family):
    data = _fixture(name)
    data["entities"] = [
        entity for entity in data["entities"] if entity["key"] != "climate"
    ]
    data["behavior"] = [{
        "name": "meross.thermostat",
        "version": "1",
        "options": {"family": family},
    }]
    return data


def _meta(data, profile_id):
    return ProfileMeta(profile_id, data["profile"]["version"], "test",
                       None, None, data)


def test_mts200_module_preserves_climate_identity():
    baseline_data = _fixture("mts200")
    baseline = compile_profile(_meta(baseline_data, "meross.mts200"))
    module = compile_profile(
        _meta(_module_profile("mts200", "mts200"), "meross.mts200"))

    assert module.errors == []
    assert module.modules == ("meross.thermostat@1",)
    assert set(module.entities) == {"climate"}
    assert module.entities["climate"].uid == baseline.entities["climate"].uid
    assert module.entities["climate"].state.namespace == MODE
    assert module.entities["climate"].commands["set_temperature"].value_scale == 10


def test_mts300_module_uses_hundredths_scale():
    module = compile_profile(
        _meta(_module_profile("mts300", "mts300"), "meross.mts300"))

    assert module.errors == []
    climate = module.entities["climate"]
    assert climate.commands["set_temperature"].value_scale == 100
    assert climate.state.fields["current_temperature"].scale == 0.01


def test_thermostat_module_requires_the_mode_namespace():
    data = _module_profile("mts200", "mts200")
    data["payloads"].pop(MODE)
    compiled = compile_profile(_meta(data, "meross.mts200"))

    assert any("not declared" in error for error in compiled.errors)
    assert "climate" not in compiled.entities


def test_thermostat_module_rejects_unknown_family():
    data = _module_profile("mts200", "unknown")
    compiled = compile_profile(_meta(data, "meross.mts200"))

    assert compiled.errors
    assert "climate" not in compiled.entities


def test_thermostat_configuration_and_diagnostics_are_optional():
    data = _module_profile("mts200", "mts200")
    data["behavior"][0]["options"].update({
        "configuration": True, "diagnostics": True,
    })
    compiled = compile_profile(_meta(data, "meross.mts200"))

    assert compiled.errors == []
    assert {"climate", "calibration", "dead_zone", "window"} <= set(
        compiled.entities)
    assert compiled.entities["window"].platform == "binary_sensor"
    assert compiled.entities["calibration"].commands["set_value"].payload[
        "calibration"][0]["value"] == "$value"


def test_thermostat_configuration_is_off_by_default():
    compiled = compile_profile(
        _meta(_module_profile("mts200", "mts200"), "meross.mts200"))

    assert set(compiled.entities) == {"climate"}

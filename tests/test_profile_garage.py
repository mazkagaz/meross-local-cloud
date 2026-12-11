"""Contract tests for the garage-door configuration module."""
from pathlib import Path

import yaml

from custom_components.meross_local_cloud.profiles.builtin import DEFAULT_REGISTRY
from custom_components.meross_local_cloud.profiles.compiler import compile_profile
from custom_components.meross_local_cloud.profiles.models import ProfileMeta

PROFILES = Path(__file__).parent / "fixtures" / "profiles"
GARAGE = "Appliance.GarageDoor.State"


def _profile():
    data = yaml.safe_load((PROFILES / "garage.yaml").read_text())
    data["behavior"] = [{
        "name": "meross.garage",
        "version": "1",
        "options": {"configuration": True},
    }]
    return data


def _compile():
    data = _profile()
    return compile_profile(ProfileMeta(
        "meross.garage", data["profile"]["version"], "test",
        None, None, data), abilities=[GARAGE])


def test_garage_configuration_entities_are_optional():
    without = compile_profile(ProfileMeta(
        "meross.garage", "test", "test", None, None,
        yaml.safe_load((PROFILES / "garage.yaml").read_text())))
    with_config = _compile()

    assert set(without.entities) == {"door"}
    assert {"door", "buzzer", "door_enable", "signal_duration",
            "door_open_duration", "door_close_duration"} <= set(
        with_config.entities)
    assert with_config.errors == []


def test_garage_configuration_commands_use_the_config_namespace():
    compiled = _compile()
    command = compiled.entities["buzzer"].commands["turn_on"]

    assert command.namespace == "Appliance.GarageDoor.MultipleConfig"
    assert command.payload["multipleConfig"][0]["buzzerEnable"] == 1


def test_default_registry_exposes_the_garage_module():
    assert DEFAULT_REGISTRY.get("meross.garage", "1") is not None


def test_garage_config_v2_uses_meross_lan_multiple_config_shape():
    from custom_components.meross_local_cloud.profiles import (
        DEFAULT_CAPABILITIES,
    )

    capability = DEFAULT_CAPABILITIES.find(
        "meross.cap.garage.config", "^2")
    assert capability is not None
    payload = capability.payloads["Appliance.GarageDoor.MultipleConfig"]
    fields = payload["fields"]["config"]["items"]["fields"]
    assert {"doorEnable", "signalOpen", "signalClose",
            "buzzerEnable"} <= set(fields)
    assert capability.state["select_path"] == "config"
    assert capability.commands["set_buzzer"]["payload"] == {
        "config": [{"channel": "$channel", "buzzerEnable": "$value"}]}

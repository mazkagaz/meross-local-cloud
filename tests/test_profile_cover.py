"""Contract tests for the cover configuration module."""
from pathlib import Path
import yaml
from custom_components.meross_local_cloud.profiles.builtin import DEFAULT_REGISTRY
from custom_components.meross_local_cloud.profiles.compiler import compile_profile
from custom_components.meross_local_cloud.profiles.models import ProfileMeta

PROFILES = Path(__file__).parent / "fixtures" / "profiles"
STATE = "Appliance.RollerShutter.State"


def test_cover_module_adds_automatic_adjustment():
    data = yaml.safe_load((PROFILES / "mrs100.yaml").read_text())
    data["behavior"] = [{
        "name": "meross.cover", "version": "1",
        "options": {"configuration": True},
    }]
    compiled = compile_profile(ProfileMeta(
        "meross.mrs100", data["profile"]["version"], "test",
        None, None, data), abilities=[STATE])

    assert compiled.errors == []
    assert "auto_adjust" in compiled.entities
    assert compiled.entities["auto_adjust"].commands["turn_on"].payload[
        "config"]["autoAdjust"] == 1
    assert DEFAULT_REGISTRY.get("meross.cover", "1") is not None


def test_cover_module_signal_durations_and_adjust():
    data = yaml.safe_load((PROFILES / "mrs.yaml").read_text())
    data["behavior"] = [{
        "name": "meross.cover", "version": "1",
        "options": {"configuration": True, "signal_durations": True,
                    "adjust": True},
    }]
    compiled = compile_profile(ProfileMeta(
        "meross.mrs", data["profile"]["version"], "test",
        None, None, data), abilities=[STATE])

    assert compiled.errors == []
    assert {"signal_open", "signal_close", "adjust"} <= set(
        compiled.entities)
    assert compiled.entities["adjust"].commands["press"].payload[
        "adjust"]["value"] == 1

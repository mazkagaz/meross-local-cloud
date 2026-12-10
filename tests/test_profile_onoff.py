"""Tests for the schema 4 ToggleX capability definition."""
from __future__ import annotations

from custom_components.meross_local_cloud.profiles.onoff import TOGGLEX_ONOFF


def test_onoff_capability_name_and_priority():
    assert TOGGLEX_ONOFF.name == "meross.cap.onoff.togglex"
    assert TOGGLEX_ONOFF.priority == 20


def test_onoff_capability_build_defaults_to_object():
    assert TOGGLEX_ONOFF.build("turn_on", channel=0) == {
        "togglex": {"channel": 0, "onoff": 1}}


def test_onoff_state_path_is_exact_togglex_path():
    assert TOGGLEX_ONOFF.state["fields"]["onoff"] == "togglex[0].onoff"

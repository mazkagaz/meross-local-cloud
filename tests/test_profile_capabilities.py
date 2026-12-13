"""Tests for the schema 4 capability registry and ToggleX capability."""
from __future__ import annotations

from dataclasses import replace

import pytest

from custom_components.meross_local_cloud.profiles import (
    CapabilityRegistry,
    TOGGLEX_ONOFF,
)
from custom_components.meross_local_cloud.profiles.capabilities import (
    CapabilityContractError,
    CapabilityDefinition,
)


def test_togglex_capability_manifest():
    manifest = TOGGLEX_ONOFF.manifest()

    assert manifest["name"] == "meross.cap.onoff.togglex"
    assert manifest["version"] == "1.0.0"
    assert manifest["kind"] == "capability"
    assert manifest["contract"]["version"] == "1.0.0"
    assert manifest["contract"]["semantics"]
    assert manifest["priority"] == 20
    assert manifest["requires"]["abilities"]["all"] == [
        "Appliance.Control.ToggleX"]
    assert "onoff" in manifest["provides"]["fields"]
    assert "turn_on" in manifest["provides"]["commands"]
    assert len(manifest["contract_hash"]) == 64


def test_togglex_parse_object_and_array():
    assert TOGGLEX_ONOFF.parse({"togglex": {"onoff": 1}}) == {"onoff": 1}
    assert TOGGLEX_ONOFF.parse(
        {"togglex": [{"channel": 0, "onoff": 0}]}) == {"onoff": 0}


def test_togglex_parse_filters_channel():
    payload = {"togglex": [
        {"channel": 0, "onoff": 1},
        {"channel": 1, "onoff": 0},
    ]}

    assert TOGGLEX_ONOFF.parse(payload, channel=1) == {"onoff": 0}


def test_togglex_build_shapes():
    assert TOGGLEX_ONOFF.build("turn_on", channel=0) == {
        "togglex": {"channel": 0, "onoff": 1}}
    assert TOGGLEX_ONOFF.build(
        "turn_off", {"payload_shape": "array"}, channel=2) == {
            "togglex": [{"channel": 2, "onoff": 0}]}


def test_registry_rejects_duplicate():
    registry = CapabilityRegistry([TOGGLEX_ONOFF])

    with pytest.raises(CapabilityContractError):
        registry.add(TOGGLEX_ONOFF)


def test_registry_manifest_and_fingerprint_are_deterministic():
    registry = CapabilityRegistry([TOGGLEX_ONOFF])

    assert registry.manifest() == registry.manifest()
    assert registry.fingerprint == registry.fingerprint


def test_contract_hash_changes_with_contract():
    changed = replace(
        TOGGLEX_ONOFF,
        fields={"onoff": {"type": "integer", "values": [0, 1, 2]}},
    )

    assert changed.contract_hash != TOGGLEX_ONOFF.contract_hash


def test_capability_payloads_enter_contract_without_empty_hash_change():
    from custom_components.meross_local_cloud.profiles.capabilities import (
        CapabilityDefinition,
    )

    base = CapabilityDefinition(name="test.cap", version="1.0.0")
    with_payload = CapabilityDefinition(
        name="test.cap", version="1.0.0",
        payloads={"Appliance.Test": {"methods": ["GETACK"]}})
    assert "payloads" not in base.contract()
    assert with_payload.contract()["payloads"]["Appliance.Test"][
        "methods"] == ["GETACK"]
    assert base.contract_hash != with_payload.contract_hash

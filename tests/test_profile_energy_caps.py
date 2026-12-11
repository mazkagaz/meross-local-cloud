"""Tests for schema 4 energy capabilities."""
from __future__ import annotations

from custom_components.meross_local_cloud.profiles.energy_caps import (
    CONSUMPTIONH,
    CONSUMPTIONX,
    ELECTRICITY,
    ELECTRICITYX,
)


def test_electricity_parses_fields():
    payload = {"channel": 0, "electricity": {
        "power": 1000, "voltage": 2300, "current": 50, "consumption": 12}}

    parsed = ELECTRICITY.parse(payload, channel=0)

    assert parsed == {
        "power": 1000, "voltage": 2300, "current": 50, "consumption": 12}


def test_electricity_ignores_other_channel():
    payload = {"channel": 1, "electricity": {"power": 1000}}

    assert ELECTRICITY.parse(payload, channel=0) == {}


def test_energy_capabilities_have_state_and_contract():
    for capability in (ELECTRICITY, ELECTRICITYX, CONSUMPTIONX, CONSUMPTIONH):
        manifest = capability.manifest()
        assert manifest["state"]["namespace"]
        assert manifest["provides"]["fields"]
        assert len(manifest["contract_hash"]) == 64


def test_consumption_capabilities_parse_list_and_object():
    assert CONSUMPTIONX.parse(
        {"consumptionX": [{"channel": 0, "value": 10}]}, channel=0) == {
            "consumption": 10}
    assert CONSUMPTIONH.parse(
        {"consumptionH": {"channel": 0, "value": 2}}, channel=0) == {
            "consumption": 2}


def test_energy_v2_capabilities_own_payload_namespaces():
    from custom_components.meross_local_cloud.profiles import (
        DEFAULT_CAPABILITIES,
    )

    for name, namespace in (
            ("meross.cap.energy.electricity", "Appliance.Control.Electricity"),
            ("meross.cap.energy.electricityx", "Appliance.Control.ElectricityX"),
            ("meross.cap.energy.consumptionx", "Appliance.Control.ConsumptionX"),
            ("meross.cap.energy.consumptionh", "Appliance.Control.ConsumptionH")):
        capability = DEFAULT_CAPABILITIES.find(name, "^2")
        assert capability is not None
        assert namespace in capability.payloads


def test_electricityx_v2_selects_the_array_and_scales_fields():
    from custom_components.meross_local_cloud.profiles import (
        DEFAULT_CAPABILITIES,
    )

    capability = DEFAULT_CAPABILITIES.find(
        "meross.cap.energy.electricityx", "^2")
    assert capability is not None
    assert capability.state["select_path"] == "electricityx"
    assert capability.state["select_key"] == "channel"
    assert capability.state["fields"]["power"]["scale"] == 0.001
    assert capability.parse({
        "electricityx": [{"channel": 0, "power": 2000,
                          "voltage": 230, "current": 8}]},
        channel=0) == {"power": 2000, "voltage": 230, "current": 8}


def test_consumptionx_v2_uses_meross_lan_payload_shape():
    from custom_components.meross_local_cloud.profiles import (
        DEFAULT_CAPABILITIES,
    )

    capability = DEFAULT_CAPABILITIES.find(
        "meross.cap.energy.consumptionx", "^2")
    assert capability is not None
    payload = capability.payloads["Appliance.Control.ConsumptionX"]
    fields = payload["fields"]["consumptionx"]["items"]["fields"]
    assert set(fields) == {"date", "time", "value"}
    parsed = capability.parse({"consumptionx": [
        {"date": "2023-02-09", "time": 1, "value": 10},
        {"date": "2023-02-10", "time": 2, "value": 20},
    ]})
    assert parsed == {"consumption": 20}


def test_consumptionh_v2_uses_meross_lan_payload_shape():
    from custom_components.meross_local_cloud.profiles import (
        DEFAULT_CAPABILITIES,
    )

    capability = DEFAULT_CAPABILITIES.find(
        "meross.cap.energy.consumptionh", "^2")
    assert capability is not None
    payload = capability.payloads["Appliance.Control.ConsumptionH"]
    assert set(payload["fields"]) == {"channel", "total", "data"}
    assert capability.parse({
        "channel": 1, "total": 958,
        "data": [{"timestamp": 1721548740, "value": 0}],
    }) == {"consumption": 958}

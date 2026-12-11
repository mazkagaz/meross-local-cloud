"""Energy measurement capabilities for schema 4 MSS profiles."""
from __future__ import annotations

from dataclasses import replace as _replace

from typing import Any, Mapping, Optional

from .capabilities import CapabilityDefinition


def _parse_electricity(payload: Mapping[str, Any],
                       options: Optional[Mapping[str, Any]] = None,
                       channel: Optional[int] = None) -> dict:
    body = payload.get("electricity")
    if not isinstance(body, dict):
        return {}
    if channel is not None and payload.get("channel") not in (None, channel):
        return {}
    return {
        key: body[key]
        for key in ("power", "voltage", "current", "consumption")
        if key in body
    }


def _parse_list(namespace: str):
    def parse(payload: Mapping[str, Any],
              options: Optional[Mapping[str, Any]] = None,
              channel: Optional[int] = None) -> dict:
        values = payload.get(namespace)
        if isinstance(values, dict):
            values = [values]
        if not isinstance(values, list):
            return {}
        for item in values:
            if not isinstance(item, dict):
                continue
            if channel is not None and item.get("channel") not in (None, channel):
                continue
            if "value" in item:
                return {"consumption": item["value"]}
        return {}
    return parse


ELECTRICITY = CapabilityDefinition(
    name="meross.cap.energy.electricity",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.Control.Electricity",),
    consumes_namespaces=("Appliance.Control.Electricity",),
    fields={
        "power": {"type": "number", "unit": "W"},
        "voltage": {"type": "number", "unit": "V"},
        "current": {"type": "number", "unit": "A"},
        "consumption": {"type": "number", "unit": "kWh"},
    },
    state={
        "namespace": "Appliance.Control.Electricity",
        "fields": {
            "power": {"path": "electricity.power", "scale": 0.001},
            "voltage": {"path": "electricity.voltage", "scale": 0.1},
            "current": {"path": "electricity.current", "scale": 0.001},
            "consumption": {"path": "electricity.consumption", "scale": 0.001},
        },
    },
    contract_semantics="Electricity power/voltage/current/consumption",
    parse_fn=_parse_electricity,
)

ELECTRICITYX = CapabilityDefinition(
    name="meross.cap.energy.electricityx",
    version="1.0.0",
    priority=20,
    requires_abilities=("Appliance.Control.ElectricityX",),
    consumes_namespaces=("Appliance.Control.ElectricityX",),
    fields={
        "power": {"type": "number", "unit": "W"},
        "voltage": {"type": "number", "unit": "V"},
        "current": {"type": "number", "unit": "A"},
    },
    state={
        "namespace": "Appliance.Control.ElectricityX",
        "fields": {
            "power": {"path": "electricity.power", "scale": 0.001},
            "voltage": {"path": "electricity.voltage", "scale": 0.001},
            "current": {"path": "electricity.current", "scale": 0.001},
        },
    },
    contract_semantics="ElectricityX power/voltage/current",
    parse_fn=_parse_electricity,
)

CONSUMPTIONX = CapabilityDefinition(
    name="meross.cap.energy.consumptionx",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.Control.ConsumptionX",),
    consumes_namespaces=("Appliance.Control.ConsumptionX",),
    fields={"consumption": {"type": "number", "unit": "kWh"}},
    state={
        "namespace": "Appliance.Control.ConsumptionX",
        "select_path": "consumptionX",
        "select_key": "channel",
        "fields": {"consumption": {"path": "value", "scale": 0.001}},
    },
    contract_semantics="daily consumption",
    parse_fn=_parse_list("consumptionX"),
)

CONSUMPTIONH = CapabilityDefinition(
    name="meross.cap.energy.consumptionh",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.Control.ConsumptionH",),
    consumes_namespaces=("Appliance.Control.ConsumptionH",),
    fields={"consumption": {"type": "number", "unit": "kWh"}},
    state={
        "namespace": "Appliance.Control.ConsumptionH",
        "select_path": "consumptionH",
        "select_key": "channel",
        "fields": {"consumption": {"path": "value", "scale": 0.001}},
    },
    contract_semantics="hourly consumption",
    parse_fn=_parse_list("consumptionH"),
)

ENERGY_CAPABILITIES = (
    ELECTRICITY, ELECTRICITYX, CONSUMPTIONX, CONSUMPTIONH,
)

__all__ = [
    "CONSUMPTIONH",
    "CONSUMPTIONX",
    "ELECTRICITY",
    "ELECTRICITYX",
    "ENERGY_CAPABILITIES",
]



_ELECTRICITY_PAYLOAD = {
    "methods": ["GETACK", "PUSH"],
    "content": "sensor_fast",
    "fields": {
        "channel": {"type": "integer"},
        "electricity": {
            "type": "object",
            "fields": {
                "current": {"type": "number", "unit": "A", "scale": 0.001},
                "voltage": {"type": "number", "unit": "V", "scale": 0.1},
                "power": {"type": "number", "unit": "W", "scale": 0.001},
            },
        },
    },
}
_ELECTRICITYX_PAYLOAD = {
    "methods": ["GET", "GETACK", "PUSH"],
    "content": "sensor_fast",
    "fields": {
        "electricityx": {
            "type": "array",
            "items": {"type": "object", "fields": {
                "channel": {"type": "integer"},
                "power": {"type": "integer", "unit": "W"},
                "current": {"type": "integer", "unit": "A"},
                "voltage": {"type": "integer", "unit": "V"},
                "mConsume": {"type": "integer", "unit": "kWh"},
                "factor": {"type": "number"},
            }},
        },
    },
}
def _parse_consumptionx(payload, options=None, channel=None):
    values = payload.get("consumptionx")
    if not isinstance(values, list):
        return {}
    for item in reversed(values):
        if isinstance(item, dict) and "value" in item:
            return {"consumption": item["value"]}
    return {}


def _parse_consumptionh(payload, options=None, channel=None):
    value = payload.get("total")
    return {"consumption": value} if value is not None else {}


_CONSUMPTIONX_PAYLOAD = {
    "methods": ["GET", "GETACK", "PUSH"],
    "content": "sensor_fast",
    "fields": {
        "consumptionx": {
            "type": "array",
            "items": {
                "type": "object",
                "fields": {
                    "date": {"type": "string"},
                    "time": {"type": "integer"},
                    "value": {"type": "integer", "unit": "Wh"},
                },
            },
        },
    },
}
_CONSUMPTIONH_PAYLOAD = {
    "methods": ["GET", "GETACK", "PUSH"],
    "content": "sensor_fast",
    "fields": {
        "channel": {"type": "integer"},
        "total": {"type": "integer", "unit": "Wh"},
        "data": {
            "type": "array",
            "items": {
                "type": "object",
                "fields": {
                    "timestamp": {"type": "integer"},
                    "value": {"type": "integer", "unit": "Wh"},
                },
            },
        },
    },
}

def _parse_electricityx(payload, options=None, channel=None):
    values = payload.get("electricityx")
    if isinstance(values, dict):
        values = [values]
    if not isinstance(values, list):
        return {}
    for item in values:
        if not isinstance(item, dict):
            continue
        if channel is not None and item.get("channel") not in (None, channel):
            continue
        return {
            key: item[key]
            for key in ("power", "voltage", "current")
            if key in item
        }
    return {}


ELECTRICITY_V2 = _replace(
    ELECTRICITY, version="2.0.0",
    payloads={"Appliance.Control.Electricity": _ELECTRICITY_PAYLOAD})
ELECTRICITYX_V2 = _replace(
    ELECTRICITYX, version="2.0.0",
    state={
        "namespace": "Appliance.Control.ElectricityX",
        "select_path": "electricityx",
        "select_key": "channel",
        "fields": {
            "power": {"path": "power", "scale": 0.001},
            "voltage": {"path": "voltage", "scale": 0.001},
            "current": {"path": "current", "scale": 0.001},
        },
    },
    payloads={"Appliance.Control.ElectricityX": _ELECTRICITYX_PAYLOAD},
    parse_fn=_parse_electricityx)
CONSUMPTIONX_V2 = _replace(
    CONSUMPTIONX, version="2.0.0",
    fields={"consumption": {"type": "number", "unit": "Wh"}},
    state={
        "namespace": "Appliance.Control.ConsumptionX",
        "select_path": "consumptionx",
        "select_key": "time",
        "select_last": True,
        "fields": {"consumption": "value"},
    },
    payloads={"Appliance.Control.ConsumptionX": _CONSUMPTIONX_PAYLOAD},
    parse_fn=_parse_consumptionx)
CONSUMPTIONH_V2 = _replace(
    CONSUMPTIONH, version="2.0.0",
    fields={"consumption": {"type": "number", "unit": "Wh"}},
    state={
        "namespace": "Appliance.Control.ConsumptionH",
        "fields": {"consumption": "total"},
    },
    payloads={"Appliance.Control.ConsumptionH": _CONSUMPTIONH_PAYLOAD},
    parse_fn=_parse_consumptionh)

ENERGY_CAPABILITIES = (
    ELECTRICITY, ELECTRICITYX, CONSUMPTIONX, CONSUMPTIONH,
    ELECTRICITY_V2, ELECTRICITYX_V2, CONSUMPTIONX_V2, CONSUMPTIONH_V2,
)

__all__ += [
    "ELECTRICITY_V2", "ELECTRICITYX_V2", "CONSUMPTIONX_V2",
    "CONSUMPTIONH_V2",
]

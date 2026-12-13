"""Functional coverage for the compact diagnostic sensor."""
from types import SimpleNamespace

from custom_components.meross_local_cloud.broker_profile_sensor import (
    BrokerProfileSensor,
)


async def test_profile_sensor_does_not_expose_the_full_engine_manifest(hass):
    adapter = SimpleNamespace(summary=lambda: {
        "state": "connected",
        "engine_manifest": {
            "version": "3.3.0",
            "modules": [{"payload": "x" * 1000} for _ in range(30)],
            "capabilities": [{"payload": "x" * 1000} for _ in range(30)],
        },
        "clocks": {"device": {"state": "ok"}},
    })
    attributes = BrokerProfileSensor(adapter).extra_state_attributes

    assert "engine_manifest" not in attributes
    assert attributes["engine_manifest_version"] == "3.3.0"
    assert attributes["engine_modules"] == 30
    assert attributes["engine_capabilities"] == 30

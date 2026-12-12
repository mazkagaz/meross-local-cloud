"""Profile catalog compatibility notifications (functional)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from device_simulator import MSS310Simulator
from tests.catalog_signature import sign_catalog
from helpers import catalog_entry
from mqtt_bus import InMemoryMqttBus

from custom_components.meross_local_cloud.broker_adapter import (
    BrokerProfileAdapter,
)
from custom_components.meross_local_cloud.profiles import ENGINE_VERSION


async def start_adapter(hass, requires):
    bus = InMemoryMqttBus()
    bus.add(MSS310Simulator())
    entry = catalog_entry("mss310")
    entry["requires_engine"] = requires
    entry["profile"]["profile"]["requires_engine"] = requires
    catalog = {
        "schema_version": 2,
        "revision": "rev1",
        "engine": {"version": ENGINE_VERSION, "modules": []},
        "profiles": [entry],
    }
    coordinator = SimpleNamespace(
        credentials=SimpleNamespace(user_id="1", key="key", token="t"),
        mqtt_address=("localhost", 2001),
        mqtt_ssl_context=object(),
        http_api_endpoint="https://broker:2004",
        async_request_refresh=AsyncMock(),
    )
    with patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "BrokerMqttTransport", return_value=bus), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_list_devices", AsyncMock(return_value=[
                    SimpleNamespace(uuid="u1", online=True)])), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_revision", AsyncMock(return_value={
                    "revision": "rev1", "count": 1})), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_catalog", AsyncMock(return_value=sign_catalog(catalog))):
        adapter = BrokerProfileAdapter(hass, coordinator)
        await adapter.async_start()
    return adapter


def capture_notifications(monkeypatch):
    from homeassistant.components import persistent_notification

    created, dismissed = [], []
    monkeypatch.setattr(
        persistent_notification, "async_create",
        lambda *args, **kwargs: created.append((args, kwargs)))
    monkeypatch.setattr(
        persistent_notification, "async_dismiss",
        lambda *args, **kwargs: dismissed.append((args, kwargs)))
    return created, dismissed


async def test_legacy_profile_does_not_ask_for_integration_update(
        hass, monkeypatch):
    created, dismissed = capture_notifications(monkeypatch)
    adapter = await start_adapter(hass, "<2.8")
    try:
        assert adapter.registry.requires_integration_update is False
        assert created == []
        assert dismissed
    finally:
        await adapter.async_stop()


async def test_future_profile_asks_for_integration_update(hass, monkeypatch):
    created, dismissed = capture_notifications(monkeypatch)
    adapter = await start_adapter(hass, ">=99.0")
    try:
        assert adapter.registry.requires_integration_update is True
        assert created
        assert dismissed == []
        assert created[0][1]["notification_id"] == (
            "meross_local_cloud_profile_engine_update")
    finally:
        await adapter.async_stop()

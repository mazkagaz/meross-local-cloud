"""Startup probe retries after a transient broker failure."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from device_simulator import MSS310Simulator
from tests.catalog_signature import sign_catalog
from helpers import catalog_entry, wait_for
from mqtt_bus import InMemoryMqttBus

from custom_components.meross_local_cloud import broker_adapter as module
from custom_components.meross_local_cloud.broker_adapter import (
    BrokerProfileAdapter,
)


async def test_startup_probe_recovers_without_entry_reload(hass, monkeypatch):
    monkeypatch.setattr(module, "STARTUP_RETRY_DELAYS", (0.01,))
    bus = InMemoryMqttBus()
    bus.add(MSS310Simulator())
    catalog = {
        "schema_version": 1,
        "revision": "rev1",
        "profiles": [catalog_entry("mss310")],
    }
    fetch_catalog = AsyncMock(
        side_effect=[RuntimeError("broker not ready"), sign_catalog(catalog)])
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
                "async_fetch_catalog", fetch_catalog):
        adapter = BrokerProfileAdapter(hass, coordinator)
        adapter.start_background(hass)
        assert await wait_for(lambda: adapter.state == "connected")
        assert fetch_catalog.await_count == 2
        await adapter.async_stop()


async def test_pre_commit_failure_rolls_back_then_retries_without_tentative_save(
        hass, monkeypatch):
    monkeypatch.setattr(module, "STARTUP_RETRY_DELAYS", (0.05,))
    bus = InMemoryMqttBus()
    bus.add(MSS310Simulator())
    catalog = {
        "schema_version": 1,
        "revision": "rev1",
        "profiles": [catalog_entry("mss310")],
    }
    fetch_catalog = AsyncMock(return_value=sign_catalog(catalog))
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
                "async_fetch_catalog", fetch_catalog):
        adapter = BrokerProfileAdapter(hass, coordinator)
        store = SimpleNamespace(
            async_load=AsyncMock(return_value=None),
            async_save=AsyncMock(),
        )
        adapter._state_store = store
        adapter._sync_unsupported_issues = Mock(
            side_effect=[RuntimeError("pre-commit failure"), None])

        adapter.start_background(hass)
        assert await wait_for(lambda: adapter.state == "error")
        assert adapter._generation_published is False
        assert adapter.descriptors == {}
        assert adapter.runtimes == {}
        store.async_save.assert_not_awaited()

        assert await wait_for(lambda: adapter.state == "connected")
        assert adapter._generation_published is True
        assert fetch_catalog.await_count == 2
        assert adapter._sync_unsupported_issues.call_count == 2
        await adapter.async_stop()

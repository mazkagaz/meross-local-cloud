from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pytest_homeassistant.common import MockConfigEntry

import custom_components.meross_local_cloud as integration
from custom_components.meross_local_cloud import (
    async_remove_entry,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.meross_local_cloud.broker_http import BrokerCredentials
from custom_components.meross_local_cloud.common import (
    BROKER_ADAPTER,
    CONF_HTTP_ENDPOINT,
    CONF_STORED_CREDS,
    DOMAIN,
)


async def test_unload_stops_the_adapter_even_if_a_platform_fails():
    adapter = SimpleNamespace(async_stop=AsyncMock())
    hass = MagicMock()
    hass.data = {DOMAIN: {BROKER_ADAPTER: adapter, "update": {"entity"}}}
    hass.config_entries.async_forward_entry_unload = AsyncMock(return_value=False)

    assert await async_unload_entry(hass, SimpleNamespace(entry_id="entry")) is False
    adapter.async_stop.assert_awaited_once()
    assert DOMAIN not in hass.data


async def test_remove_entry_clears_persistent_stores(monkeypatch):
    stores = []

    class FakeStore:
        def __init__(self, hass, version, key):
            stores.append(key)
            self.async_remove = AsyncMock()

        async def async_remove(self):
            return None

    monkeypatch.setattr("homeassistant.helpers.storage.Store", FakeStore)
    hass = MagicMock()
    hass.config_entries.async_entries.return_value = []

    await async_remove_entry(hass, SimpleNamespace(entry_id="entry"))

    assert f"{DOMAIN}.missing_devices.entry" in stores
    assert f"{DOMAIN}.runtime_state" in stores


class _Coordinator:
    def __init__(self, **kwargs):
        self.data = {}
        self.credentials = SimpleNamespace()
        self.http_api_endpoint = kwargs["http_api_endpoint"]
        self.http_ssl_context = kwargs["http_ssl_context"]
        self.user_agent = "test"

    async def initial_setup(self):
        return None

    def async_add_listener(self, callback):
        return lambda: None

    async def async_stop(self):
        return None


class _Adapter:
    def __init__(self, hass, coordinator):
        self.state = "connected"
        self.entities_only = False

    def start_background(self, hass):
        return None

    async def async_stop(self):
        return None

    def async_update_devices(self, devices):
        return None

    def unknown_devices(self, devices):
        return []


async def test_setup_reports_tls_verification_flags(hass, monkeypatch):
    endpoint = "https://10.0.0.5:2004"
    entry = MockConfigEntry(domain=DOMAIN, data={
        CONF_HTTP_ENDPOINT: endpoint,
        CONF_STORED_CREDS: {
            "token": "token", "key": "key", "user_id": "1",
            "user_email": "local", "domain": endpoint, "mqtt_domain": "",
            "issued_on": "2026-11-28T10:00:00+00:00",
        },
    })
    entry.add_to_hass(hass)

    async def prepare(*args, **kwargs):
        return ("ca-pem", "fp", object(), True, False, {}, None)

    monkeypatch.setattr(integration, "_async_prepare_tls", prepare)
    monkeypatch.setattr(integration, "MerossCoordinator", _Coordinator)
    monkeypatch.setattr(integration, "BrokerProfileAdapter", _Adapter)
    monkeypatch.setattr(
        integration, "RollerShutterConfigCache", lambda *a, **kw: object())
    monkeypatch.setattr(
        integration, "async_prune_stale_profile_entities", MagicMock())
    monkeypatch.setattr(
        hass.config_entries, "async_forward_entry_setups", AsyncMock())
    monkeypatch.setattr(
        hass.config_entries, "async_forward_entry_unload",
        AsyncMock(return_value=True))

    assert await async_setup_entry(hass, entry) is True
    tls_info = hass.data[DOMAIN]["TLS_INFO"]
    assert tls_info["http_chain_verified"] is True
    assert tls_info["mqtt_chain_verified"] is True
    assert tls_info["http_hostname_verified"] is True
    assert tls_info["mqtt_hostname_verified"] is False
    assert tls_info["http_verified"] is True
    assert tls_info["mqtt_verified"] is False


async def test_coordinator_session_expiry_starts_unknown(hass):
    """A freshly built coordinator has no session expiry information."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    creds = BrokerCredentials(
        token="token", key="key", user_id="1", user_email="local",
        domain="https://10.0.0.5:2004", mqtt_domain="",
        issued_on=datetime.now(timezone.utc))
    coordinator = integration.MerossCoordinator(
        hass=hass,
        config_entry=entry,
        http_api_endpoint="https://10.0.0.5:2004",
        creds=creds,
        mqtt_override_address=None,
        update_interval=timedelta(seconds=120),
        ua_header="test",
        ca_pem="ca-pem",
    )
    assert coordinator.session_expires_at is None
    assert coordinator.session_idle_expires_at is None

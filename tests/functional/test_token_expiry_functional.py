"""Functional: session token expiry polling through a real setup (R2.b/R2.d)."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry

import custom_components.meross_local_cloud as integration
from custom_components.meross_local_cloud import async_setup_entry
from custom_components.meross_local_cloud.broker_devices import BrokerDeviceInfo
from custom_components.meross_local_cloud.broker_http import BrokerHttpError
from custom_components.meross_local_cloud.common import (
    BROKER_ADAPTER,
    CONF_HTTP_ENDPOINT,
    CONF_STORED_CREDS,
    DEVICE_LIST_COORDINATOR,
    DOMAIN,
)
from custom_components.meross_local_cloud.repairs import token_expiry_issue_id

ENDPOINT = "https://10.0.0.5:2004"


class _FakeAdapter:
    """Stand-in for BrokerProfileAdapter: MQTT is out of scope here."""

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


def _credentials(endpoint):
    return {
        "token": "token",
        "key": "key",
        "user_id": "1",
        "user_email": "local",
        "domain": endpoint,
        "mqtt_domain": "",
        "issued_on": "2026-11-28T10:00:00+00:00",
    }


async def _setup_entry(hass, monkeypatch, ca_pem, server_pem, session_handler):
    """Run a full async_setup_entry with only the network edges mocked."""
    entry = MockConfigEntry(domain=DOMAIN, data={
        CONF_HTTP_ENDPOINT: ENDPOINT,
        CONF_STORED_CREDS: _credentials(ENDPOINT),
    })
    entry.add_to_hass(hass)

    async def fake_fetch_ca(_endpoint):
        return ca_pem

    class _FakeHttpClient:
        def __init__(self, *args, **kwargs):
            pass

        async def async_post(self, path, payload=None):
            return await session_handler(path, payload)

    monkeypatch.setattr(integration, "async_fetch_ca", fake_fetch_ca)
    monkeypatch.setattr(
        integration, "fetch_server_certificate",
        lambda _host, _port: server_pem)
    monkeypatch.setattr(integration, "BrokerHttpClient", _FakeHttpClient)
    monkeypatch.setattr(integration, "BrokerProfileAdapter", _FakeAdapter)
    monkeypatch.setattr(
        integration, "async_list_devices",
        AsyncMock(return_value=[BrokerDeviceInfo(
            uuid="u1", name="Shutter", device_type="mrs100", online=True)]))
    monkeypatch.setattr(
        hass.config_entries, "async_forward_entry_setups", AsyncMock())
    monkeypatch.setattr(
        hass.config_entries, "async_forward_entry_unload",
        AsyncMock(return_value=True))

    assert await async_setup_entry(hass, entry) is True

    coordinator = hass.data[DOMAIN][DEVICE_LIST_COORDINATOR]
    # Defuse the polling timer scheduled by the first listener: the test
    # drives the poll explicitly.
    coordinator.update_interval = None
    coordinator._async_unsub_refresh()
    return entry, coordinator


async def test_old_broker_without_session_endpoint_keeps_setup_and_poll(
        hass, monkeypatch, ca_pem, server_pem):
    """R2.d: a 404 on /v1/Auth/session degrades to 'unknown', silently."""

    async def no_session_endpoint(path, payload=None):
        raise BrokerHttpError(f"HTTP 404 on {path}", status=404)

    entry, coordinator = await _setup_entry(
        hass, monkeypatch, ca_pem, server_pem, no_session_endpoint)

    await coordinator.async_refresh()

    assert coordinator.last_update_success is True
    assert set(coordinator.data) == {"u1"}
    assert coordinator.session_expires_at is None
    assert coordinator.session_idle_expires_at is None
    assert ir.async_get(hass).async_get_issue(
        DOMAIN, token_expiry_issue_id(entry.entry_id)) is None
    assert hass.data[DOMAIN][BROKER_ADAPTER] is not None


async def test_expiring_token_raises_the_issue_on_the_first_poll(
        hass, monkeypatch, ca_pem, server_pem):
    """R2.b: an expiry within 60 days creates the fixable issue at poll time."""
    expires = datetime.now(timezone.utc) + timedelta(days=30)
    idle = datetime.now(timezone.utc) + timedelta(days=7)

    async def session_endpoint(path, payload=None):
        assert path == "/v1/Auth/session"
        return {
            "session_expires_at": expires.isoformat(),
            "session_idle_expires_at": idle.isoformat(),
        }

    entry, coordinator = await _setup_entry(
        hass, monkeypatch, ca_pem, server_pem, session_endpoint)
    issue_id = token_expiry_issue_id(entry.entry_id)

    # Setup alone never calls the session endpoint: no issue yet.
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None

    await coordinator.async_refresh()

    assert coordinator.last_update_success is True
    assert set(coordinator.data) == {"u1"}
    assert coordinator.session_expires_at == expires
    assert coordinator.session_idle_expires_at == idle
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.is_fixable is True
    assert issue.translation_key == "token_expiry_detected"

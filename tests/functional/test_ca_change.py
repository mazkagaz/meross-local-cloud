"""Functional: a changed broker CA fails closed without mutating the entry."""
import pytest
from homeassistant.exceptions import ConfigEntryNotReady
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meross_local_cloud import async_setup_entry
from custom_components.meross_local_cloud.common import (
    CONF_CA_FINGERPRINT,
    CONF_HTTP_ENDPOINT,
    CONF_STORED_CREDS,
    DOMAIN,
)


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


async def test_ca_change_fails_closed_without_mutating_entry(
        hass, monkeypatch, ca_pem, server_pem):
    endpoint = "https://10.0.0.5:2004"
    entry = MockConfigEntry(domain=DOMAIN, data={
        CONF_HTTP_ENDPOINT: endpoint,
        CONF_STORED_CREDS: _credentials(endpoint),
        CONF_CA_FINGERPRINT: "AA:BB:CC",
    })
    entry.add_to_hass(hass)
    original_data = dict(entry.data)

    async def fake_fetch(_endpoint):
        return ca_pem

    monkeypatch.setattr(
        "custom_components.meross_local_cloud.async_fetch_ca",
        fake_fetch)
    monkeypatch.setattr(
        "custom_components.meross_local_cloud.fetch_server_certificate",
        lambda _host, _port: server_pem)

    with pytest.raises(ConfigEntryNotReady, match="certificate changed"):
        await async_setup_entry(hass, entry)

    assert entry.data == original_data
    assert entry.data[CONF_CA_FINGERPRINT] == "AA:BB:CC"
    assert DOMAIN not in hass.data

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.meross_local_cloud import (
    async_remove_entry,
    async_unload_entry,
)
from custom_components.meross_local_cloud.common import BROKER_ADAPTER, DOMAIN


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

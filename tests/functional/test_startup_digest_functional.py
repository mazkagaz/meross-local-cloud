"""Functional test: startup digest state is persisted then restored (issue #215).

End-to-end over a real ``hass``: a first startup seeds the switch from the
System.All digest and the debounced save persists it; a second startup whose
descriptor carries no digest relies on the restored state alone.
"""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from custom_components.meross_local_cloud import broker_adapter as module
from custom_components.meross_local_cloud.broker_adapter import BrokerProfileAdapter
from custom_components.meross_local_cloud.runtime_store import RuntimeStateStore
from tests.catalog_signature import sign_catalog
from tests.test_broker_profiles_adapter import (
    MSS305_PROFILES,
    coordinator,
    startup_catalog,
    startup_payload,
    startup_transport,
)


async def start_adapter(hass, body):
    signed = sign_catalog(startup_catalog(*MSS305_PROFILES))
    with patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "async_list_devices", AsyncMock(
                return_value=[SimpleNamespace(uuid="u1")])), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "BrokerMqttTransport", return_value=startup_transport(body)()), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_revision", AsyncMock(
                    return_value={"revision": "abc", "count": 1})), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_catalog", AsyncMock(return_value=signed)):
        adapter = BrokerProfileAdapter(hass, coordinator())
        await adapter.async_start()
    return adapter


async def test_startup_digest_state_is_persisted_and_restored(hass, monkeypatch):
    # Patch the debounce instead of sleeping 5 s of real time (CI stability).
    monkeypatch.setattr(module, "SAVE_DELAY", 0.01)

    first = await start_adapter(hass, startup_payload(onoff=1))
    assert first.summary()["state"] == "connected"
    assert first.runtimes["u1"].entities["switch"].values["onoff"] == 1

    data = None
    for _ in range(200):
        await asyncio.sleep(0.01)
        data = await RuntimeStateStore(hass).async_load()
        if data:
            break
    assert data is not None, "the debounced save never persisted the state"
    switch = data["devices"]["u1"]["entities"]["switch"]
    assert switch["values"]["onoff"] == 1
    await first.async_stop()

    # Second startup on the same store, descriptor WITHOUT digest: the restored
    # state takes over because the digest is not reapplied.
    second = await start_adapter(hass, startup_payload(with_digest=False))
    assert second.summary()["state"] == "connected"
    runtime = second.runtimes["u1"]
    assert second._restored_runtime_entities >= 1
    assert runtime.entities["switch"].values["onoff"] == 1
    assert second._startup_digests == {}
    await second.async_stop()

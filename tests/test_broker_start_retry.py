"""Startup retry behaviour when the broker is not ready after HA boot."""
import asyncio
from unittest.mock import AsyncMock, Mock

from custom_components.meross_local_cloud import broker_adapter as module
from custom_components.meross_local_cloud.broker_adapter import (
    BrokerProfileAdapter,
)


def make_adapter(hass, probe):
    adapter = BrokerProfileAdapter.__new__(BrokerProfileAdapter)
    adapter._hass = hass
    adapter._coordinator = None
    adapter._transport = None
    adapter._http = None
    adapter._task = None
    adapter._watch_task = None
    adapter._reconnect_task = None
    adapter._retry_task = None
    adapter._retry_attempt = 0
    adapter._stopping = False
    adapter.state = "idle"
    adapter.last_error = None
    adapter._listeners = []
    adapter.schedulers = {}
    adapter._save_task = None
    adapter._get_state_store = lambda: None
    adapter._async_probe = probe
    adapter._notify_changed = Mock()
    adapter._notify_ready = Mock()
    adapter._start_catalog_watch = Mock()
    return adapter


async def test_failed_start_retries_and_recovers(hass, monkeypatch):
    monkeypatch.setattr(module, "STARTUP_RETRY_DELAYS", (0.0,))
    probe = AsyncMock(side_effect=[RuntimeError("broker not ready"), None])
    adapter = make_adapter(hass, probe)

    adapter.start_background(hass)
    await asyncio.sleep(0.05)
    await hass.async_block_till_done()

    assert probe.await_count == 2
    assert adapter.state == "connected"
    assert adapter._retry_task is None
    adapter._notify_ready.assert_called_once()


async def test_retry_is_not_duplicated(hass, monkeypatch):
    monkeypatch.setattr(module, "STARTUP_RETRY_DELAYS", (10.0,))
    probe = AsyncMock(side_effect=RuntimeError("broker not ready"))
    adapter = make_adapter(hass, probe)

    adapter.start_background(hass)
    await asyncio.sleep(0.05)
    adapter.start_background(hass)
    await asyncio.sleep(0.05)

    assert probe.await_count == 1
    assert adapter._retry_task is not None
    await adapter.async_stop()


async def test_stop_cancels_the_pending_retry(hass, monkeypatch):
    monkeypatch.setattr(module, "STARTUP_RETRY_DELAYS", (10.0,))
    probe = AsyncMock(side_effect=RuntimeError("broker not ready"))
    adapter = make_adapter(hass, probe)

    adapter.start_background(hass)
    await asyncio.sleep(0.05)
    assert adapter._retry_task is not None

    await adapter.async_stop()

    assert adapter._retry_task is None
    assert adapter.state == "stopped"


def test_retry_delays_are_capped(monkeypatch):
    monkeypatch.setattr(module, "STARTUP_RETRY_DELAYS", (5.0, 15.0))
    assert module._startup_retry_delay(0) == 5.0
    assert module._startup_retry_delay(1) == 15.0
    assert module._startup_retry_delay(99) == 15.0


async def test_match_profiles_passes_descriptor_abilities(monkeypatch):
    from types import SimpleNamespace

    from custom_components.meross_local_cloud.profiles.compiler import (
        CompiledProfile,
    )
    from custom_components.meross_local_cloud.profiles.models import ProfileMeta

    adapter = BrokerProfileAdapter.__new__(BrokerProfileAdapter)
    adapter.registry = object()
    adapter.descriptors = {
        "u1": {
            "name": "MSS620",
            "type": "mss620",
            "subType": "eu",
            "mac": None,
            "abilities": ["Appliance.Control.Electricity"],
            "firmware": "7.6.20",
            "is_hub": False,
            "channels": [0],
            "subdevices": [],
        },
    }
    adapter.devices_matched = 0
    adapter.devices_unmatched = 0
    adapter.match_ambiguities = 0
    adapter._unmatched = {}
    adapter._last_firmware = {}
    adapter._last_abilities = {}
    adapter.compile_errors = []
    adapter.runtimes = {}
    adapter._schedule_state_save = lambda: None
    calls = []

    class Compiler:
        def compile(self, profile, abilities, firmware=None):
            calls.append((profile.id, tuple(abilities), firmware))
            return CompiledProfile(profile.id, profile.version, 2)

    profile = ProfileMeta(
        id="mss.optional", version="1", source="test", digest=None,
        requires_engine=None, data={})
    monkeypatch.setattr(
        module, "match_profile",
        lambda registry, context: SimpleNamespace(
            profile=profile, ambiguous=False))

    adapter.compiler = Compiler()
    adapter._match_profiles()

    assert calls == [
        ("mss.optional", ("Appliance.Control.Electricity",), "7.6.20")]
    assert "u1" in adapter.runtimes

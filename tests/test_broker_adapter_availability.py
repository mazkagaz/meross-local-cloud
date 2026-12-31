"""D5-b/D5-c: availability, discovery and unbind cleanup."""
import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from pytest_homeassistant.common import MockConfigEntry

from custom_components.meross_local_cloud.broker_adapter import BrokerProfileAdapter
from custom_components.meross_local_cloud.clock_diagnostics import ClockTracker
from custom_components.meross_local_cloud.common import (
    DOMAIN,
    MISSING_TRACKER,
)


def _parent_link(registry, parent):
    if hasattr(registry, "async_get_device_by_identifier"):
        return {"via_device_id": parent.id}
    return {"via_device": next(iter(parent.identifiers))}


def adapter(state="connected"):
    instance = BrokerProfileAdapter.__new__(BrokerProfileAdapter)
    instance.state = state
    instance.device_online = {}
    instance._listeners = []
    instance._unmatched = {}
    instance._transport = None
    instance.clock_tracker = ClockTracker()
    return instance


def describe_report():
    return {
        "abilities_state": "abilities_ok",
        "source": "ability",
        "attempts": 1,
        "latency_ms": 12,
        "error_category": None,
    }


def test_dispatch_passes_the_device_sample_time_to_runtime():
    instance = adapter()
    calls = []
    instance.runtimes = {"u1": SimpleNamespace(
        dispatch=lambda *args, **kwargs: calls.append((args, kwargs)))}
    message = SimpleNamespace(
        uuid="u1", namespace="Appliance.Control.Electricity",
        method="PUSH", payload={"power": 1000},
        header={"timestamp": 1_700_000_000, "timestampMs": 250})

    instance._dispatch_message(message)

    assert calls[0][1]["sample_time"] == 1_700_000_000.25


def test_clock_diagnostics_are_observed_without_active_sync():
    instance = adapter()

    instance._observe_clock_message(SimpleNamespace(
        uuid="u1", header={
            "timestamp": int(time.time()), "timestampMs": 0}))

    state = instance.clock_diagnostics("u1")
    assert state["sync_owner"] == "broker"
    assert state["timestamp_usable"] is True
    assert state["state"] == "ok"


def test_devlist_poll_updates_availability_and_notifies():
    instance = adapter()
    calls = []
    instance.add_listener(lambda: calls.append("changed"))

    instance.async_update_devices([
        SimpleNamespace(uuid="u1", online=True),
        SimpleNamespace(uuid="u2", online=False),
    ])
    instance.async_update_devices([
        SimpleNamespace(uuid="u1", online=True),
        SimpleNamespace(uuid="u2", online=False),
    ])

    assert instance.device_online == {"u1": True, "u2": False}
    assert len(calls) == 1


def test_system_and_hub_online_pushes_update_availability():
    instance = adapter()

    instance._apply_online(
        "u1", "Appliance.System.Online", {"online": {"status": 2}})
    assert instance.device_online["u1"] is False

    instance._apply_online(
        "hub", "Appliance.Hub.Online", {"status": 1})
    assert instance.device_online["hub"] is True

    instance._apply_online("ignored", "Appliance.Control.Light", {})
    assert "ignored" not in instance.device_online


def test_unknown_devices_are_reported_for_reload():
    instance = adapter()
    instance.descriptors = {"u1": {}}

    instance._undescribed = {"u2"}
    assert instance.unknown_devices([
        SimpleNamespace(uuid="u1"), SimpleNamespace(uuid="u2"),
        SimpleNamespace(uuid="u3")]) == {"u3"}


def test_availability_requires_a_connected_adapter():
    instance = adapter(state="starting")
    instance.device_online["u1"] = True

    assert instance.device_available("u1") is False
    instance.state = "connected"
    assert instance.device_available("u1") is True
    assert instance.device_available("unknown") is True


async def test_forget_device_purges_runtime_and_clock_state(hass):
    instance = adapter()
    instance._hass = hass
    instance.schedulers = {}
    instance.runtimes = {"u1": SimpleNamespace(energy_state=object())}
    instance.descriptors = {"u1": {}}
    instance._describe_reports = {"u1": describe_report()}
    instance.device_online = {"u1": True}
    instance.clock_tracker.observe(
        "u1", {"timestamp": 1_700_000_000}, 1_700_000_000)

    await instance.async_forget_device("u1")

    assert instance.runtimes == {}
    assert instance.descriptors == {}
    assert instance.device_online == {}
    assert instance.clock_diagnostics("u1") is None
    assert instance.describe_diagnostics("u1") is None


async def test_unbind_removes_device_subdevice_and_entities(hass):
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry1")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    top = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "#BASE:u1")},
        name="volet")
    sub = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "#BASE:u1#SUB:s1")},
        name="sonde",
        **_parent_link(devices, top))
    other = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "#BASE:u10")},
        name="autre")
    entities = er.async_get(hass)
    for device, unique_id in (
            (top, "switch:#BASE:u1:0"),
            (sub, "sensor:#BASE:u1#SUB:s1:0")):
        entities.async_get_or_create(
            domain=unique_id.split(":", 1)[0],
            platform=DOMAIN,
            unique_id=unique_id,
            config_entry=entry,
            device_id=device.id,
            suggested_object_id=unique_id.replace(":", "_"))

    forgotten = []

    class Tracker:
        async def async_forget(self, uuid):
            forgotten.append(uuid)

    instance = adapter()
    instance._hass = hass
    instance._coordinator = SimpleNamespace(config_entry_id=entry.entry_id)
    instance.runtimes = {"u1": object()}
    instance.schedulers = {}
    instance.descriptors = {"u1": {}}
    instance._describe_reports = {"u1": describe_report()}
    instance.device_online = {"u1": True}
    hass.data[DOMAIN] = {MISSING_TRACKER: Tracker()}

    await instance._async_remove_unbound("u1")

    assert devices.async_get(top.id) is None
    assert devices.async_get(sub.id) is None
    assert devices.async_get(other.id) is not None
    assert er.async_get(hass).async_get_entity_id(
        "switch", DOMAIN, "switch:#BASE:u1:0") is None
    assert forgotten == ["u1"]
    assert instance.runtimes == {}
    assert instance.descriptors == {}
    assert instance.device_online == {}
    assert instance.describe_diagnostics("u1") is None


async def test_reconnect_burst_keeps_last_describe_report(monkeypatch):
    from custom_components.meross_local_cloud import broker_adapter as module

    monkeypatch.setattr(module, "RECONNECT_REFRESH_DELAYS", (0.0,))
    instance = adapter()
    assert instance.describe_diagnostics("u1") is None
    report = describe_report()
    instance._describe_reports = {"u1": dict(report)}
    instance._coordinator = SimpleNamespace(
        async_request_refresh=AsyncMock())
    instance._transport = SimpleNamespace(async_describe=AsyncMock())
    instance.schedulers = {}
    instance._hass = SimpleNamespace(data={})

    await instance._async_reconnect_burst()

    assert instance.describe_diagnostics("u1") == report
    instance._coordinator.async_request_refresh.assert_awaited_once()
    instance._transport.async_describe.assert_not_awaited()


def test_descriptor_channels_are_normalized():
    from custom_components.meross_local_cloud.broker_adapter import (
        _descriptor_channels,
    )

    descriptor = SimpleNamespace(channels=[2, 0, True, -1, "1", 2])

    assert _descriptor_channels(descriptor) == [0, 2]
    assert _descriptor_channels(SimpleNamespace()) == []


def test_profile_matching_expands_channel_entities():
    from pathlib import Path

    import yaml

    from custom_components.meross_local_cloud.profiles import (
        ProfileCompiler,
        ProfileMeta,
        ProfileRegistry,
    )

    data = yaml.safe_load(
        (Path(__file__).parent / "fixtures" / "profiles" / "mss425.yaml")
        .read_text())
    profile = ProfileMeta(
        id=data["profile"]["id"], version=data["profile"]["version"],
        source="test", digest="hash", requires_engine=None, data=data)
    registry = ProfileRegistry(
        revision="rev", schema_version=2,
        profiles={profile.id: profile})
    instance = adapter()
    instance.registry = registry
    instance.compiler = ProfileCompiler()
    instance.runtimes = {}
    instance.descriptors = {"strip1": {
        "name": "Strip", "type": "mss425", "subType": None,
        "firmware": "4.0.0", "hardware": None,
        "abilities": ["Appliance.Control.ToggleX"],
        "mac": "AA:BB:CC:DD:EE:FF", "is_hub": False,
        "channels": [0, 2], "subdevices": [],
    }}
    instance.match_ambiguities = 0
    instance.devices_matched = 0
    instance.devices_unmatched = 0
    instance.subdevices_matched = 0
    instance.subdevices_unmatched = 0
    instance.compile_errors = []

    instance._match_profiles()

    runtime = instance.runtimes["strip1"]
    assert set(runtime.profile.entities) == {"outlet_0", "outlet_2"}
    assert set(runtime.entities) == {"outlet_0", "outlet_2"}
    assert instance.devices_matched == 1


async def test_runtime_state_is_restored_before_entities():
    from pathlib import Path

    import yaml

    from custom_components.meross_local_cloud.profiles import (
        ProfileCompiler,
        ProfileMeta,
    )
    from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime
    from custom_components.meross_local_cloud.runtime_store import (
        snapshot_runtimes,
    )

    data = yaml.safe_load(
        (Path(__file__).parent / "fixtures" / "profiles" / "mrs100.yaml")
        .read_text())
    profile = ProfileMeta(
        id=data["profile"]["id"], version=data["profile"]["version"],
        source="test", digest="hash", requires_engine=None, data=data)
    compiled = ProfileCompiler().compile(profile)
    source = DeviceRuntime("u1", compiled)
    source.entities["cover"].values["position"] = 0
    source.entities["backlight"].values["onoff"] = 1

    instance = adapter()
    instance.runtimes = {"u1": DeviceRuntime("u1", compiled)}
    instance._state_store = SimpleNamespace(
        async_load=AsyncMock(return_value=snapshot_runtimes({"u1": source})))

    await instance._async_restore_state()

    assert instance._restored_runtime_entities == 2
    assert instance.runtimes["u1"].entities["cover"].values == {"position": 0}
    assert instance.runtimes["u1"].entities[
        "backlight"].values == {"onoff": 1}


async def test_stop_before_commit_never_persists_tentative_runtimes(hass):
    instance = adapter(state="starting")
    instance._hass = hass
    instance._task = None
    instance.schedulers = {}
    instance.runtimes = {"u1": object()}
    instance.descriptors = {"u1": {}}
    instance._describe_reports = {"u1": describe_report()}
    instance._describe_pending = set()
    instance._save_pending_publication = True
    instance._get_state_store = Mock(
        side_effect=AssertionError("store must not be opened"))

    await instance.async_stop()

    assert instance.state == "stopped"
    assert instance._generation_published is False
    assert instance.runtimes == {}
    assert instance.descriptors == {}
    assert instance._describe_reports == {}
    assert instance._save_pending_publication is False
    instance._get_state_store.assert_not_called()


async def test_stop_after_commit_persists_the_committed_generation_once(hass):
    instance = adapter(state="connected")
    instance._hass = hass
    instance._task = None
    instance._generation_published = True
    instance.schedulers = {}
    instance.runtimes = {"u1": object()}
    instance.descriptors = {"u1": {}}
    instance._describe_reports = {"u1": describe_report()}
    store = SimpleNamespace(async_save=AsyncMock())
    instance._state_store = store

    await instance.async_stop()

    assert instance.state == "stopped"
    assert instance._generation_published is True
    assert instance._describe_reports == {}
    store.async_save.assert_awaited_once_with(instance.runtimes)


async def test_pre_commit_save_requests_coalesce_and_replay_only_once(
        hass, monkeypatch):
    from custom_components.meross_local_cloud import broker_adapter as module

    monkeypatch.setattr(module, "SAVE_DELAY", 0.0)
    instance = adapter(state="starting")
    instance._hass = hass
    instance._save_task = None
    instance.runtimes = {"u1": object()}
    store = SimpleNamespace(async_save=AsyncMock())
    instance._get_state_store = Mock(return_value=store)

    instance._schedule_state_save()
    instance._schedule_state_save()

    assert instance._save_pending_publication is True
    assert instance._save_task is None
    instance._get_state_store.assert_not_called()
    store.async_save.assert_not_awaited()

    instance._generation_published = True
    instance._replay_pending_state_save()
    task = instance._save_task
    instance._replay_pending_state_save()
    instance._replay_pending_state_save()

    assert instance._save_pending_publication is False
    assert instance._save_task is task
    await hass.async_block_till_done()
    store.async_save.assert_awaited_once_with(instance.runtimes)


async def test_delayed_save_rechecks_publication_immediately_before_write(
        hass, monkeypatch):
    from custom_components.meross_local_cloud import broker_adapter as module

    monkeypatch.setattr(module, "SAVE_DELAY", 0.01)
    instance = adapter(state="connected")
    instance._hass = hass
    instance._generation_published = True
    instance.runtimes = {"u1": object()}
    store = SimpleNamespace(async_save=AsyncMock())
    instance._state_store = store

    task = asyncio.create_task(instance._async_save_state())
    await asyncio.sleep(0)
    instance._generation_published = False
    await task
    store.async_save.assert_not_awaited()

    instance._generation_published = True
    instance._generation_abandoned = False
    instance._stopping = False
    task = asyncio.create_task(instance._async_save_state())
    await asyncio.sleep(0)
    instance._generation_abandoned = True
    await task
    store.async_save.assert_not_awaited()

    monkeypatch.setattr(module, "SAVE_DELAY", 0.0)
    instance._generation_abandoned = False
    await instance._async_save_state()
    store.async_save.assert_awaited_once_with(instance.runtimes)


def test_new_instance_defaults_keep_save_and_reprobe_guards_closed():
    instance = adapter(state="starting")
    instance._hass = None
    instance._save_task = None

    assert instance._reject_reprobe() is False
    assert instance._reject_concurrent_start() is False
    instance._schedule_state_save()
    assert instance._save_pending_publication is True
    assert instance._save_task is None


async def test_stop_cancels_delayed_save_before_other_cleanup_and_saves_once(hass):
    instance = adapter(state="connected")
    instance._hass = hass
    instance._task = None
    instance._generation_published = True
    instance.schedulers = {}
    instance.runtimes = {"u1": object()}
    instance.descriptors = {"u1": {}}
    instance._describe_reports = {"u1": describe_report()}
    store = SimpleNamespace(async_save=AsyncMock())
    instance._state_store = store
    events = []

    async def delayed_save():
        try:
            await asyncio.sleep(30)
        finally:
            events.append("save_cancelled")

    async def watch():
        try:
            await asyncio.sleep(30)
        finally:
            events.append("watch_cancelled")
            await asyncio.sleep(0)

    instance._save_task = asyncio.create_task(delayed_save())
    instance._watch_task = asyncio.create_task(watch())
    await asyncio.sleep(0)

    await instance.async_stop()

    assert events[:2] == ["save_cancelled", "watch_cancelled"]
    assert instance._save_task is None
    assert instance._watch_task is None
    store.async_save.assert_awaited_once_with(instance.runtimes)


async def test_stop_rejects_save_requests_emitted_during_cleanup(hass, monkeypatch):
    from custom_components.meross_local_cloud import broker_adapter as module

    monkeypatch.setattr(module, "SAVE_DELAY", 0.0)
    instance = adapter(state="connected")
    instance._hass = hass
    instance._task = None
    instance._save_task = None
    instance._generation_published = True
    instance.runtimes = {"u1": object()}
    instance.descriptors = {"u1": {}}
    instance._describe_reports = {"u1": describe_report()}
    store = SimpleNamespace(async_save=AsyncMock())
    instance._state_store = store

    class Scheduler:
        async def async_stop(self):
            instance._schedule_state_save()
            await asyncio.sleep(0)

    instance.schedulers = {"u1": Scheduler()}
    await instance.async_stop()
    await hass.async_block_till_done()

    assert instance._save_task is None
    assert getattr(instance, "_save_pending_publication", False) is False
    store.async_save.assert_awaited_once_with(instance.runtimes)

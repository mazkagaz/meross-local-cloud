"""Startup retry behaviour when the broker is not ready after HA boot."""
import asyncio
from types import SimpleNamespace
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
    adapter._async_pre_describe = AsyncMock(return_value=[])
    adapter._async_describe_devices = AsyncMock()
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


def make_phase_adapter(hass, devices=None):
    adapter = make_adapter(hass, AsyncMock())
    adapter._async_pre_describe = AsyncMock(return_value=list(devices or []))
    adapter._async_probe = BrokerProfileAdapter._async_probe.__get__(adapter)
    adapter._async_post_describe = AsyncMock()
    adapter._sync_unsupported_issues = Mock()
    adapter._start_schedulers = Mock()
    adapter._async_sync_profile_updates = Mock()
    adapter._schedule_retry = Mock()
    adapter.descriptors = {}
    adapter.runtimes = {}
    adapter._describe_reports = {}
    adapter._describe_pending = set()
    adapter._ready_listeners = []
    adapter._generation_published = False
    adapter._rollback_in_progress = False
    adapter.revision = None
    adapter.profile_count = 0
    adapter.devices_matched = 0
    adapter.subdevices_matched = 0
    adapter.compiler = SimpleNamespace(cache_size=0)
    return adapter


async def test_phase_budgets_cover_zero_and_multiple_describe_waves(
        hass, monkeypatch):
    for devices, expected in (
            ([], [20.0, 20.0]),
            ([SimpleNamespace(uuid=f"u{index}") for index in range(5)],
             [20.0, 241.2, 20.0])):
        adapter = make_phase_adapter(hass, devices)
        budgets = []

        def recording_timeout(seconds):
            budgets.append(seconds)
            return asyncio.timeout(seconds)

        monkeypatch.setattr(module, "_phase_timeout", recording_timeout)
        await adapter.async_start()

        assert len(budgets) == len(expected)
        assert all(abs(actual - wanted) < 1e-9
                   for actual, wanted in zip(budgets, expected))
        assert 0.0 not in budgets
        assert adapter.state == "connected"
        assert adapter._generation_published is True


class FailingPhaseTimeout:
    def expired(self):
        return True

    async def __aenter__(self):
        raise TimeoutError()

    async def __aexit__(self, *args):
        return False


async def test_pre_describe_timeout_rolls_back_and_preserves_only_completed_reports(
        hass, monkeypatch):
    adapter = make_phase_adapter(hass)
    adapter.descriptors = {"old": {"name": "old"}}
    adapter.runtimes = {"old": object()}
    adapter._describe_reports = {
        "done": {"attempts": 1},
        "partial": {"attempts": 2},
    }
    adapter._describe_pending = {"partial"}
    monkeypatch.setattr(
        module, "_phase_timeout", lambda seconds: FailingPhaseTimeout())

    await adapter.async_start()

    assert adapter.state == "error"
    assert adapter.last_error == "timeout after 20s pre-describe"
    assert adapter._generation_published is False
    assert adapter.descriptors == {}
    assert adapter.runtimes == {}
    assert adapter._describe_reports == {"done": {"attempts": 1}}
    assert adapter._describe_pending == set()
    adapter._async_pre_describe.assert_not_awaited()
    adapter._schedule_retry.assert_called_once_with()
    adapter._notify_ready.assert_not_called()


async def test_post_describe_timeout_exits_before_pre_commit_effects(
        hass, monkeypatch):
    adapter = make_phase_adapter(hass)
    calls = 0

    def timeout_factory(seconds):
        nonlocal calls
        calls += 1
        return asyncio.timeout(seconds) if calls == 1 else FailingPhaseTimeout()

    monkeypatch.setattr(module, "_phase_timeout", timeout_factory)
    await adapter.async_start()

    assert calls == 2
    assert adapter.state == "error"
    assert adapter.last_error == "timeout after 20s post-describe"
    assert adapter._generation_published is False
    adapter._sync_unsupported_issues.assert_not_called()
    adapter._start_schedulers.assert_not_called()
    adapter._async_sync_profile_updates.assert_not_called()
    adapter._schedule_retry.assert_called_once_with()
    adapter._notify_ready.assert_not_called()


async def test_describe_envelope_timeout_cancels_workers_and_skips_probe(
        hass, monkeypatch):
    adapter = make_phase_adapter(hass, [SimpleNamespace(uuid="u1")])
    adapter._async_describe_devices = AsyncMock(side_effect=TimeoutError())
    adapter._async_probe = AsyncMock()
    calls = 0

    def timeout_factory(seconds):
        nonlocal calls
        calls += 1
        return asyncio.timeout(seconds) if calls == 1 else FailingPhaseTimeout()

    monkeypatch.setattr(module, "_phase_timeout", timeout_factory)

    await adapter.async_start()

    assert adapter.state == "error"
    assert adapter.last_error == "timeout after 120.6s describe"
    assert adapter._generation_abandoned is True
    assert adapter._generation_published is False
    adapter._async_probe.assert_not_awaited()
    adapter._schedule_retry.assert_called_once_with()


async def test_each_pre_commit_effect_failure_rolls_back_without_publication(
        hass, monkeypatch):
    monkeypatch.setattr(
        module, "_phase_timeout", lambda seconds: asyncio.timeout(seconds))
    for effect in (
            "_sync_unsupported_issues", "_start_schedulers",
            "_async_sync_profile_updates"):
        adapter = make_phase_adapter(hass)
        adapter.descriptors = {"old": {"name": "old"}}
        adapter.runtimes = {"old": object()}
        getattr(adapter, effect).side_effect = RuntimeError("secret detail")
        adapter._publish_post_commit = Mock()

        await adapter.async_start()

        assert adapter.state == "error"
        assert adapter.last_error == "RuntimeError"
        assert adapter._generation_published is False
        assert adapter.descriptors == {}
        assert adapter.runtimes == {}
        adapter._schedule_retry.assert_called_once_with()
        adapter._publish_post_commit.assert_not_called()
        adapter._notify_ready.assert_not_called()


async def test_scheduler_start_failure_cancels_its_task_and_rolls_back(
        hass, monkeypatch):
    monkeypatch.setattr(
        module, "_phase_timeout", lambda seconds: asyncio.timeout(seconds))
    adapter = make_phase_adapter(hass)

    class FailingScheduler:
        def __init__(self):
            self.task = None

        def start(self):
            self.task = asyncio.create_task(asyncio.sleep(30))
            raise RuntimeError("scheduler failed")

        async def async_stop(self):
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    scheduler = FailingScheduler()

    def start_scheduler():
        adapter.schedulers["u1"] = scheduler
        scheduler.start()

    adapter._start_schedulers = start_scheduler
    await adapter.async_start()

    assert scheduler.task.done()
    assert scheduler.task.cancelled()
    assert adapter.schedulers == {}
    assert adapter.state == "error"
    assert adapter._generation_published is False
    adapter._schedule_retry.assert_called_once_with()


async def test_no_suspension_between_probe_return_commit_and_task_execution(
        hass, monkeypatch):
    adapter = make_phase_adapter(hass)
    events = []
    tasks = []

    def flag():
        return getattr(adapter, "_generation_published", False)

    class RecordingTimeout:
        def __init__(self, label, seconds):
            self.label = label
            self.context = asyncio.timeout(seconds)

        async def __aenter__(self):
            events.append(("enter", self.label, flag()))
            return await self.context.__aenter__()

        async def __aexit__(self, *args):
            events.append(("exit", self.label, flag()))
            return await self.context.__aexit__(*args)

    labels = iter(("pre", "post"))
    monkeypatch.setattr(
        module, "_phase_timeout",
        lambda seconds: RecordingTimeout(next(labels), seconds))

    async def scheduled():
        events.append(("scheduler", flag()))

    def start_scheduler():
        events.append(("scheduler_start", flag()))
        tasks.append(asyncio.create_task(scheduled()))

    adapter._start_schedulers = start_scheduler
    adapter._async_sync_profile_updates = (
        BrokerProfileAdapter._async_sync_profile_updates.__get__(adapter))
    adapter.registry = None
    adapter._notification_tasks = set()

    async def notification(notifications):
        events.append(("notification", flag()))

    adapter._async_sync_notifications = notification
    real_probe = adapter._async_probe

    async def recording_probe():
        await real_probe()
        events.append(("probe_return", None, flag()))

    adapter._async_probe = recording_probe
    real_commit = adapter._commit_generation

    def recording_commit():
        events.append(("commit_before", None, flag()))
        real_commit()
        events.append(("commit_after", None, flag()))

    adapter._commit_generation = recording_commit
    await adapter.async_start()
    await asyncio.sleep(0)
    await asyncio.gather(*tasks)

    names = [event[0] for event in events]
    post_exit = next(index for index, event in enumerate(events)
                     if event[:2] == ("exit", "post"))
    probe_return = names.index("probe_return")
    commit_after = names.index("commit_after")
    assert post_exit < names.index("scheduler_start") < probe_return
    assert events[post_exit][2] is False
    assert events[probe_return][2] is False
    assert names[probe_return + 1:commit_after + 1] == [
        "commit_before", "commit_after"]
    assert events[commit_after][2] is True
    assert ("scheduler", True) in events
    assert ("notification", True) in events


async def test_post_commit_failures_are_degraded_best_effort_without_retry(hass):
    adapter = make_phase_adapter(hass)
    adapter.descriptors = {"u1": {"name": "keep"}}
    adapter.runtimes = {"u1": object()}
    adapter._notify_ready.side_effect = RuntimeError("ready secret")
    adapter._start_catalog_watch.side_effect = RuntimeError("watch secret")
    adapter._notify_changed.side_effect = RuntimeError("changed secret")

    await adapter.async_start()

    assert adapter.state == "connected"
    assert adapter._generation_published is True
    assert adapter.last_error == (
        "publication degraded after commit: ready; reload required")
    assert adapter.descriptors == {"u1": {"name": "keep"}}
    assert set(adapter.runtimes) == {"u1"}
    adapter._notify_ready.assert_called_once_with()
    adapter._start_catalog_watch.assert_called_once_with()
    adapter._notify_changed.assert_called_once_with()
    adapter._schedule_retry.assert_not_called()


async def test_publication_guards_cover_reentrancy_and_only_new_adapter_reloads(
        hass):
    adapter = make_phase_adapter(hass)
    adapter._notify_ready = BrokerProfileAdapter._notify_ready.__get__(adapter)
    adapter._schedule_retry = BrokerProfileAdapter._schedule_retry.__get__(adapter)
    calls = []

    def reenter():
        calls.append("reenter")
        adapter.start_background(hass)
        adapter._launch_start()
        adapter._schedule_retry()

    adapter.add_ready_listener(reenter)
    adapter.add_ready_listener(lambda: calls.append("second"))
    await adapter.async_start()

    assert calls == ["reenter", "second"]
    assert adapter._task is None
    assert adapter._retry_task is None
    assert adapter.state == "connected"
    await adapter.async_start()
    assert adapter.state == "connected"

    replacement = make_phase_adapter(hass)
    await replacement.async_start()
    assert replacement.state == "connected"
    assert replacement._generation_published is True


async def test_ready_listener_exception_is_contained_after_commit(hass):
    adapter = make_phase_adapter(hass)
    adapter._notify_ready = BrokerProfileAdapter._notify_ready.__get__(adapter)
    calls = []

    def broken():
        raise RuntimeError("listener secret")

    adapter.add_ready_listener(broken)
    adapter.add_ready_listener(lambda: calls.append("called"))
    await adapter.async_start()

    assert calls == ["called"]
    assert adapter.state == "connected"
    assert adapter.last_error is None
    adapter._schedule_retry.assert_not_called()


async def test_operation_timeout_is_not_misclassified_as_phase_expiration(
        hass, monkeypatch):
    monkeypatch.setattr(
        module, "_phase_timeout", lambda seconds: asyncio.timeout(seconds))
    for phase in ("pre", "describe", "post"):
        devices = [SimpleNamespace(uuid="u1")] if phase == "describe" else []
        adapter = make_phase_adapter(hass, devices)
        if phase == "pre":
            adapter._async_pre_describe = AsyncMock(
                side_effect=TimeoutError("business pre"))
        elif phase == "describe":
            adapter._async_describe_devices = AsyncMock(
                side_effect=TimeoutError("business describe"))
        else:
            adapter._async_post_describe = AsyncMock(
                side_effect=TimeoutError("business post"))

        await adapter.async_start()

        assert adapter.state == "error", phase
        assert adapter.last_error == "timeout", phase
        assert "timeout after" not in adapter.last_error, phase
        assert adapter._generation_published is False, phase
        adapter._schedule_retry.assert_called_once_with()


async def test_reprobe_during_rollback_cannot_commit_or_be_erased(hass):
    adapter = make_phase_adapter(hass)
    adapter._async_pre_describe = AsyncMock(
        side_effect=RuntimeError("first failure"))
    cleanup_started = asyncio.Event()
    release_cleanup = asyncio.Event()
    real_cleanup = adapter._async_cleanup_resources

    async def blocking_cleanup():
        cleanup_started.set()
        await release_cleanup.wait()
        await real_cleanup()

    adapter._async_cleanup_resources = blocking_cleanup
    first = asyncio.create_task(adapter.async_start())
    await cleanup_started.wait()

    assert adapter.state == "error"
    assert adapter._generation_abandoned is True
    assert adapter._rollback_in_progress is True

    adapter._async_pre_describe = AsyncMock(return_value=[])
    adapter.descriptors = {"new": {"name": "must survive refused reprobe"}}
    second = asyncio.create_task(adapter.async_start())
    await second

    assert adapter._generation_published is False
    assert adapter.descriptors == {
        "new": {"name": "must survive refused reprobe"}}
    adapter._notify_ready.assert_not_called()

    release_cleanup.set()
    await first

    assert adapter._rollback_in_progress is False
    assert adapter._generation_published is False
    assert adapter.state == "error"
    assert adapter.descriptors == {}
    assert adapter.runtimes == {}
    adapter._schedule_retry.assert_called_once_with()
    adapter._notify_ready.assert_not_called()


async def test_save_replay_failure_does_not_suppress_ready_publication(hass):
    adapter = make_phase_adapter(hass)
    adapter.state = "connected"
    adapter._generation_published = True
    adapter._save_pending_publication = True
    adapter._schedule_state_save = Mock(
        side_effect=RuntimeError("save secret"))

    adapter._publish_post_commit()

    assert adapter.last_error == (
        "publication degraded after commit: ready; reload required")
    adapter._notify_ready.assert_called_once_with()
    adapter._start_catalog_watch.assert_called_once_with()
    adapter._notify_changed.assert_called_once_with()


async def test_concurrent_async_start_cannot_probe_rollback_or_destroy_resources(hass):
    adapter = make_phase_adapter(hass)
    transport = SimpleNamespace(async_stop=AsyncMock())
    adapter._transport = transport
    probe_ready = asyncio.Event()
    release_probe = asyncio.Event()
    real_probe = adapter._async_probe
    pre_calls = 0

    async def pre_describe():
        nonlocal pre_calls
        pre_calls += 1
        if pre_calls > 1:
            raise RuntimeError("concurrent probe must not run")
        return []

    async def blocking_probe():
        await real_probe()
        probe_ready.set()
        await release_probe.wait()

    adapter._async_pre_describe = pre_describe
    adapter._async_probe = blocking_probe
    first = asyncio.create_task(adapter.async_start())
    await probe_ready.wait()

    try:
        assert adapter._start_in_progress is True
        second = asyncio.create_task(adapter.async_start())
        await second

        assert pre_calls == 1
        assert adapter._generation_published is False
        assert adapter._rollback_in_progress is False
        assert adapter.state == "starting"
        transport.async_stop.assert_not_awaited()
    finally:
        release_probe.set()
        await first

    assert adapter._start_in_progress is False
    assert adapter._generation_published is True
    assert adapter.state == "connected"
    assert adapter._transport is transport
    transport.async_stop.assert_not_awaited()


async def test_each_post_commit_step_has_its_stable_degraded_category(hass):
    for step, attribute in (
            ("ready", "_notify_ready"),
            ("catalog_watch", "_start_catalog_watch"),
            ("changed", "_notify_changed")):
        adapter = make_phase_adapter(hass)
        getattr(adapter, attribute).side_effect = RuntimeError(f"{step} secret")

        await adapter.async_start()

        assert adapter.state == "connected", step
        assert adapter._generation_published is True, step
        assert adapter.last_error == (
            f"publication degraded after commit: {step}; reload required"), step
        adapter._schedule_retry.assert_not_called()


async def test_stop_cancels_direct_active_start_before_rollback(hass):
    adapter = make_phase_adapter(hass)
    adapter._task = None
    post_started = asyncio.Event()

    async def blocked_post():
        post_started.set()
        await asyncio.Event().wait()

    adapter._async_post_describe = blocked_post
    first = asyncio.create_task(adapter.async_start())
    await post_started.wait()
    assert adapter._active_start_task is first

    await adapter.async_stop()

    assert first.done()
    assert first.cancelled()
    assert adapter._active_start_task is None
    assert adapter._start_in_progress is False
    assert adapter._generation_published is False
    assert adapter.state == "stopped"
    adapter._sync_unsupported_issues.assert_not_called()
    adapter._start_schedulers.assert_not_called()
    adapter._async_sync_profile_updates.assert_not_called()


async def test_swallowed_cancellation_still_blocks_precommit_effects_and_commit(hass):
    adapter = make_phase_adapter(hass)
    adapter._task = None
    post_started = asyncio.Event()

    async def swallow_cancellation():
        post_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return

    adapter._async_post_describe = swallow_cancellation
    first = asyncio.create_task(adapter.async_start())
    await post_started.wait()

    await adapter.async_stop()
    await first

    assert first.done()
    assert adapter._active_start_task is None
    assert adapter._start_in_progress is False
    assert adapter._generation_published is False
    assert adapter.state == "stopped"
    adapter._sync_unsupported_issues.assert_not_called()
    adapter._start_schedulers.assert_not_called()
    adapter._async_sync_profile_updates.assert_not_called()
    adapter._notify_ready.assert_not_called()

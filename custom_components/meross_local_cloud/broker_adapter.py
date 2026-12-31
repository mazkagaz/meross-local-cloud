"""D1 broker adapter: profiles, MQTT transport and device descriptors."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
from collections.abc import Mapping
from typing import Any, Dict, Optional

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .broker_devices import async_list_devices
from .broker_http import BrokerHttpClient, BrokerHttpError
from .broker_profiles import (
    async_fetch_catalog,
    async_fetch_public_key,
    async_fetch_revision,
    verify_catalog,
)
from .broker_transport import BrokerMqttTransport
from .clock_diagnostics import ClockTracker, parse_header_timestamp
from .runtime_store import (
    SAVE_DELAY,
    RuntimeStateStore,
    restore_runtimes,
)
from .common import (
    DOMAIN,
    MISSING_TRACKER,
    PROFILE_CATALOG_SIGNAL,
    SHUTTER_CONFIG_CACHE,
    device_internal_id,
    get_device_by_identifier,
)
from .profiles import (
    ENGINE_VERSION,
    CompiledProfile,
    DeviceRuntime,
    MatchContext,
    ProfileCompiler,
    ProfileMeta,
    ProfileRegistry,
    SubDeviceTemplate,
    expand_channel_entities,
    match_candidates,
    match_profile,
)
from .scheduler import DeviceScheduler
from .startup_digest import apply_startup_digest

_LOGGER = logging.getLogger(__name__)

_PRE_DESCRIBE_BUDGET = 20.0
_POST_DESCRIBE_BUDGET = 20.0
_DESCRIBE_ATTEMPT_TIMEOUTS = (15.0, 30.0, 30.0, 30.0)
_DESCRIBE_BACKOFF_DELAYS = (1.0, 3.0, 9.0)
_DESCRIBE_MAX_WORKERS = 4
_DESCRIBE_MAX_DEVICE_SECONDS = 120.6
_DESCRIBE_JITTER_MIN = 0.8
_DESCRIBE_JITTER_MAX = 1.2
_MAX_COMPILE_ERRORS = 20
CATALOG_CHECK_INTERVAL = 60.0
RECONNECT_REFRESH_DELAYS = (0.0, 5.0, 15.0, 30.0)
STARTUP_RETRY_DELAYS = (5.0, 15.0, 30.0, 60.0, 120.0)


def _startup_retry_delay(attempt: int) -> float:
    return STARTUP_RETRY_DELAYS[min(attempt, len(STARTUP_RETRY_DELAYS) - 1)]


def _phase_timeout(seconds: float):
    """Return the timeout context, injectable for deterministic tests."""
    return asyncio.timeout(seconds)


def _phase_timeout_expired(context) -> bool:
    """Distinguish deadline expiration from an operation-raised TimeoutError."""
    expired = getattr(context, "expired", None)
    return bool(expired is not None and expired())


async def _describe_sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


def _describe_random() -> float:
    return random.random()


def _describe_monotonic() -> float:
    return time.monotonic()


def _is_timeout_error(err: BaseException) -> bool:
    """Follow explicit causes only, with a cycle guard."""
    seen: set[int] = set()
    current: Optional[BaseException] = err
    while current is not None and id(current) not in seen:
        if isinstance(current, TimeoutError):
            return True
        seen.add(id(current))
        current = getattr(current, "__cause__", None)
    return False


def _describe_budget(device_count: int) -> float:
    if device_count <= 0:
        return 0.0
    workers = max(1, _DESCRIBE_MAX_WORKERS)
    waves = (device_count + workers - 1) // workers
    return waves * _DESCRIBE_MAX_DEVICE_SECONDS


def _start_error_category(err: BaseException) -> str:
    """Return a stable category without exporting exception text."""
    if _is_timeout_error(err):
        return "timeout"
    if isinstance(err, BrokerHttpError):
        if err.status is not None:
            return f"broker HTTP {err.status}"
        return "broker HTTP error"
    if isinstance(err, ValueError):
        text = str(err)
        if "not signed" in text:
            return "profile catalog is not signed"
        if "signature" in text:
            return "invalid profile catalog signature"
        return "invalid profile data"
    return type(err).__name__ or "probe error"


class _PhaseTimeout(Exception):
    """A phase envelope expiration, distinct from a device attempt timeout."""

    def __init__(self, phase: str, budget: float) -> None:
        self.phase = phase
        self.budget = float(budget)
        super().__init__(phase)

    @property
    def category(self) -> str:
        return f"timeout after {self.budget:g}s {self.phase}"


class _ReprobeRejected(Exception):
    """Private startup continuation refused after commit or interruption."""


def unsupported_device_issue(device_uuid: str) -> str:
    return f"unsupported_device_{device_uuid}"


_ABILITY_MISSING = object()


def _describe_report(
        abilities_state: str, source: Optional[str], attempts: int,
        latency_ms: int, error_category: Optional[str]) -> Dict[str, Any]:
    """Build the stable, JSON-safe describe report for diagnostics."""
    return {
        "abilities_state": abilities_state,
        "source": source,
        "attempts": attempts,
        "latency_ms": latency_ms,
        "error_category": error_category,
    }


def _classify_descriptor(
        descriptor, attempts: int, latency_ms: int) -> Dict[str, Any]:
    """Classify abilities without changing the descriptor or raising."""
    try:
        payload = getattr(descriptor, "payload", None)
        if isinstance(payload, Mapping):
            ability = payload.get("ability", _ABILITY_MISSING)
        else:
            # Historical mocks may only expose the computed attribute.
            ability = getattr(descriptor, "ability", _ABILITY_MISSING)
        if ability is _ABILITY_MISSING:
            return _describe_report(
                "abilities_failed", None, attempts, latency_ms,
                "ability_missing")
        if not isinstance(ability, Mapping):
            return _describe_report(
                "abilities_failed", None, attempts, latency_ms,
                "ability_invalid")
        if ability:
            return _describe_report(
                "abilities_ok", "ability", attempts, latency_ms, None)
        return _describe_report(
            "abilities_empty", "ability", attempts, latency_ms, None)
    except Exception:  # noqa: BLE001 - diagnostics must not abort the probe
        return _describe_report(
            "abilities_failed", None, attempts, latency_ms, "ability_invalid")


def _descriptor_channels(descriptor) -> list[int]:
    channels = getattr(descriptor, "channels", ()) or ()
    return sorted({
        channel for channel in channels
        if isinstance(channel, int) and not isinstance(channel, bool)
        and channel >= 0})


def _subdevice_descriptors(descriptor) -> list[Dict[str, Any]]:
    if not descriptor.is_hub:
        return []
    try:
        return [
            {"id": subdevice.id, "type": subdevice.type,
             "subType": subdevice.subType}
            for subdevice in descriptor.subdevices
        ]
    except Exception as err:  # noqa: BLE001 - a bad digest must not abort
        _LOGGER.debug("Unable to read hub subdevices: %s", err)
        return []


class BrokerProfileAdapter:
    """Opt-in probe of the profile backend.

    It validates the profile catalog and builds descriptors over the broker
    MQTT transport. It never creates or changes business entities and it runs
    after the platforms are mounted, so a slow broker cannot delay setup.
    """

    def __init__(self, hass: HomeAssistant, coordinator) -> None:
        self._hass = hass
        self._coordinator = coordinator
        self._transport: Optional[BrokerMqttTransport] = None
        self._http: Optional[BrokerHttpClient] = None
        self._task: Optional[asyncio.Task] = None
        self._watch_task: Optional[asyncio.Task] = None
        self._entry_id = getattr(coordinator, "config_entry_id", None)
        self.state = "idle"
        self._generation_published = False
        self._generation_abandoned = False
        self._rollback_in_progress = False
        self._start_in_progress = False
        self._active_start_task: Optional[asyncio.Task] = None
        self.revision: Optional[str] = None
        self.catalog_version: Optional[str] = None
        self.signature_status = "unknown"
        self.public_key_fingerprint: Optional[str] = None
        self.registry: Optional[ProfileRegistry] = None
        self.profile_count = 0
        self.descriptors: Dict[str, Dict[str, Any]] = {}
        self._describe_reports: Dict[str, Dict[str, Any]] = {}
        self._describe_pending: set[str] = set()
        self._describe_worker_tasks: set[asyncio.Task] = set()
        self._notification_tasks: set[asyncio.Task] = set()
        self._last_firmware: Dict[str, Optional[str]] = {}
        self._last_abilities: Dict[str, Tuple[str, ...]] = {}
        self.last_error: Optional[str] = None
        self.compiler = ProfileCompiler()
        self.devices_matched = 0
        self.devices_unmatched = 0
        self.subdevices_matched = 0
        self.subdevices_unmatched = 0
        self.match_ambiguities = 0
        self.compile_errors: list[str] = []
        self.runtimes: Dict[str, DeviceRuntime] = {}
        self.schedulers: Dict[str, DeviceScheduler] = {}
        self.device_online: Dict[str, bool] = {}
        self._unmatched: Dict[str, Dict[str, Any]] = {}
        self._undescribed: set[str] = set()
        self._startup_digests: Dict[str, Any] = {}
        self._ready_listeners: list = []
        self._listeners: list = []
        self._entity_listeners: list = []
        self._ever_connected = False
        self._transport_lost = False
        self._reconnect_task: Optional[asyncio.Task] = None
        self._retry_task: Optional[asyncio.Task] = None
        self._retry_attempt = 0
        self._stopping = False
        self._state_store = None
        self._save_task: Optional[asyncio.Task] = None
        self._save_pending_publication = False
        self._restored_runtime_entities = 0
        self.entities_only = False
        self.clock_tracker = ClockTracker()

    def add_listener(self, callback):
        """Notify callback when the adapter or a device availability changes."""
        self._listeners.append(callback)

        def remove() -> None:
            if callback in self._listeners:
                self._listeners.remove(callback)

        return remove

    def add_entity_listener(self, callback):
        """Register a callback invoked after a runtime discovery."""
        self._entity_listeners.append(callback)

        def remove() -> None:
            if callback in self._entity_listeners:
                self._entity_listeners.remove(callback)

        return remove

    def _notify_entity_refresh(self) -> None:
        for callback in list(self._entity_listeners):
            try:
                callback()
            except Exception:  # noqa: BLE001 - entity refresh is best effort
                _LOGGER.debug("Entity refresh listener failed", exc_info=True)

    def _notify_changed(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:  # noqa: BLE001 - entity refresh must not fail
                _LOGGER.debug("Adapter listener failed", exc_info=True)

    def async_update_devices(self, devices) -> None:
        """Refresh per-device availability from a successful devList poll."""
        changed = False
        for device in devices:
            online = bool(getattr(device, "online", False))
            if self.device_online.get(device.uuid) != online:
                self.device_online[device.uuid] = online
                changed = True
        if changed:
            self._notify_changed()

    def device_available(self, device_uuid: str) -> bool:
        if self.state != "connected":
            return False
        if (self._transport is not None
                and hasattr(self._transport, "connected")
                and not self._transport.connected):
            return False
        return self.device_online.get(device_uuid, True)

    def _on_transport_state(self, connected: bool) -> None:
        if not connected:
            if self._ever_connected:
                self._transport_lost = True
            self._notify_changed()
            return
        if not self._ever_connected:
            self._ever_connected = True
            self._notify_changed()
            return
        if self._transport_lost:
            self._transport_lost = False
            self._hass.loop.call_soon_threadsafe(
                self._start_reconnect_burst)
        self._notify_changed()

    def _start_reconnect_burst(self) -> None:
        if self.state != "connected":
            return
        if self._reconnect_task is not None and not self._reconnect_task.done():
            return
        create = getattr(
            self._hass, "async_create_background_task", None)
        if create is not None:
            task = create(
                self._async_reconnect_burst(),
                name="meross_local_cloud_reconnect_refresh")
        else:
            task = self._hass.async_create_task(
                self._async_reconnect_burst())
        self._reconnect_task = task
        if task.done():
            self._reconnect_task = None

    async def _async_reconnect_burst(self) -> None:
        """Re-sync devList, the P3 cache and schedulers after a reconnect."""
        _LOGGER.info(
            "Broker MQTT reconnected; refreshing devices and schedulers")
        try:
            for delay in RECONNECT_REFRESH_DELAYS:
                if delay:
                    await asyncio.sleep(delay)
                if self.state != "connected":
                    return
                try:
                    coordinator = self._coordinator
                    refresh = getattr(
                        coordinator, "async_request_refresh", None)
                    if refresh is not None:
                        await refresh()
                    cache = (self._hass.data.get(DOMAIN) or {}).get(
                        SHUTTER_CONFIG_CACHE)
                    if cache is not None:
                        cache.invalidate()
                    for scheduler in self.schedulers.values():
                        scheduler.request_refresh()
                except asyncio.CancelledError:
                    raise
                except Exception as err:  # noqa: BLE001 - retry next delay
                    _LOGGER.debug(
                        "Reconnect refresh failed: %s", err)
        finally:
            self._reconnect_task = None

    def unknown_devices(self, devices) -> set[str]:
        """UUIDs reported by devList that this adapter has not described."""
        return {
            device.uuid for device in devices
            if device.uuid not in self.descriptors
            and device.uuid not in self._undescribed
        }

    def add_ready_listener(self, callback) -> None:
        """Call callback once matching is done (or immediately if already)."""
        if self.state == "connected":
            callback()
            return
        self._ready_listeners.append(callback)

    def _notify_ready(self) -> None:
        listeners, self._ready_listeners = self._ready_listeners, []
        for callback in listeners:
            try:
                callback()
            except Exception:  # noqa: BLE001 - entity platforms must not fail
                _LOGGER.exception("Profile entity listener failed")

    def _reject_reprobe(self) -> bool:
        if getattr(self, "_rollback_in_progress", False):
            _LOGGER.warning(
                "Broker profile backend generation rollback in progress; "
                "startup call refused")
            return True
        if not getattr(self, "_generation_published", False):
            return False
        _LOGGER.warning(
            "Broker profile backend generation already published; "
            "reload the config entry")
        return True

    def _reject_concurrent_start(self) -> bool:
        if not getattr(self, "_start_in_progress", False):
            return False
        _LOGGER.warning(
            "Broker profile backend startup already in progress; call refused")
        return True

    def _reject_interrupted_start(self) -> bool:
        """Reject continuation of an in-flight start after stop/rollback."""
        if (getattr(self, "_stopping", False)
                or getattr(self, "_generation_abandoned", False)):
            _LOGGER.warning(
                "Broker profile backend startup interrupted; continuation refused")
            return True
        return self._reject_reprobe()

    def start_background(self, hass: HomeAssistant) -> None:
        if self._reject_reprobe() or self._reject_concurrent_start():
            return
        if self._stopping:
            return
        if self._retry_task is not None and not self._retry_task.done():
            return
        if self._task is None or self._task.done():
            self._retry_attempt = 0
            self._launch_start()

    def _launch_start(self) -> None:
        if self._reject_reprobe() or self._reject_concurrent_start():
            return
        if self._stopping:
            return
        if self._task is not None and not self._task.done():
            return
        self._task = self._hass.async_create_task(self.async_start())

    def _schedule_retry(self) -> None:
        """Retry a failed startup probe with a bounded backoff."""
        if self._reject_reprobe():
            return
        if self._stopping or self.state != "error":
            return
        if self._retry_task is not None and not self._retry_task.done():
            return
        delay = _startup_retry_delay(self._retry_attempt)
        self._retry_attempt += 1
        _LOGGER.info(
            "Broker profile backend not ready; retrying in %.0f s", delay)

        create = getattr(self._hass, "async_create_task", None)
        if create is None:
            return

        async def _retry() -> None:
            try:
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                raise
            if self._reject_reprobe():
                return
            self._retry_task = None
            if not self._stopping and self.state == "error":
                self._launch_start()

        self._retry_task = create(_retry())

    async def async_start(self) -> None:
        if self._reject_reprobe() or self._reject_concurrent_start():
            return
        if self._stopping:
            return
        # Taken without an intervening await: only one public startup cycle may
        # probe, roll back or commit a generation on this adapter at a time.
        self._active_start_task = asyncio.current_task()
        self._start_in_progress = True
        self.state = "starting"
        self.last_error = None
        self._generation_abandoned = False
        try:
            pre_timeout = _phase_timeout(_PRE_DESCRIBE_BUDGET)
            try:
                async with pre_timeout:
                    devices = await self._async_pre_describe()
            except TimeoutError as err:
                if not _phase_timeout_expired(pre_timeout):
                    raise
                raise _PhaseTimeout(
                    "pre-describe", _PRE_DESCRIBE_BUDGET) from err

            if self._reject_interrupted_start():
                raise _ReprobeRejected
            if devices:
                budget = _describe_budget(len(devices))
                describe_timeout = _phase_timeout(budget)
                try:
                    async with describe_timeout:
                        await self._async_describe_devices(devices)
                except TimeoutError as err:
                    if not _phase_timeout_expired(describe_timeout):
                        raise
                    self._generation_abandoned = True
                    await self._cancel_describe_workers()
                    raise _PhaseTimeout("describe", budget) from err

            # _async_probe() closes its post-describe timeout before the
            # pre-commit effects. Its return is therefore followed directly
            # by the commit, with no residual context exit or other await.
            await self._async_probe()
            self._commit_generation()
            self._publish_post_commit()
        except _ReprobeRejected:
            return
        except asyncio.CancelledError:
            self._generation_abandoned = True
            reports = getattr(self, "_describe_reports", None)
            if reports is not None:
                reports.clear()
            self._describe_pending = set()
            self._save_pending_publication = False
            if getattr(self, "_generation_published", False):
                await self._async_cleanup_resources()
            else:
                await self._async_rollback_generation(external_stop=True)
            self.state = "stopped"
            self._notify_changed()
            raise
        except _PhaseTimeout as err:
            await self._async_handle_start_failure(err.category, err)
        except Exception as err:  # noqa: BLE001 - setup must not break HA
            await self._async_handle_start_failure(
                _start_error_category(err), err)
        finally:
            self._start_in_progress = False
            if (getattr(self, "_active_start_task", None)
                    is asyncio.current_task()):
                self._active_start_task = None

    async def _async_handle_start_failure(
            self, category: str, err: BaseException) -> None:
        if getattr(self, "_generation_published", False):
            self._record_publication_error("changed", err)
            return
        await self._async_rollback_generation(external_stop=False)
        # Assign only after reset so rollback cannot erase the context.
        self.last_error = category
        self.state = "error"
        _LOGGER.warning(
            "Broker profile backend unavailable: %s (%s)",
            category, type(err).__name__)
        self._schedule_retry()
        self._notify_changed()

    async def _async_cleanup_failed_probe(self) -> None:
        transport, self._transport = self._transport, None
        if transport is not None:
            with contextlib.suppress(Exception):
                await transport.async_stop()

    async def _async_pre_describe(self):
        """Build the transport and return first-occurrence unique devices."""
        if self._reject_interrupted_start():
            raise _ReprobeRejected
        self._generation_abandoned = False
        self._describe_reports = {}
        self._describe_pending = set()
        mqtt_host, mqtt_port = self._coordinator.mqtt_address
        await self._async_cleanup_failed_probe()
        await self._async_fetch_profiles()
        self._undescribed.clear()
        self._startup_digests.clear()
        self._transport = BrokerMqttTransport(
            mqtt_host,
            mqtt_port,
            self._coordinator.credentials.user_id,
            self._coordinator.credentials.key,
            self._coordinator.mqtt_ssl_context,
            self._hass.loop,
            message_listener=self._dispatch_message,
            state_listener=self._on_transport_state,
            message_observer=self._observe_clock_message,
        )
        await self._transport.async_connect()
        if self._http is None:
            raise RuntimeError("Broker HTTP client is not ready")
        devices = await async_list_devices(self._http)
        unique_devices = []
        seen: set[str] = set()
        for device in devices:
            device_uuid = device.uuid
            if device_uuid in seen:
                continue
            seen.add(device_uuid)
            unique_devices.append(device)
        self.async_update_devices(unique_devices)
        return unique_devices

    async def _cancel_task(self, task) -> None:
        if task is None or task is asyncio.current_task():
            return
        if not task.done():
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task

    async def _cancel_describe_workers(self) -> None:
        tasks = list(getattr(self, "_describe_worker_tasks", ()))
        for task in tasks:
            if task is not asyncio.current_task() and not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._describe_worker_tasks = set()

    async def _async_cleanup_resources(self) -> None:
        """Stop owned resources without persisting or clearing runtimes."""
        await self._cancel_describe_workers()
        for attribute in (
                "_save_task", "_watch_task", "_reconnect_task", "_retry_task"):
            task = getattr(self, attribute, None)
            await self._cancel_task(task)
            setattr(self, attribute, None)
        for task in list(getattr(self, "_notification_tasks", ())):
            await self._cancel_task(task)
        self._notification_tasks = set()
        for scheduler in list(getattr(self, "schedulers", {}).values()):
            with contextlib.suppress(Exception):
                await scheduler.async_stop()
        self.schedulers = {}
        transport, self._transport = getattr(self, "_transport", None), None
        if transport is not None:
            with contextlib.suppress(Exception):
                await transport.async_stop()
        self._http = None

    async def _async_rollback_generation(self, *, external_stop: bool) -> None:
        """Rollback adapter memory; never roll back a committed generation."""
        if getattr(self, "_generation_published", False):
            raise RuntimeError("rollback forbidden after generation commit")
        self._rollback_in_progress = True
        try:
            # Publish the terminal transition before the first suspension so
            # observers never see a rolling-back generation as still starting.
            self._generation_abandoned = True
            self.state = "stopped" if external_stop else "error"
            await self._async_cleanup_resources()
            # No public entry can commit while the rollback guard is set. Keep
            # this second check as a hard barrier against clearing a generation
            # committed through an unexpected reentrant path during cleanup.
            if getattr(self, "_generation_published", False):
                self._generation_abandoned = False
                raise RuntimeError("rollback forbidden after generation commit")

            pending = set(getattr(self, "_describe_pending", ()))
            reports = getattr(self, "_describe_reports", None)
            if reports is not None:
                if external_stop:
                    reports.clear()
                else:
                    # Completed reports remain last-attempt observations. Any
                    # partial entry belonging to an interrupted worker is removed.
                    for device_uuid in pending:
                        reports.pop(device_uuid, None)
            self._describe_pending = set()
            self._save_pending_publication = False

            self.descriptors = {}
            self.runtimes = {}
            self.schedulers = {}
            self._unmatched = {}
            self._startup_digests = {}
            self._undescribed = set()
            self._last_firmware = {}
            self._last_abilities = {}
            self.device_online = {}
            self.clock_tracker = ClockTracker()
            self._ever_connected = False
            self._transport_lost = False
            self.devices_matched = 0
            self.devices_unmatched = 0
            self.subdevices_matched = 0
            self.subdevices_unmatched = 0
            self.match_ambiguities = 0
            self._restored_runtime_entities = 0
            self.compile_errors = []
            self.registry = None
            self.revision = None
            self.catalog_version = None
            self.profile_count = 0
            self.signature_status = "unknown"
            self.public_key_fingerprint = None
            self.compiler = ProfileCompiler(
                modules=getattr(getattr(self, "compiler", None), "modules", None))
            self.last_error = None
            self._generation_published = False
            self._stopping = external_stop
            self.state = "stopped" if external_stop else "error"
        finally:
            self._rollback_in_progress = False

    async def _async_describe_backoff(self, attempt_index: int) -> None:
        nominal = _DESCRIBE_BACKOFF_DELAYS[attempt_index]
        random_value = _describe_random()
        delay = nominal * (
            _DESCRIBE_JITTER_MIN
            + (_DESCRIBE_JITTER_MAX - _DESCRIBE_JITTER_MIN) * random_value)
        await _describe_sleep(delay)

    def _describe_latency_ms(self, started: float) -> int:
        return max(0, int((_describe_monotonic() - started) * 1000))

    async def _async_describe_device(self, device) -> None:
        device_uuid = device.uuid
        self._describe_pending.add(device_uuid)
        started = _describe_monotonic()
        attempts = 0
        last_category = "describe_error"
        completed = False
        try:
            for attempt_index, attempt_timeout in enumerate(
                    _DESCRIBE_ATTEMPT_TIMEOUTS):
                attempts += 1
                try:
                    async with _phase_timeout(attempt_timeout):
                        descriptor = await self._transport.async_describe(
                            device_uuid, timeout=attempt_timeout)
                except asyncio.CancelledError:
                    raise
                except Exception as err:  # noqa: BLE001 - isolate device
                    last_category = (
                        "timeout" if _is_timeout_error(err)
                        else "describe_error")
                    retryable = _is_timeout_error(err)
                    if (not retryable
                            or attempt_index + 1 >= len(
                                _DESCRIBE_ATTEMPT_TIMEOUTS)):
                        self._describe_reports[device_uuid] = _describe_report(
                            "abilities_failed", None, attempts,
                            self._describe_latency_ms(started), last_category)
                        self._undescribed.add(device_uuid)
                        _LOGGER.warning(
                            "Unable to describe device %s over MQTT: %s",
                            device_uuid, last_category)
                        completed = True
                        return
                    await self._async_describe_backoff(attempt_index)
                    continue

                report = None
                ability_sort_failed = False

                def sorted_abilities():
                    nonlocal ability_sort_failed
                    try:
                        return sorted(descriptor.ability)
                    except Exception:
                        ability_sort_failed = True
                        raise

                try:
                    report = _classify_descriptor(
                        descriptor, attempts,
                        self._describe_latency_ms(started))
                    descriptor_data = {
                        "name": getattr(
                            device, "dev_name", device_uuid),
                        "type": descriptor.type,
                        "subType": descriptor.subType,
                        "firmware": descriptor.fw_version,
                        "hardware": getattr(device, "hardware", None),
                        "abilities": sorted_abilities(),
                        "mac": descriptor.macAddress,
                        "is_hub": descriptor.is_hub,
                        "channels": _descriptor_channels(descriptor),
                        "subdevices": _subdevice_descriptors(descriptor),
                    }
                    digest = getattr(descriptor, "digest", None)
                except asyncio.CancelledError:
                    raise
                except Exception as err:  # noqa: BLE001 - isolate device
                    self.descriptors.pop(device_uuid, None)
                    error_category = "describe_error"
                    if ability_sort_failed and report is not None:
                        classified_category = report.get("error_category")
                        if classified_category in (
                                "ability_missing", "ability_invalid"):
                            error_category = classified_category
                    # Only ability sorting preserves its D6 classification.
                    # Latency is best-effort in this error path: an unknown or
                    # failed clock read must not prevent report isolation.
                    latency_ms = 0
                    if report is not None:
                        try:
                            latency_ms = self._describe_latency_ms(started)
                        except Exception:
                            latency_ms = 0
                    self._describe_reports[device_uuid] = _describe_report(
                        "abilities_failed", None, attempts,
                        latency_ms, error_category)
                    self._undescribed.add(device_uuid)
                    _LOGGER.warning(
                        "Unable to read descriptor for %s: %s",
                        device_uuid, type(err).__name__)
                    completed = True
                    return

                self._describe_reports[device_uuid] = report
                self.descriptors[device_uuid] = descriptor_data
                if digest:
                    self._startup_digests[device_uuid] = digest
                completed = True
                return
        finally:
            # Cancelled workers stay pending so global rollback can remove
            # any partial entry. Completed workers never leave stale state.
            if completed:
                self._describe_pending.discard(device_uuid)

    async def _async_describe_devices(self, devices) -> None:
        if not devices:
            return
        queue: asyncio.Queue = asyncio.Queue()
        for device in devices:
            queue.put_nowait(device)

        async def worker() -> None:
            while True:
                try:
                    device = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                try:
                    await self._async_describe_device(device)
                finally:
                    queue.task_done()

        worker_count = min(_DESCRIBE_MAX_WORKERS, len(devices))
        workers = [
            asyncio.get_running_loop().create_task(worker())
            for _ in range(worker_count)
        ]
        self._describe_worker_tasks = set(workers)
        try:
            await asyncio.gather(*workers)
        finally:
            for task in workers:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            self._describe_worker_tasks = set()

    async def _async_post_describe(self) -> None:
        self._match_profiles()
        for scheduler in list(self.schedulers.values()):
            await scheduler.async_stop()
        self.schedulers.clear()
        await self._async_restore_state()
        self._apply_startup_digests()

    async def _async_probe(self) -> None:
        """Run the bounded post phase, then pre-commit external effects."""
        if self._reject_interrupted_start():
            raise _ReprobeRejected
        post_timeout = _phase_timeout(_POST_DESCRIBE_BUDGET)
        try:
            async with post_timeout:
                await self._async_post_describe()
        except TimeoutError as err:
            if not _phase_timeout_expired(post_timeout):
                raise
            raise _PhaseTimeout(
                "post-describe", _POST_DESCRIBE_BUDGET) from err
        if self._reject_interrupted_start():
            raise _ReprobeRejected
        # The post timeout has already exited. These three calls remain
        # pre-commit and outside the measured envelopes. The caller commits
        # immediately after this coroutine returns, without any await or
        # residual context exit between that return and the commit.
        self._sync_unsupported_issues()
        self._start_schedulers()
        self._async_sync_profile_updates()
        if self.descriptors:
            _LOGGER.info(
                "Broker profile backend: revision %s, %d profile(s), "
                "%d device(s) described, %d matched (%d compiled), "
                "%d subdevice(s) matched",
                (self.revision or "unknown")[:16], self.profile_count,
                len(self.descriptors), self.devices_matched,
                self.compiler.cache_size, self.subdevices_matched)

    def _commit_generation(self) -> None:
        """Commit synchronously before any callback can reenter startup."""
        if self._reject_interrupted_start():
            raise _ReprobeRejected
        self._generation_published = True
        self.state = "connected"
        self.last_error = None
        self._retry_attempt = 0

    def _replay_pending_state_save(self) -> None:
        if not getattr(self, "_save_pending_publication", False):
            return
        # Clear before scheduling: reentrant or repeated notifications must
        # not replay the same pre-commit request twice.
        self._save_pending_publication = False
        self._schedule_state_save()

    def _record_publication_error(self, step: str, err: BaseException) -> None:
        category = (
            f"publication degraded after commit: {step}; reload required")
        if getattr(self, "last_error", None) is None:
            self.last_error = category
        _LOGGER.warning(
            "Broker profile backend %s (%s)", category, type(err).__name__)

    def _publish_post_commit(self) -> None:
        """Run each post-commit step best-effort, without any await."""
        def ready() -> None:
            try:
                self._replay_pending_state_save()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - save is best effort
                # A persistence failure must not suppress entity publication.
                self._record_publication_error("ready", err)
            self._notify_ready()

        for step, callback in (
                ("ready", ready),
                ("catalog_watch", self._start_catalog_watch),
                ("changed", self._notify_changed)):
            try:
                callback()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - publication best effort
                if step == "catalog_watch":
                    task = getattr(self, "_watch_task", None)
                    if task is not None and not task.done():
                        task.cancel()
                    self._watch_task = None
                self._record_publication_error(step, err)

    def _match_profiles(self) -> None:
        """Match descriptors and compile profiles lazily. No entities, no IO."""
        if self.registry is None:
            return
        for device_uuid, descriptor in self.descriptors.items():
            context = MatchContext(
                type=descriptor["type"],
                sub_type=descriptor["subType"],
                mac=descriptor["mac"],
                abilities=frozenset(descriptor["abilities"]),
                is_hub=bool(descriptor["is_hub"]),
            )
            result = match_profile(self.registry, context)
            if result.ambiguous:
                self.match_ambiguities += 1
            if result.profile is None:
                self.devices_unmatched += 1
                self._unmatched[device_uuid] = {
                    "name": descriptor.get("name") or device_uuid,
                    "type": descriptor.get("type") or "unknown",
                    "uuid": device_uuid,
                }
                continue
            self.devices_matched += 1
            abilities = tuple(sorted(descriptor["abilities"]))
            firmware = descriptor.get("firmware")
            if not hasattr(self, "_last_firmware"):
                self._last_firmware = {}
            if not hasattr(self, "_last_abilities"):
                self._last_abilities = {}
            last_firmware = self._last_firmware.get(device_uuid)
            last_abilities = self._last_abilities.get(device_uuid)
            compile_firmware = firmware
            if (firmware is None and last_firmware is not None
                    and abilities == last_abilities):
                compile_firmware = last_firmware
            self._last_firmware[device_uuid] = firmware
            self._last_abilities[device_uuid] = abilities
            compiled = expand_channel_entities(
                self.compiler.compile(
                    result.profile, descriptor["abilities"], compile_firmware),
                descriptor.get("channels") or ())
            for warning in compiled.warnings:
                _LOGGER.debug("Profile warning: %s", warning)
            for error in compiled.errors:
                if len(self.compile_errors) < _MAX_COMPILE_ERRORS:
                    self.compile_errors.append(error)
            runtime = DeviceRuntime(device_uuid, compiled)
            runtime.add_listener(self._schedule_state_save)
            runtime.add_discovery_listener(self._notify_entity_refresh)
            if descriptor["subdevices"]:
                bindings = self._match_subdevices(
                    compiled, descriptor["subdevices"])
                for subdevice_id, template in bindings.items():
                    runtime.add_subdevice(subdevice_id, template)
            self.runtimes[device_uuid] = runtime

    def _get_state_store(self):
        if getattr(self, "_state_store", None) is None:
            hass = getattr(self, "_hass", None)
            if hass is None or not hasattr(hass, "data"):
                return None
            try:
                self._state_store = RuntimeStateStore(hass)
            except Exception as err:  # noqa: BLE001 - optional persistence
                _LOGGER.debug("Runtime state store unavailable: %s", err)
                return None
        return self._state_store

    async def _async_restore_state(self) -> None:
        store = self._get_state_store()
        if store is None:
            return
        data = await store.async_load()
        if data is None:
            return
        self._restored_runtime_entities = restore_runtimes(data, self.runtimes)
        if self._restored_runtime_entities:
            _LOGGER.info(
                "Restored %d profile entity state(s) from the previous run",
                self._restored_runtime_entities)

    def _apply_startup_digests(self) -> None:
        """Seed matched runtimes from the digest captured at describe (issue #215).

        Runs after ``_async_restore_state`` so the fresh device reading wins on
        the fields it covers, and before the schedulers start. The temporary
        mapping is always released.
        """
        if not self._startup_digests:
            return
        try:
            for device_uuid, digest in self._startup_digests.items():
                runtime = self.runtimes.get(device_uuid)
                if runtime is not None:
                    apply_startup_digest(runtime, digest)
        finally:
            self._startup_digests.clear()

    def _schedule_state_save(self) -> None:
        if (getattr(self, "_stopping", False)
                or getattr(self, "_generation_abandoned", False)):
            # No listener may recreate save work while stop/rollback cleanup is
            # in progress, including after the cleanup's cancellation pass.
            return
        if not getattr(self, "_generation_published", False):
            # Coalesce requests until commit; never create a task or store for
            # a tentative generation.
            self._save_pending_publication = True
            return
        hass = getattr(self, "_hass", None)
        if hass is None:
            return
        task = getattr(self, "_save_task", None)
        if task is not None and not task.done():
            return
        if self._get_state_store() is None:
            return
        if not hasattr(hass, "async_create_background_task"):
            self._save_task = hass.async_create_task(
                self._async_save_state())
            return
        self._save_task = hass.async_create_background_task(
            self._async_save_state(), name="meross_local_cloud_state_save")

    async def _async_save_state(self) -> None:
        try:
            await asyncio.sleep(SAVE_DELAY)
            # The flag may have changed while this task was sleeping. Check
            # again immediately before the only Store write in this method.
            if (not getattr(self, "_generation_published", False)
                    or getattr(self, "_stopping", False)
                    or getattr(self, "_generation_abandoned", False)):
                return
            store = self._get_state_store()
            if (store is not None
                    and getattr(self, "_generation_published", False)
                    and not getattr(self, "_stopping", False)
                    and not getattr(self, "_generation_abandoned", False)):
                await store.async_save(self.runtimes)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - persistence is best effort
            _LOGGER.debug("Runtime state save task failed: %s", err)

    def _sync_unsupported_issues(self) -> None:
        if getattr(self._hass, "data", None) is None:
            return
        for device_uuid in self.descriptors:
            if device_uuid not in self._unmatched:
                ir.async_delete_issue(
                    self._hass, DOMAIN,
                    unsupported_device_issue(device_uuid))
        for device_uuid, info in self._unmatched.items():
            ir.async_create_issue(
                self._hass,
                DOMAIN,
                unsupported_device_issue(device_uuid),
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="unsupported_device",
                translation_placeholders=info,
                data=info,
            )

    def _match_subdevices(self, compiled: CompiledProfile,
                          subdevices: list[Dict[str, Any]]
                          ) -> Dict[str, SubDeviceTemplate]:
        templates = {template.uid: template
                     for template in compiled.subdevices}
        options = [
            ProfileMeta(
                id=template.uid,
                version=compiled.version,
                source="template",
                digest=None,
                requires_engine=None,
                data={"match": template.match},
            )
            for template in compiled.subdevices
        ]
        bindings = {}
        for subdevice in subdevices:
            result = match_candidates(
                options,
                MatchContext(
                    type=subdevice["type"],
                    sub_type=subdevice["subType"],
                ),
            )
            if result.ambiguous:
                self.match_ambiguities += 1
            if result.profile is None:
                self.subdevices_unmatched += 1
            else:
                self.subdevices_matched += 1
                bindings[subdevice["id"]] = templates[result.profile.id]
        return bindings

    def _start_schedulers(self) -> None:
        """Start one central polling task per device (opt-in backend only)."""
        transport = self._transport
        if transport is None or not (
                hasattr(transport, "async_request")
                and hasattr(transport, "async_request_multiple")):
            return
        for device_uuid, runtime in self.runtimes.items():
            scheduler = DeviceScheduler(
                device_uuid, runtime.profile, runtime, transport)
            self.schedulers[device_uuid] = scheduler
            scheduler.start()

    def _start_catalog_watch(self) -> None:
        if not self._entry_id or not hasattr(
                self._hass, "async_create_task"):
            return
        if self._watch_task is None or self._watch_task.done():
            create = getattr(
                self._hass, "async_create_background_task", None)
            if create is not None:
                self._watch_task = create(
                    self._async_watch_catalog(),
                    name="meross_local_cloud_catalog_watch")
            else:
                self._watch_task = self._hass.async_create_task(
                    self._async_watch_catalog())

    async def _async_watch_catalog(self) -> None:
        """Advertise profile updates without applying them automatically."""
        try:
            while True:
                await asyncio.sleep(CATALOG_CHECK_INTERVAL)
                try:
                    http_ssl = (
                        getattr(self._coordinator, "http_ssl_context", None)
                        or self._coordinator.mqtt_ssl_context)
                    http = BrokerHttpClient(
                        self._coordinator.http_api_endpoint,
                        lambda: self._coordinator.credentials.token,
                        http_ssl,
                        user_agent=getattr(
                            self._coordinator, "user_agent",
                            "MerossHA/unknown"))
                    revision = await async_fetch_revision(http)
                except Exception as err:  # noqa: BLE001 - retry next tick
                    _LOGGER.debug("Catalog revision check failed: %s", err)
                    continue
                observed = revision.get("revision")
                if not observed or not self.revision or observed == self.revision:
                    continue
                previous = self.revision
                try:
                    await self._async_fetch_profiles()
                except Exception as err:  # noqa: BLE001 - retry next tick
                    _LOGGER.debug("Catalog refresh failed: %s", err)
                    continue
                _LOGGER.info(
                    "Device profile catalog changed (%s -> %s); updates are "
                    "available for manual installation", previous[:16],
                    (self.revision or "?")[:16])
                self._async_sync_profile_updates()
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - watch is best effort
            _LOGGER.debug("Catalog watcher stopped: %s", err)

    @staticmethod
    def _profile_notification_id(profile_id: str) -> str:
        return f"meross_local_cloud_profile_{profile_id}"

    def _sync_compatibility_notification(self) -> None:
        """Ask the user to update the integration when profiles need it."""
        registry = self.registry
        try:
            from homeassistant.components import persistent_notification
        except Exception:  # noqa: BLE001 - notifications are best effort
            return
        notification_id = "meross_local_cloud_profile_engine_update"
        try:
            if registry is not None and registry.requires_integration_update:
                manifest = registry.engine_manifest
                required = manifest.get("version")
                message = (
                    "Certains profils d’appareils nécessitent une version plus "
                    "récente de l’intégration Meross Local Cloud. "
                    "Mettez à jour l’intégration pour utiliser les derniers "
                    "profils.")
                if isinstance(required, str):
                    message += f" Moteur broker : {required}."
                persistent_notification.async_create(
                    self._hass, message,
                    title="Meross Local Cloud — mise à jour requise",
                    notification_id=notification_id)
            else:
                persistent_notification.async_dismiss(
                    self._hass, notification_id)
        except Exception:  # noqa: BLE001 - notifications are best effort
            _LOGGER.debug(
                "Compatibility notification failed", exc_info=True)

    def _async_sync_profile_updates(self) -> None:
        """Refresh update entities and persistent notifications."""
        if not hasattr(self._hass, "async_create_task"):
            return
        try:
            from homeassistant.components import persistent_notification
        except Exception:  # noqa: BLE001 - notifications are best effort
            persistent_notification = None
        if persistent_notification is not None:
            # Match DeviceScheduler.start(): loop creation does not run the
            # coroutine before the generation commit (HA tasks may eager-start).
            task = asyncio.get_running_loop().create_task(
                self._async_sync_notifications(persistent_notification))
            tasks = getattr(self, "_notification_tasks", None)
            if tasks is None:
                tasks = self._notification_tasks = set()
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        try:
            async_dispatcher_send(self._hass, PROFILE_CATALOG_SIGNAL)
        except Exception:  # noqa: BLE001 - entity refresh is best effort
            _LOGGER.debug("Profile catalog signal failed", exc_info=True)

    async def _async_sync_notifications(self, notifications) -> None:
        registry = self.registry
        seen = set()
        for runtime in self.runtimes.values():
            profile_id = runtime.profile.profile_id
            if profile_id in seen:
                continue
            seen.add(profile_id)
            latest = None
            if registry is not None:
                meta = registry.profiles.get(profile_id)
                latest = meta.version if meta is not None else None
            installed = runtime.profile.version
            notification_id = self._profile_notification_id(profile_id)
            try:
                if latest and installed and latest != installed:
                    notifications.async_create(
                        self._hass,
                        "Une mise à jour du profil est disponible : "
                        f"`{profile_id}` {installed} → {latest}. "
                        "Utilisez l'entité `update` correspondante puis "
                        "**Installer**.",
                        title="Meross Local Cloud — profil à mettre à jour",
                        notification_id=notification_id)
                else:
                    notifications.async_dismiss(
                        self._hass, notification_id)
            except Exception:  # noqa: BLE001 - notifications are best effort
                _LOGGER.debug(
                    "Profile update notification failed", exc_info=True)

    def dismiss_profile_update(self, profile_id: str) -> None:
        try:
            from homeassistant.components import persistent_notification
        except Exception:  # noqa: BLE001 - notifications are best effort
            return
        try:
            persistent_notification.async_dismiss(
                self._hass, self._profile_notification_id(profile_id))
        except Exception:  # noqa: BLE001 - notifications are best effort
            _LOGGER.debug(
                "Dismissing profile notification failed", exc_info=True)

    async def async_reload_entry(self) -> bool:
        if not self._entry_id or not hasattr(self._hass, "config_entries"):
            return False
        await self._hass.config_entries.async_reload(self._entry_id)
        return True

    async def async_send(self, device_uuid: str, namespace: str, method: str,
                         payload) -> bool:
        """Send a command for a profile entity and refresh its namespace."""
        transport = self._transport
        if transport is None or not hasattr(transport, "async_request"):
            return False
        response = await transport.async_request(
            device_uuid, namespace, method, payload)
        self._dispatch_message(response)
        scheduler = self.schedulers.get(device_uuid)
        if scheduler is not None:
            scheduler.request_refresh(namespace)
        return True

    async def async_send_priority(self, device_uuid: str, namespace: str,
                                  method: str, payload) -> bool:
        """Send a safety command immediately, without ACK wait or rate limit."""
        transport = self._transport
        if transport is None:
            return False
        if hasattr(transport, "async_publish_priority"):
            await transport.async_publish_priority(
                device_uuid, namespace, method, payload)
        else:
            await self.async_send(device_uuid, namespace, method, payload)
            return True
        scheduler = self.schedulers.get(device_uuid)
        if scheduler is not None:
            scheduler.request_refresh(namespace)
        return True

    def _observe_clock_message(self, message) -> None:
        """Track a device timestamp without triggering active synchronization."""
        try:
            device_uuid = message.uuid
            header = getattr(message, "header", None)
        except Exception:  # noqa: BLE001 - malformed messages are ignored
            return
        self.clock_tracker.observe(device_uuid, header)

    def clock_diagnostics(self, device_uuid: str):
        """Return the observed clock state for diagnostics."""
        return self.clock_tracker.state(device_uuid)

    def describe_diagnostics(
            self, device_uuid: str) -> Optional[Dict[str, Any]]:
        """Return a copy of the last describe report, when available."""
        reports = getattr(self, "_describe_reports", None)
        if not reports:
            return None
        report = reports.get(device_uuid)
        return dict(report) if report is not None else None

    def _dispatch_message(self, message) -> None:
        """Route one decoded MQTT message to the matching device runtime."""
        try:
            device_uuid = message.uuid
        except Exception:  # noqa: BLE001 - malformed header or topic
            _LOGGER.debug("Payload without a device uuid ignored",
                          exc_info=True)
            return
        if message.namespace == "Appliance.Control.Unbind":
            self._hass.loop.call_soon_threadsafe(
                self._hass.async_create_task,
                self._async_remove_unbound(device_uuid))
            return
        self._apply_online(device_uuid, message.namespace, message.payload)
        runtime = self.runtimes.get(device_uuid)
        if runtime is None:
            return
        try:
            runtime.dispatch(
                message.namespace, message.method, message.payload,
                sample_time=parse_header_timestamp(
                    getattr(message, "header", None)))
        except Exception as err:  # noqa: BLE001 - dispatch is best effort
            _LOGGER.debug("Payload dispatch failed for %s: %s",
                          device_uuid, err)

    async def async_forget_device(self, device_uuid: str) -> None:
        """Drop all in-memory state for a device removed from Home Assistant."""
        scheduler = self.schedulers.pop(device_uuid, None)
        if scheduler is not None:
            await scheduler.async_stop()
        self.clock_tracker.forget(device_uuid)
        self.runtimes.pop(device_uuid, None)
        self.descriptors.pop(device_uuid, None)
        reports = getattr(self, "_describe_reports", None)
        if reports is not None:
            reports.pop(device_uuid, None)
        self.device_online.pop(device_uuid, None)
        self._unmatched.pop(device_uuid, None)
        ir.async_delete_issue(
            self._hass, DOMAIN, unsupported_device_issue(device_uuid))
        tracker = (self._hass.data.get(DOMAIN) or {}).get(MISSING_TRACKER)
        if tracker is not None:
            await tracker.async_forget(device_uuid)
        self._schedule_state_save()
        self._notify_changed()

    async def _async_remove_unbound(self, device_uuid: str) -> None:
        """Remove a device and its subdevices after an Unbind push."""
        _LOGGER.warning("Device %s was unbound; removing it", device_uuid)
        registry = dr.async_get(self._hass)
        entry_id = getattr(self._coordinator, "config_entry_id", None)
        prefix = device_internal_id(device_uuid)
        devices = [
            entry for entry in (
                dr.async_entries_for_config_entry(registry, entry_id)
                if entry_id else [])
            if any(
                domain == DOMAIN and (
                    identifier == prefix
                    or identifier.startswith(prefix + "#SUB:"))
                for domain, identifier in entry.identifiers)
        ]
        top = next(
            (entry for entry in devices
             if (DOMAIN, prefix) in entry.identifiers),
            None)
        if top is None and entry_id:
            top = get_device_by_identifier(
                registry, (DOMAIN, prefix), entry_id)
        if top is not None and top not in devices:
            devices.append(top)

        entity_registry = er.async_get(self._hass)
        for device in devices:
            for entity in er.async_entries_for_device(
                    entity_registry, device.id,
                    include_disabled_entities=True):
                entity_registry.async_remove(entity.entity_id)
            registry.async_remove_device(device.id)

        await self.async_forget_device(device_uuid)

    def _apply_online(self, device_uuid: str, namespace: str,
                      payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        status = None
        if namespace == "Appliance.System.Online":
            status = (payload.get("online") or {}).get("status")
        elif namespace == "Appliance.Hub.Online":
            status = payload.get("status")
        if status is None:
            return
        try:
            online = int(status) == 1
        except (TypeError, ValueError):
            return
        if self.device_online.get(device_uuid) == online:
            return
        self.device_online[device_uuid] = online
        self._notify_changed()

    async def _async_fetch_profiles(self) -> None:
        endpoint = self._coordinator.http_api_endpoint
        http_ssl = (
            getattr(self._coordinator, "http_ssl_context", None)
            or self._coordinator.mqtt_ssl_context)
        http = BrokerHttpClient(
            endpoint,
            lambda: self._coordinator.credentials.token,
            http_ssl,
            user_agent=getattr(
                self._coordinator, "user_agent", "MerossHA/unknown"))
        self._http = http
        revision = await async_fetch_revision(http)
        catalog = await async_fetch_catalog(http)
        self.signature_status = "absent"
        signature = catalog.get("signature") if isinstance(catalog, dict) else None
        if not signature:
            raise ValueError("profile catalog is not signed")
        public = await async_fetch_public_key(http)
        pem = public.get("public_key") if isinstance(public, dict) else None
        if not pem or not verify_catalog(catalog, pem):
            self.signature_status = "invalid"
            raise ValueError("invalid profile catalog signature")
        self.signature_status = "valid"
        self.public_key_fingerprint = public.get("fingerprint")
        self.revision = revision.get("revision")
        self.profile_count = int(revision.get("count") or 0)
        self.catalog_version = catalog.get("revision")
        if (self.revision and self.catalog_version
                and self.revision != self.catalog_version):
            _LOGGER.warning(
                "Profile catalog revision %s does not match the revision "
                "endpoint %s", self.catalog_version, self.revision)
        self.registry = ProfileRegistry.from_catalog(catalog)
        self._sync_compatibility_notification()
        _LOGGER.info(
            "Device profile engine %s: %d profile(s) loaded, %d skipped, "
            "%d catalog error(s)",
            ENGINE_VERSION, len(self.registry.profiles),
            len(self.registry.skipped), len(self.registry.errors))

    async def async_stop(self) -> None:
        self._stopping = True
        self._generation_abandoned = True
        reports = getattr(self, "_describe_reports", None)
        if reports is not None:
            reports.clear()
        self._describe_pending = set()
        # Cancel and await delayed persistence before any other cleanup await or
        # the stop-time save decision; otherwise it could write during cleanup.
        save_task, self._save_task = getattr(self, "_save_task", None), None
        self._save_pending_publication = False
        task, self._task = getattr(self, "_task", None), None
        active_start = getattr(self, "_active_start_task", None)
        await self._cancel_task(save_task)
        if active_start is not task:
            await self._cancel_task(active_start)
        await self._cancel_task(task)
        if getattr(self, "_generation_published", False):
            await self._async_cleanup_resources()
            # Only a committed generation may be persisted at stop.
            store = self._get_state_store()
            if store is not None:
                await store.async_save(self.runtimes)
        else:
            await self._async_rollback_generation(external_stop=True)
        self.state = "stopped"
        self._notify_changed()

    def summary(self) -> Dict[str, Any]:
        summary = {
            "state": self.state,
            "generation_published": getattr(
                self, "_generation_published", False),
            "revision": self.revision,
            "profiles": self.profile_count,
            "devices": len(self.descriptors),
            "last_error": self.last_error,
            "engine_version": ENGINE_VERSION,
            "profiles_compiled": self.compiler.cache_size,
            "devices_matched": self.devices_matched,
            "devices_unmatched": self.devices_unmatched,
            "subdevices_matched": self.subdevices_matched,
            "subdevices_unmatched": self.subdevices_unmatched,
            "match_ambiguities": self.match_ambiguities,
            "restored_runtime_entities": self._restored_runtime_entities,
            "compile_errors": list(self.compile_errors),
            "runtime_messages": sum(
                runtime.messages for runtime in self.runtimes.values()),
            "runtime_updates": sum(
                runtime.updates for runtime in self.runtimes.values()),
            "runtime_ignored": sum(
                runtime.ignored for runtime in self.runtimes.values()),
            "runtime_errors": [
                error
                for runtime in self.runtimes.values()
                for error in runtime.errors
            ][:_MAX_COMPILE_ERRORS],
            "scheduler_polls": sum(
                scheduler.polls for scheduler in self.schedulers.values()),
            "scheduler_batches": sum(
                scheduler.batches for scheduler in self.schedulers.values()),
            "scheduler_errors": sum(
                scheduler.errors for scheduler in self.schedulers.values()),
            "clocks": self.clock_tracker.summary(),
        }
        if self.registry is not None:
            summary.update(self.registry.summary())
            summary["profiles_overridden"] = sum(
                1 for profile in self.registry.profiles.values()
                if profile.source == "override")
        summary["catalog_revision"] = self.catalog_version
        summary["catalog_signature"] = self.signature_status
        summary["catalog_key_fingerprint"] = self.public_key_fingerprint
        summary["entities_only"] = self.entities_only
        return summary

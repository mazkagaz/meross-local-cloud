"""Shared helpers for the H2 functional harness."""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from tests.catalog_signature import sign_catalog

import yaml
from homeassistant.helpers.entity_component import EntityComponent
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meross_local_cloud.common import BROKER_ADAPTER, DOMAIN
from custom_components.meross_local_cloud.profiles.compiler import compile_profile
from custom_components.meross_local_cloud.profiles.models import ProfileMeta
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime

_LOGGER = logging.getLogger(__name__)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "profiles"


def compiled_fixture(name):
    data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
    return compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None, requires_engine=None, data=data,
    ))


def runtime(name, uuid="u1"):
    return DeviceRuntime(uuid, compiled_fixture(name))


def catalog_entry(name):
    data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
    return {
        "id": data["profile"]["id"],
        "version": data["profile"]["version"],
        "hash": "functional",
        "profile": data,
    }


class FakeAdapter:
    def __init__(self, runtime_obj, state="connected"):
        self.state = state
        self._entry_id = "test-entry"
        self.runtimes = {runtime_obj.uuid: runtime_obj}
        self.schedulers = {}
        self.sent = []
        self.priority_sent = []
        self.ready = []
        self.reloads = 0
        self.device_online = {}
        self.listeners = []
        self.entity_listeners = []

    def add_listener(self, callback):
        self.listeners.append(callback)

        def remove():
            if callback in self.listeners:
                self.listeners.remove(callback)

        return remove

    def add_entity_listener(self, callback):
        self.entity_listeners.append(callback)

        def remove():
            if callback in self.entity_listeners:
                self.entity_listeners.remove(callback)

        return remove

    def _notify_entity_refresh(self):
        for callback in list(self.entity_listeners):
            callback()

    def device_available(self, device_uuid):
        return self.state == "connected" and self.device_online.get(
            device_uuid, True)

    def async_update_devices(self, devices):
        changed = False
        for item in devices:
            online = bool(getattr(item, "online", False))
            if self.device_online.get(item.uuid) != online:
                self.device_online[item.uuid] = online
                changed = True
        if changed:
            for callback in list(self.listeners):
                callback()

    async def async_send(self, device_uuid, namespace, method, payload):
        self.sent.append((device_uuid, namespace, method, payload))
        return True

    async def async_send_priority(self, device_uuid, namespace, method,
                                  payload):
        self.priority_sent.append(
            (device_uuid, namespace, method, payload))
        return True

    async def async_reload_entry(self):
        self.reloads += 1
        return True

    def add_ready_listener(self, callback):
        if self.state == "connected":
            callback()
        else:
            self.ready.append(callback)


def entry(entities=True, only=False):
    options = {"profile_entities": entities}
    if only:
        options["profile_entities_only"] = True
    return SimpleNamespace(options=options)


async def setup_entities(hass, adapter, platform, config_entry):
    entry_id = getattr(adapter, "_entry_id", None)
    if entry_id and hass.config_entries.async_get_entry(entry_id) is None:
        MockConfigEntry(domain=DOMAIN, entry_id=entry_id).add_to_hass(hass)
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    component = EntityComponent(_LOGGER, platform, hass)

    def add(items, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            items, update_before_add=update_before_add))

    from custom_components.meross_local_cloud.profile_entities import (
        async_setup_profile_entities,
    )
    async_setup_profile_entities(hass, config_entry, platform, add)
    await hass.async_block_till_done()
    return component


async def start_adapter_with_bus(hass, bus, profiles, uuids, catalog=None):
    from custom_components.meross_local_cloud.broker_adapter import (
        BrokerProfileAdapter,
    )

    coordinator = SimpleNamespace(
        credentials=SimpleNamespace(user_id="1", key="key", token="t"),
        mqtt_address=("localhost", 2001),
        mqtt_ssl_context=object(),
        http_api_endpoint="https://broker:2004",
        async_request_refresh=AsyncMock(),
    )
    resolved_catalog = (
        catalog if catalog is not None else {
            "schema_version": 1, "revision": "rev1",
            "profiles": [catalog_entry(name) for name in profiles]})
    resolved_catalog = sign_catalog(resolved_catalog)
    with patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "BrokerMqttTransport", return_value=bus), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_list_devices", AsyncMock(return_value=[
                    SimpleNamespace(uuid=uuid, online=True)
                    for uuid in uuids])), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_revision", AsyncMock(return_value={
                    "revision": "rev1",
                    "count": len(catalog["profiles"]) if catalog else len(profiles)})), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_catalog", AsyncMock(
                    return_value=resolved_catalog)):
        adapter = BrokerProfileAdapter(hass, coordinator)
        await adapter.async_start()
    bus.message_listener = adapter._dispatch_message
    return adapter


async def wait_for(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return False

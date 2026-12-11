"""Functional checks for the stable profile update identity."""
from __future__ import annotations

import logging
from types import SimpleNamespace

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_component import EntityComponent
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meross_local_cloud.common import (
    BROKER_ADAPTER, DOMAIN, HA_UPDATE)
from custom_components.meross_local_cloud.profile_entities import (
    async_setup_profile_updates)

_LOGGER = logging.getLogger(__name__)


async def test_update_identity_is_stable_across_profiles(hass):
    runtime = SimpleNamespace(
        uuid="u1", subdevices={},
        profile=SimpleNamespace(
            profile_id="meross.msl610.v4", version="1", description=None))
    adapter = SimpleNamespace(
        runtimes={"u1": runtime}, _entry_id="entry1",
        descriptors={}, device_available=lambda uuid: True,
        registry=None,
        add_ready_listener=lambda callback: callback(),
        add_entity_listener=lambda callback: None,
    )
    config_entry = MockConfigEntry(domain=DOMAIN, entry_id="entry1")
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        domain="update", platform=DOMAIN,
        unique_id=f"{DOMAIN}:u1:update:meross.msl610.v4",
        config_entry=config_entry, suggested_object_id="profile_old")
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    component = EntityComponent(_LOGGER, HA_UPDATE, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    async_setup_profile_updates(hass, config_entry, add)
    await hass.async_block_till_done()

    entries = [
        item.unique_id
        for item in er.async_entries_for_config_entry(
            registry, config_entry.entry_id)
        if item.domain == "update"
    ]
    assert entries == [f"{DOMAIN}:u1:update:profile"]
    assert len(component.entities) == 1


async def test_update_identity_migrates_after_runtime_discovery(hass):
    runtime = SimpleNamespace(
        uuid="u1", subdevices={},
        profile=SimpleNamespace(
            profile_id="meross.msl610.v4", version="1", description=None))
    ready = []
    adapter = SimpleNamespace(
        runtimes={}, _entry_id="entry1", descriptors={},
        device_available=lambda uuid: True, registry=None,
        add_ready_listener=ready.append,
        add_entity_listener=lambda callback: None,
    )
    config_entry = MockConfigEntry(domain=DOMAIN, entry_id="entry1")
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for suffix in ("meross.msl610.v4", "meross.msl610"):
        registry.async_get_or_create(
            domain="update", platform=DOMAIN,
            unique_id=f"{DOMAIN}:u1:update:{suffix}",
            config_entry=config_entry,
            suggested_object_id=f"profile_{suffix.replace('.', '_')}")
    hass.data[DOMAIN] = {
        BROKER_ADAPTER: adapter,
        "ADDED_ENTITIES_IDS": set(),
    }
    component = EntityComponent(_LOGGER, HA_UPDATE, hass)

    def add(entities, update_before_add=False):
        hass.async_create_task(component.async_add_entities(
            entities, update_before_add=update_before_add))

    async_setup_profile_updates(hass, config_entry, add)
    await hass.async_block_till_done()
    assert len(registry.entities) == 2
    assert not component.entities

    adapter.runtimes = {"u1": runtime}
    for callback in list(ready):
        callback()
    await hass.async_block_till_done()

    entries = [
        item.unique_id for item in registry.entities.values()
        if item.domain == "update" and item.platform == DOMAIN
    ]
    assert entries == [f"{DOMAIN}:u1:update:profile"]
    assert len(component.entities) == 1

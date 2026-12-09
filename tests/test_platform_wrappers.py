"""Coverage for the thin Home Assistant platform setup wrappers."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from custom_components.meross_local_cloud.common import (
    BROKER_ADAPTER,
    DOMAIN,
    HA_BINARY_SENSOR,
    HA_BUTTON,
    HA_CALENDAR,
    HA_CLIMATE,
    HA_COVER,
    HA_FAN,
    HA_HUMIDIFIER,
    HA_LIGHT,
    HA_NUMBER,
    HA_SENSOR,
    HA_SWITCH,
    HA_UPDATE,
)


PLATFORMS = [
    ("binary_sensor", HA_BINARY_SENSOR),
    ("button", HA_BUTTON),
    ("calendar", HA_CALENDAR),
    ("climate", HA_CLIMATE),
    ("cover", HA_COVER),
    ("fan", HA_FAN),
    ("humidifier", HA_HUMIDIFIER),
    ("light", HA_LIGHT),
    ("number", HA_NUMBER),
    ("switch", HA_SWITCH),
]


@pytest.mark.parametrize(("module_name", "platform"), PLATFORMS)
async def test_platform_entry_forwards_to_profile_entities(module_name, platform):
    module = __import__(
        f"custom_components.meross_local_cloud.{module_name}", fromlist=["*"])
    calls = []

    with patch.object(
            module, "async_setup_profile_entities",
            side_effect=lambda *args: calls.append(args)):
        await module.async_setup_entry(SimpleNamespace(), None, [])

    assert calls and calls[0][2] == platform
    assert module.setup_platform(SimpleNamespace(), {}, []) is None


async def test_sensor_entry_adds_the_backend_probe():
    module = __import__(
        "custom_components.meross_local_cloud.sensor", fromlist=["*"])
    adapter = object()
    hass = SimpleNamespace(data={DOMAIN: {BROKER_ADAPTER: adapter}})
    added = []

    def add_entities(entities, update=False):
        added.append((entities, update))

    setup_calls = []
    sentinel = object()

    with patch.object(
            module, "async_setup_profile_entities",
            side_effect=lambda *args: setup_calls.append(args)), \
            patch.object(module, "BrokerProfileSensor", return_value=sentinel):
        await module.async_setup_entry(hass, None, add_entities)

    assert setup_calls and setup_calls[0][2] == HA_SENSOR
    assert added == [([sentinel], True)]
    assert module.setup_platform(hass, {}, []) is None


async def test_sensor_entry_without_adapter_adds_only_profile_entities():
    module = __import__(
        "custom_components.meross_local_cloud.sensor", fromlist=["*"])
    added = []

    def add_entities(entities, update=False):
        added.append((entities, update))

    with patch.object(module, "async_setup_profile_entities"):
        await module.async_setup_entry(SimpleNamespace(data={}), None, add_entities)

    assert added == []


async def test_update_entry_forwards_to_profile_updates():
    module = __import__(
        "custom_components.meross_local_cloud.update", fromlist=["*"])
    calls = []

    with patch.object(
            module, "async_setup_profile_updates",
            side_effect=lambda *args: calls.append(args)):
        await module.async_setup_entry(SimpleNamespace(), None, [])

    assert calls
    assert module.setup_platform(SimpleNamespace(), {}, []) is None

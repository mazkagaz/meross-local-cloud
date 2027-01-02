import asyncio
import copy
import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import yaml

from tests.catalog_signature import sign_catalog
from custom_components.meross_local_cloud.broker_adapter import (
    BrokerProfileAdapter,
    _subdevice_descriptors,
)
from custom_components.meross_local_cloud.broker_http import BrokerHttpError
from custom_components.meross_local_cloud.profiles import (
    ENGINE_VERSION,
    ProfileRegistry,
)
from custom_components.meross_local_cloud.vendor.merossclient import DeviceDescriptor
from custom_components.meross_local_cloud.vendor.merossclient.protocol.message import (
    MerossResponse,
)

FIXTURES = Path(__file__).parent / "fixtures" / "profiles"

MSS310_PAYLOAD = {
    "all": {
        "system": {
            "hardware": {
                "type": "mss310", "subType": "un", "version": "1.0.0",
                "uuid": "u1", "macAddress": "AA:BB:CC:DD:EE:FF",
            },
            "firmware": {"version": "3.0.0"},
            "online": {"status": 1},
        },
        "digest": {"togglex": [{"channel": 0, "onoff": 1}]},
    },
    "ability": {"Appliance.Control.ToggleX": {}},
}


HUB_PAYLOAD = {
    "all": {
        "system": {
            "hardware": {
                "type": "msh300", "subType": "un", "version": "1.0.0",
                "uuid": "h1", "macAddress": "AA:BB:CC:DD:EE:01",
            },
            "firmware": {"version": "3.0.0"},
            "online": {"status": 1},
        },
        "digest": {
            "hub": {
                "subdevice": [
                    {"id": "sub1", "ms100": {}},
                ],
            },
        },
    },
    "ability": {"Appliance.Hub.Sensor.TempHum": {}},
}

SUBDEVICE_NS = "Appliance.Hub.Sensor.TempHum"
HUB_CATALOG = {
    "schema_version": 2,
    "revision": "abc",
    "profiles": [{
        "id": "test.hub",
        "version": "1",
        "hash": "hub-fixture",
        "profile": {
            "schema_version": 2,
            "profile": {"id": "test.hub", "version": "1"},
            "match": {"kind": "hub", "type": ["msh300"]},
            "payloads": {},
            "entities": [],
            "subdevices": [{
                "match": {"type": ["ms100"]},
                "payloads": {
                    SUBDEVICE_NS: {"methods": ["GETACK", "PUSH"],
                                   "fields": {}},
                },
                "entities": [{
                    "key": "temperature",
                    "platform": "sensor",
                    "state": {
                        "namespace": SUBDEVICE_NS,
                        "fields": {"value": "temperature"},
                    },
                }],
            }],
        },
    }],
}


class FakeTransport:
    connected = True

    async def async_connect(self):
        return None

    async def async_describe(self, device_uuid, *, timeout=None):
        return DeviceDescriptor(MSS310_PAYLOAD)

    async def async_stop(self):
        return None


def profile_entry(name):
    data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
    return {
        "id": data["profile"]["id"],
        "version": data["profile"]["version"],
        "hash": "fixture",
        "profile": data,
    }


def coordinator():
    return SimpleNamespace(
        credentials=SimpleNamespace(user_id="1", key="key", token="t"),
        mqtt_address=("localhost", 2001),
        mqtt_ssl_context=object(),
        http_api_endpoint="https://broker:2004",
        client=SimpleNamespace(
            async_list_devices=AsyncMock(
                return_value=[SimpleNamespace(uuid="u1")])),
    )


class FakeHubTransport(FakeTransport):
    async def async_describe(self, device_uuid, *, timeout=None):
        return DeviceDescriptor(HUB_PAYLOAD)


async def run_unsigned_adapter(catalog):
    with patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "async_list_devices", AsyncMock(
                return_value=[SimpleNamespace(uuid="u1")])), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
            "BrokerMqttTransport", return_value=FakeTransport()), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_revision", AsyncMock(
                    return_value={"revision": "abc", "count": 1})), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_catalog", AsyncMock(return_value=catalog)):
        adapter = BrokerProfileAdapter(SimpleNamespace(loop=None), coordinator())
        await adapter.async_start()
    return adapter


async def run_adapter(catalog, transport=FakeTransport, devices=None):
    if not isinstance(catalog, dict) or not catalog.get("signature"):
        catalog = sign_catalog(catalog if isinstance(catalog, dict) else {})
    if devices is None:
        devices = [SimpleNamespace(uuid="u1")]
    with patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "async_list_devices", AsyncMock(return_value=devices)), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
            "BrokerMqttTransport", return_value=transport()), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_revision", AsyncMock(
                    return_value={"revision": "abc", "count": 1})), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_catalog", AsyncMock(return_value=catalog)):
        adapter = BrokerProfileAdapter(SimpleNamespace(loop=None), coordinator())
        await adapter.async_start()
    return adapter


def test_subdevice_descriptors_are_ignored_for_non_hubs():
    class Device:
        is_hub = False

        @property
        def subdevices(self):
            raise AssertionError("subdevices must not be read")

    assert _subdevice_descriptors(Device()) == []


def test_malformed_hub_digest_does_not_abort_the_probe():
    class BrokenHub:
        is_hub = True

        @property
        def subdevices(self):
            raise KeyError("subdevice")

    assert _subdevice_descriptors(BrokenHub()) == []


def test_subdevice_descriptors_are_extracted():
    class Sub:
        id = "sub1"
        type = "ms100"
        subType = "un"

    class Hub:
        is_hub = True
        subdevices = [Sub()]

    assert _subdevice_descriptors(Hub()) == [
        {"id": "sub1", "type": "ms100", "subType": "un"}]


def meross_message(payload, uuid="u1",
                   namespace="Appliance.Control.ToggleX",
                   method="PUSH", message_id="m1"):
    return MerossResponse(json.dumps({
        "header": {
            "messageId": message_id,
            "namespace": namespace,
            "method": method,
            "from": f"/appliance/{uuid}/publish",
        },
        "payload": payload,
    }))


async def test_runtime_dispatch_updates_the_device_state():
    adapter = await run_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [profile_entry("mss310")],
    })

    adapter._dispatch_message(meross_message({
        "channel": 0, "togglex": [{"channel": 0, "onoff": 1}]}))

    summary = adapter.summary()
    assert summary["runtime_messages"] == 1
    assert summary["runtime_updates"] == 1
    assert adapter.runtimes["u1"].entities["switch"].values == {"onoff": 1}


async def test_runtime_dispatch_ignores_unknown_devices():
    adapter = await run_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [profile_entry("mss310")],
    })

    adapter._dispatch_message(meross_message({
        "channel": 0, "togglex": [{"channel": 0, "onoff": 1}]}, uuid="u2"))

    assert adapter.summary()["runtime_messages"] == 0


async def test_runtime_dispatch_ignores_malformed_messages():
    adapter = await run_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [profile_entry("mss310")],
    })

    adapter._dispatch_message(MerossResponse(json.dumps({"payload": {}})))
    adapter._dispatch_message(meross_message([]))

    summary = adapter.summary()
    assert summary["runtime_messages"] == 1
    assert summary["runtime_ignored"] == 1
    assert summary["runtime_updates"] == 0


async def test_hub_subdevice_payload_updates_the_template_state():
    adapter = await run_adapter(HUB_CATALOG, FakeHubTransport)

    adapter._dispatch_message(meross_message(
        {"tempHum": [{"id": "sub1", "temperature": 210}]},
        uuid="u1", namespace=SUBDEVICE_NS))

    summary = adapter.summary()
    assert summary["runtime_updates"] == 1
    state = adapter.runtimes["u1"].subdevices["sub1"]
    assert state.entities["temperature"].values == {"value": 210}


def signed_catalog(catalog):
    import base64
    import json

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
    )

    key = Ed25519PrivateKey.generate()
    body = {k: v for k, v in catalog.items()
            if k not in ("signature", "algorithm")}
    signature = key.sign(json.dumps(
        body, sort_keys=True, separators=(",", ":")).encode())
    catalog["signature"] = base64.b64encode(signature).decode()
    catalog["algorithm"] = "ed25519"
    public_key = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return catalog, {"public_key": public_key, "fingerprint": "fp"}


async def run_signed_adapter(catalog, public):
    coordinator_stub = coordinator()
    with patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "async_list_devices", AsyncMock(
                return_value=[SimpleNamespace(uuid="u1")])), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
            "BrokerMqttTransport", return_value=FakeTransport()), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_revision", AsyncMock(
                    return_value={"revision": "abc", "count": 1})), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_catalog", AsyncMock(return_value=catalog)), \
            patch(
                "custom_components.meross_local_cloud.broker_adapter."
                "async_fetch_public_key", AsyncMock(return_value=public)):
        adapter = BrokerProfileAdapter(
            SimpleNamespace(loop=None), coordinator_stub)
        await adapter.async_start()
    return adapter


async def test_signed_catalog_is_verified():
    catalog = {
        "schema_version": 1, "revision": "abc",
        "profiles": [profile_entry("mss310")],
    }
    signed, public = signed_catalog(catalog)

    adapter = await run_signed_adapter(signed, public)

    summary = adapter.summary()
    assert summary["state"] == "connected"
    assert summary["catalog_signature"] == "valid"
    assert summary["catalog_key_fingerprint"] == "fp"


async def test_invalid_catalog_signature_is_refused():
    catalog = {
        "schema_version": 1, "revision": "abc",
        "profiles": [profile_entry("mss310")],
    }
    signed, public = signed_catalog(catalog)
    signed["profiles"][0]["version"] = "tampered"

    adapter = await run_signed_adapter(signed, public)

    summary = adapter.summary()
    assert summary["state"] == "error"
    # Rollback clears tentative catalog metadata; last_error keeps the cause.
    assert summary["catalog_signature"] == "unknown"
    assert summary["generation_published"] is False
    assert "signature" in adapter.last_error


async def test_catalog_unavailable_keeps_the_adapter_in_error():
    with patch(
            "custom_components.meross_local_cloud.broker_adapter."
            "async_fetch_revision",
            AsyncMock(side_effect=BrokerHttpError("HTTP 503", status=503))):
        adapter = BrokerProfileAdapter(
            SimpleNamespace(loop=None), coordinator())
        await adapter.async_start()

    summary = adapter.summary()
    assert summary["state"] == "error"
    assert "503" in adapter.last_error
    assert summary["devices_matched"] == 0
    assert adapter.runtimes == {}


async def test_unsigned_catalog_is_refused():
    adapter = await run_unsigned_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [profile_entry("mss310")],
    })

    summary = adapter.summary()
    assert summary["state"] == "error"
    assert summary["catalog_signature"] == "unknown"
    assert summary["generation_published"] is False
    assert "not signed" in adapter.last_error


async def test_catalog_change_advertises_update_without_reload(
        hass, monkeypatch):
    import asyncio
    import contextlib

    from custom_components.meross_local_cloud import broker_adapter as module

    monkeypatch.setattr(module, "CATALOG_CHECK_INTERVAL", 0.01)
    coordinator = SimpleNamespace(
        config_entry_id="entry-1",
        client=object(),
        http_api_endpoint="https://broker:2004",
        credentials=SimpleNamespace(token="t"),
        mqtt_ssl_context=object(),
    )
    adapter = BrokerProfileAdapter(hass, coordinator)
    adapter.revision = "rev1"
    reload = AsyncMock()
    monkeypatch.setattr(hass.config_entries, "async_reload", reload)
    sync = Mock()
    monkeypatch.setattr(adapter, "_async_sync_profile_updates", sync)

    async def refresh():
        adapter.revision = "rev2"

    monkeypatch.setattr(adapter, "_async_fetch_profiles", refresh)
    fetch = AsyncMock(side_effect=[
        {"revision": "rev1"}, {"revision": "rev2"}])

    with patch.object(module, "async_fetch_revision", fetch):
        task = hass.async_create_task(adapter._async_watch_catalog())
        for _ in range(100):
            if sync.called:
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    assert sync.called
    reload.assert_not_awaited()


async def test_profile_update_notifications(hass):
    from custom_components.meross_local_cloud import broker_adapter as module

    coordinator = SimpleNamespace(
        config_entry_id="entry-1",
        client=object(),
        http_api_endpoint="https://broker:2004",
        credentials=SimpleNamespace(token="t"),
        mqtt_ssl_context=object(),
    )
    adapter = BrokerProfileAdapter(hass, coordinator)
    adapter.runtimes = {
        "u1": SimpleNamespace(profile=SimpleNamespace(
            profile_id="meross.mrs100", version="1.0.0")),
    }
    adapter.registry = SimpleNamespace(profiles={
        "meross.mrs100": SimpleNamespace(version="2.0.0")})

    class Notifications:
        def __init__(self):
            self.created = []
            self.dismissed = []

        def async_create(self, *args, **kwargs):
            self.created.append((args, kwargs))

        def async_dismiss(self, *args, **kwargs):
            self.dismissed.append((args, kwargs))

    notifications = Notifications()
    await adapter._async_sync_notifications(notifications)
    assert notifications.created
    assert notifications.created[0][1]["notification_id"] == (
        "meross_local_cloud_profile_meross.mrs100")

    adapter.registry.profiles["meross.mrs100"].version = "1.0.0"
    await adapter._async_sync_notifications(notifications)
    assert notifications.dismissed


async def test_dismiss_profile_update_uses_sync_notification(hass, monkeypatch):
    from homeassistant.components import persistent_notification

    from custom_components.meross_local_cloud import broker_adapter as module

    coordinator = SimpleNamespace(
        config_entry_id="entry-1",
        client=object(),
        http_api_endpoint="https://broker:2004",
        credentials=SimpleNamespace(token="t"),
        mqtt_ssl_context=object(),
    )
    adapter = BrokerProfileAdapter(hass, coordinator)
    calls = []
    monkeypatch.setattr(
        persistent_notification, "async_dismiss",
        lambda hass, notification_id: calls.append(notification_id))

    adapter.dismiss_profile_update("meross.msl")

    assert calls == ["meross_local_cloud_profile_meross.msl"]


async def test_unchanged_catalog_does_not_reload(hass, monkeypatch):
    import asyncio

    from custom_components.meross_local_cloud import broker_adapter as module

    monkeypatch.setattr(module, "CATALOG_CHECK_INTERVAL", 0.01)
    coordinator = SimpleNamespace(
        config_entry_id="entry-1",
        client=object(),
        http_api_endpoint="https://broker:2004",
        credentials=SimpleNamespace(token="t"),
        mqtt_ssl_context=object(),
    )
    adapter = BrokerProfileAdapter(hass, coordinator)
    adapter.revision = "rev1"
    reload = AsyncMock()
    monkeypatch.setattr(hass.config_entries, "async_reload", reload)

    async def same(*args):
        return {"revision": "rev1"}

    with patch.object(module, "async_fetch_revision", AsyncMock(
            side_effect=same)):
        task = hass.async_create_task(adapter._async_watch_catalog())
        await asyncio.sleep(0.05)
        task.cancel()
        import contextlib
        with contextlib.suppress(asyncio.CancelledError):
            await task

    reload.assert_not_awaited()


async def test_matching_device_is_compiled_lazily():
    adapter = await run_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [profile_entry("mss310")],
    })

    summary = adapter.summary()
    assert summary["state"] == "connected"
    assert summary["devices_matched"] == 1
    assert summary["devices_unmatched"] == 0
    assert summary["profiles_compiled"] == 1
    assert summary["match_ambiguities"] == 0
    assert summary["compile_errors"] == []
    assert summary["catalog_revision"] == "abc"
    assert summary["profiles_overridden"] == 0
    assert summary["entities_only"] is False
    assert adapter.compiler.cache_size == 1


async def test_unrelated_device_stays_unmatched():
    adapter = await run_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [profile_entry("mrs100")],
    })

    summary = adapter.summary()
    assert summary["devices_matched"] == 0
    assert summary["devices_unmatched"] == 1
    assert summary["profiles_compiled"] == 0


async def test_compile_errors_are_reported_without_failing_the_probe():
    data = profile_entry("mss310")["profile"]
    data["entities"][0]["state"]["namespace"] = "Appliance.Unknown"

    adapter = await run_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [{
            "id": data["profile"]["id"],
            "version": data["profile"]["version"],
            "hash": "broken",
            "profile": data,
        }],
    })

    summary = adapter.summary()
    assert summary["state"] == "connected"
    assert summary["devices_matched"] == 1
    assert any("unknown state namespace" in error
               for error in summary["compile_errors"])


async def test_ambiguous_matches_are_counted():
    first = profile_entry("mss310")
    second = copy.deepcopy(first)
    second["id"] = "test.second"
    second["profile"]["profile"]["id"] = "test.second"

    adapter = await run_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [first, second],
    })

    summary = adapter.summary()
    assert summary["devices_matched"] == 1
    assert summary["match_ambiguities"] == 1


async def test_compile_errors_are_bounded():
    entities = [{
        "key": f"broken_{index}",
        "platform": "switch",
        "state": {"namespace": "Appliance.Unknown",
                  "fields": {"value": "value"}},
    } for index in range(25)]
    data = {
        "schema_version": 2,
        "profile": {"id": "test.broken", "version": "1"},
        "match": {"type": ["mss310"]},
        "payloads": {},
        "entities": entities,
    }

    adapter = await run_adapter({
        "schema_version": 2,
        "revision": "abc",
        "profiles": [{
            "id": "test.broken",
            "version": "1",
            "hash": "broken",
            "profile": data,
        }],
    })

    assert len(adapter.summary()["compile_errors"]) == 20


async def test_catalog_revision_mismatch_is_logged(caplog):
    caplog.set_level(logging.WARNING)

    await run_adapter({
        "schema_version": 1,
        "revision": "different",
        "profiles": [profile_entry("mss310")],
    })

    assert "does not match the revision endpoint" in caplog.text


async def test_hub_subdevices_are_matched_to_templates():
    adapter = await run_adapter(HUB_CATALOG, FakeHubTransport)

    summary = adapter.summary()
    assert summary["state"] == "connected"
    assert summary["devices_matched"] == 1
    assert summary["subdevices_matched"] == 1
    assert summary["subdevices_unmatched"] == 0
    assert summary["compile_errors"] == []


async def test_unmatched_hub_subdevice_is_counted():
    catalog = {
        "schema_version": 2,
        "revision": "abc",
        "profiles": [],
    }
    catalog["profiles"] = [{
        **HUB_CATALOG["profiles"][0],
        "profile": {
            **HUB_CATALOG["profiles"][0]["profile"],
            "subdevices": [{
                "match": {"type": ["ms200"]},
                "entities": [],
            }],
        },
    }]

    adapter = await run_adapter(catalog, FakeHubTransport)

    summary = adapter.summary()
    assert summary["devices_matched"] == 1
    assert summary["subdevices_matched"] == 0
    assert summary["subdevices_unmatched"] == 1


async def test_without_a_catalog_nothing_is_matched():
    adapter = await run_adapter({"revision": "abc"})

    summary = adapter.summary()
    assert summary["devices_matched"] == 0
    assert summary["devices_unmatched"] == 1
    assert summary["profiles_compiled"] == 0


async def test_compatibility_notification_requests_integration_update(
        hass, monkeypatch):
    from homeassistant.components import persistent_notification

    coordinator = SimpleNamespace(
        config_entry_id="entry-1",
        client=object(),
        http_api_endpoint="https://broker:2004",
        credentials=SimpleNamespace(token="t"),
        mqtt_ssl_context=object(),
    )
    adapter = BrokerProfileAdapter(hass, coordinator)
    adapter.registry = SimpleNamespace(
        requires_integration_update=True,
        engine_manifest={"version": "2.8.0"},
    )
    created, dismissed = [], []
    monkeypatch.setattr(
        persistent_notification, "async_create",
        lambda *args, **kwargs: created.append((args, kwargs)))
    monkeypatch.setattr(
        persistent_notification, "async_dismiss",
        lambda *args, **kwargs: dismissed.append((args, kwargs)))

    adapter._sync_compatibility_notification()

    assert created
    assert created[0][1]["notification_id"] == (
        "meross_local_cloud_profile_engine_update")

    adapter.registry.requires_integration_update = False
    adapter._sync_compatibility_notification()

    assert dismissed


async def test_legacy_engine_profile_does_not_request_integration_update(
        hass, monkeypatch):
    from homeassistant.components import persistent_notification

    coordinator = SimpleNamespace(
        config_entry_id="entry-1",
        client=object(),
        http_api_endpoint="https://broker:2004",
        credentials=SimpleNamespace(token="t"),
        mqtt_ssl_context=object(),
    )
    adapter = BrokerProfileAdapter(hass, coordinator)
    adapter.registry = ProfileRegistry.from_catalog({
        "schema_version": 2,
        "revision": "legacy",
        "engine": {"version": ENGINE_VERSION, "modules": []},
        "profiles": [{
            "id": "legacy",
            "version": "1",
            "requires_engine": "<2.8",
            "source": "bundled",
            "hash": "h",
            "profile": {
                "schema_version": 2,
                "profile": {
                    "id": "legacy",
                    "version": "1",
                    "requires_engine": "<2.8",
                },
                "match": {"type": ["x"]},
                "payloads": {},
                "entities": [{"key": "sw", "platform": "switch"}],
            },
        }],
    })
    created, dismissed = [], []
    monkeypatch.setattr(
        persistent_notification, "async_create",
        lambda *args, **kwargs: created.append((args, kwargs)))
    monkeypatch.setattr(
        persistent_notification, "async_dismiss",
        lambda *args, **kwargs: dismissed.append((args, kwargs)))

    adapter._sync_compatibility_notification()

    assert created == []
    assert dismissed


async def test_entity_listener_refreshes_after_discovery(hass):
    coordinator = SimpleNamespace(
        config_entry_id="entry-1",
        client=object(),
        http_api_endpoint="https://broker:2004",
        credentials=SimpleNamespace(token="t"),
        mqtt_ssl_context=object(),
    )
    adapter = BrokerProfileAdapter(hass, coordinator)
    calls = []
    remove = adapter.add_entity_listener(lambda: calls.append(True))

    adapter._notify_entity_refresh()
    assert calls == [True]
    remove()
    adapter._notify_entity_refresh()
    assert calls == [True]


# --- Issue #215: startup digest ingestion (ToggleX + Light) -------------------

def startup_payload(onoff=1, with_digest=True):
    """MSS305 descriptor whose System.All digest carries the relay state."""
    all_payload = {
        "system": {
            "hardware": {
                "type": "mss305", "subType": "un", "version": "8.0.0",
                "uuid": "u1", "macAddress": "AA:BB:CC:DD:EE:FF",
            },
            "firmware": {"version": "8.3.6"},
            "online": {"status": 1},
        },
    }
    if with_digest:
        all_payload["digest"] = {"togglex": [{"channel": 0, "onoff": onoff}]}
    return {"all": all_payload, "ability": {"Appliance.Control.ToggleX": {}}}


def startup_light_payload():
    """MSL610 descriptor, mirroring the real-device simulator digest."""
    return {
        "all": {
            "system": {
                "hardware": {
                    "type": "msl610", "subType": "un", "version": "1.0.0",
                    "uuid": "u1", "macAddress": "AA:BB:CC:DD:EE:61",
                },
                "firmware": {"version": "1.0.0"},
                "online": {"status": 1},
            },
            "digest": {
                "light": {"capacity": 6, "channel": 0,
                          "temperature": 50, "luminance": 50},
                "togglex": [{"channel": 0, "onoff": 1, "lmTime": 1}],
            },
        },
        "ability": {"Appliance.Control.Light": {},
                    "Appliance.Control.ToggleX": {}},
    }


def startup_transport(body):
    class Transport(FakeTransport):
        async def async_describe(self, device_uuid, *, timeout=None):
            return DeviceDescriptor(body)
    return Transport


def startup_catalog(*profiles):
    return {
        "schema_version": 1,
        "revision": "abc",
        "profiles": [profile_entry(name) for name in profiles],
    }


MSS305_PROFILES = ("mss305", "mss305_v4", "mss305_v4s")


async def test_startup_digest_seeds_switch_on_during_probe():
    adapter = await run_adapter(
        startup_catalog(*MSS305_PROFILES),
        transport=startup_transport(startup_payload(onoff=1)))

    assert adapter.summary()["state"] == "connected"
    assert adapter.summary()["devices_matched"] == 1
    runtime = adapter.runtimes["u1"]
    assert runtime.profile.profile_id == "meross.mss305.v4s"
    assert runtime.entities["switch"].values["onoff"] == 1
    # Startup ingestion is not a device message: dispatch counters stay at 0.
    assert adapter.summary()["runtime_updates"] == 0
    assert adapter.summary()["runtime_messages"] == 0
    # The temporary capture mapping is always released.
    assert adapter._startup_digests == {}
    await adapter.async_stop()


async def test_startup_digest_seeds_switch_off_during_probe():
    adapter = await run_adapter(
        startup_catalog(*MSS305_PROFILES),
        transport=startup_transport(startup_payload(onoff=0)))

    runtime = adapter.runtimes["u1"]
    assert runtime.entities["switch"].values["onoff"] == 0
    await adapter.async_stop()


async def test_probe_without_digest_keeps_the_previous_behaviour():
    adapter = await run_adapter(
        startup_catalog(*MSS305_PROFILES),
        transport=startup_transport(startup_payload(with_digest=False)))

    runtime = adapter.runtimes["u1"]
    assert runtime.entities["switch"].values == {}
    assert adapter._startup_digests == {}
    await adapter.async_stop()


async def test_startup_digest_ignores_unmatched_devices():
    adapter = await run_adapter(
        startup_catalog("mrs100"),
        transport=startup_transport(startup_payload(onoff=1)))

    assert adapter.summary()["devices_matched"] == 0
    assert adapter.runtimes == {}
    assert adapter._startup_digests == {}
    await adapter.async_stop()


async def test_each_mss305_profile_shape_is_covered():
    """The ingestion works whichever MSS305 profile shape wins the match."""
    for profile in MSS305_PROFILES:
        adapter = await run_adapter(
            startup_catalog(profile),
            transport=startup_transport(startup_payload(onoff=1)))
        runtime = adapter.runtimes.get("u1")
        assert runtime is not None, profile
        assert runtime.entities["switch"].values["onoff"] == 1, profile
        await adapter.async_stop()


async def test_startup_digest_seeds_light_state_during_probe():
    """Option A étendue: the bulb starts with its real on/off + brightness + color_temp."""
    adapter = await run_adapter(
        startup_catalog("msl610"),
        transport=startup_transport(startup_light_payload()))

    assert adapter.summary()["state"] == "connected"
    runtime = adapter.runtimes["u1"]
    assert runtime.entities["light"].values == {
        "brightness": 50, "color_temp": 50, "onoff": 1}
    assert adapter.summary()["runtime_updates"] == 0
    assert adapter.summary()["runtime_messages"] == 0
    assert adapter._startup_digests == {}
    await adapter.async_stop()


def describe_catalog():
    """Minimal type-only profile used to observe matching independently."""
    return {
        "schema_version": 1,
        "revision": "abc",
        "profiles": [{
            "id": "test.describe",
            "version": "1",
            "hash": "describe-fixture",
            "profile": {
                "schema_version": 3,
                "profile": {
                    "id": "test.describe",
                    "version": "1",
                    "requires_engine": ">=2.6",
                },
                "match": {"type": ["mss310"]},
                "payloads": {},
                "entities": [],
            },
        }],
    }


def test_describe_classification_tolerates_legacy_mocks_and_bad_payloads():
    from custom_components.meross_local_cloud.broker_adapter import (
        _classify_descriptor,
    )

    legacy = _classify_descriptor(
        SimpleNamespace(ability={}), attempts=1, latency_ms=0)
    assert legacy == {
        "abilities_state": "abilities_empty",
        "source": "ability",
        "attempts": 1,
        "latency_ms": 0,
        "error_category": None,
    }
    missing = _classify_descriptor(
        SimpleNamespace(), attempts=1, latency_ms=0)
    assert missing["error_category"] == "ability_missing"

    class Broken:
        @property
        def payload(self):
            raise ValueError("secret-payload")

    report = _classify_descriptor(Broken(), attempts=1, latency_ms=0)
    assert report["abilities_state"] == "abilities_failed"
    assert report["error_category"] == "ability_invalid"
    assert "secret-payload" not in str(report)


async def test_describe_probe_reports_ok_attempts_latency_and_copy(monkeypatch):
    from custom_components.meross_local_cloud import broker_adapter as module

    ticks = iter([10.0, 10.125])
    monkeypatch.setattr(
        module, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    frames = []

    class Transport(FakeTransport):
        async def async_describe(self, device_uuid, *, timeout=None):
            frames.extend(("System.All", "System.Ability"))
            return DeviceDescriptor(MSS310_PAYLOAD)

    adapter = await run_adapter(describe_catalog(), transport=Transport)

    expected = {
        "abilities_state": "abilities_ok",
        "source": "ability",
        "attempts": 1,
        "latency_ms": 125,
        "error_category": None,
    }
    assert adapter.describe_diagnostics("u1") == expected
    assert frames == ["System.All", "System.Ability"]
    assert adapter.descriptors["u1"]["abilities"] == [
        "Appliance.Control.ToggleX"]
    assert adapter.summary()["devices_matched"] == 1

    copied = adapter.describe_diagnostics("u1")
    copied["attempts"] = 99
    assert adapter.describe_diagnostics("u1") == expected

    await adapter.async_stop()
    assert adapter.describe_diagnostics("u1") is None


async def test_describe_probe_payload_states_keep_current_matching():
    cases = [
        ("empty", {}, "abilities_empty", "ability", None, []),
        ("missing", None, "abilities_failed", None, "ability_missing", []),
        (
            "invalid", ["Appliance.Control.ToggleX"], "abilities_failed",
            None, "ability_invalid", ["Appliance.Control.ToggleX"],
        ),
    ]
    for name, ability, state, source, category, expected_abilities in cases:
        body = copy.deepcopy(MSS310_PAYLOAD)
        if ability is None:
            body.pop("ability", None)
        else:
            body["ability"] = ability

        adapter = await run_adapter(
            describe_catalog(), transport=startup_transport(body))
        report = adapter.describe_diagnostics("u1")

        assert report["abilities_state"] == state, name
        assert report["source"] == source, name
        assert report["error_category"] == category, name
        assert report["attempts"] == 1, name
        assert isinstance(report["latency_ms"], int), name
        assert report["latency_ms"] >= 0, name
        assert adapter.descriptors["u1"]["abilities"] == expected_abilities, name
        assert adapter.summary()["devices_matched"] == 1, name
        await adapter.async_stop()


async def test_describe_probe_call_failures_stay_outside_matching():
    from custom_components.meross_local_cloud import broker_adapter as module

    errors = [
        (TimeoutError("secret-timeout"), "timeout", 4),
        (RuntimeError("secret-runtime"), "describe_error", 1),
    ]
    for error, category, expected_attempts in errors:
        calls = []

        class Transport(FakeTransport):
            async def async_describe(self, device_uuid, *, timeout=None):
                calls.append((device_uuid, timeout))
                raise error

        with patch.object(module, "_describe_sleep", AsyncMock()) as sleep:
            adapter = await run_adapter(describe_catalog(), transport=Transport)
        report = adapter.describe_diagnostics("u1")

        assert report["abilities_state"] == "abilities_failed"
        assert report["source"] is None
        assert report["error_category"] == category
        assert report["attempts"] == expected_attempts
        assert isinstance(report["latency_ms"], int)
        assert report["latency_ms"] >= 0
        assert calls == [
            ("u1", timeout) for timeout in (
                (15.0, 30.0, 30.0, 30.0)[:expected_attempts])]
        assert sleep.await_count == expected_attempts - 1
        assert "u1" not in adapter.descriptors
        assert adapter._undescribed == {"u1"}
        assert adapter.summary()["devices_matched"] == 0
        assert adapter.runtimes == {}
        assert "secret" not in str(report)
        await adapter.async_stop()


async def test_describe_probe_reprobe_after_publication_is_refused():
    adapter = await run_adapter(sign_catalog(describe_catalog()))
    before = adapter.describe_diagnostics("u1")
    descriptors = dict(adapter.descriptors)

    await adapter.async_start()

    assert adapter.state == "connected"
    assert adapter._generation_published is True
    assert adapter.describe_diagnostics("u1") == before
    assert adapter.descriptors == descriptors
    assert adapter.describe_diagnostics("u2") is None
    await adapter.async_stop()


def test_describe_timeout_classification_follows_only_cause_chain():
    from custom_components.meross_local_cloud import broker_adapter as module
    from custom_components.meross_local_cloud.vendor.merossclient.exceptions import (
        MerossTransportError,
    )

    direct = TimeoutError()
    wrapped = MerossTransportError("wrapped")
    wrapped.__cause__ = direct
    context_only = RuntimeError("context only")
    context_only.__context__ = TimeoutError()
    cycle_a = RuntimeError("a")
    cycle_b = TimeoutError("b")
    cycle_a.__cause__ = cycle_b
    cycle_b.__cause__ = cycle_a

    assert module._is_timeout_error(direct)
    assert module._is_timeout_error(wrapped)
    assert module._is_timeout_error(cycle_a)
    assert not module._is_timeout_error(context_only)
    assert not module._is_timeout_error(RuntimeError("other"))


def test_describe_budget_uses_unique_device_count_and_never_zero_timeout():
    from custom_components.meross_local_cloud import broker_adapter as module

    expected = {0: 0.0, 1: 120.6, 4: 120.6, 5: 241.2, 8: 241.2}
    for count, budget in expected.items():
        assert abs(module._describe_budget(count) - budget) < 1e-9


async def run_retry_case(random_value, side_effect):
    from custom_components.meross_local_cloud import broker_adapter as module

    clock = [1000.0]
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)
        clock[0] += delay

    transport = FakeTransport()
    transport.async_describe = AsyncMock(side_effect=side_effect)
    with patch.object(module, "_describe_sleep", side_effect=fake_sleep), \
            patch.object(module, "_describe_random", return_value=random_value), \
            patch.object(module, "_describe_monotonic", side_effect=lambda: clock[0]):
        adapter = await run_adapter(describe_catalog(), transport=lambda: transport)
    return adapter, transport, sleeps


async def test_describe_success_after_retry_reports_attempts_and_backoff_latency():
    adapter, transport, sleeps = await run_retry_case(0.5, [
        TimeoutError(), DeviceDescriptor(MSS310_PAYLOAD)])

    report = adapter._describe_reports["u1"]
    assert transport.async_describe.await_count == 2
    assert [call.kwargs["timeout"]
            for call in transport.async_describe.await_args_list] == [15.0, 30.0]
    assert sleeps == [1.0]
    assert report == {
        "abilities_state": "abilities_ok",
        "source": "ability",
        "attempts": 2,
        "latency_ms": 1000,
        "error_category": None,
    }


async def test_describe_exhaustion_uses_four_calls_and_maximum_jitter():
    adapter, transport, sleeps = await run_retry_case(1.0, [
        TimeoutError(), TimeoutError(), TimeoutError(), TimeoutError()])

    report = adapter._describe_reports["u1"]
    assert transport.async_describe.await_count == 4
    assert [call.kwargs["timeout"]
            for call in transport.async_describe.await_args_list] == [
                15.0, 30.0, 30.0, 30.0]
    assert len(sleeps) == 3
    assert all(abs(actual - expected) < 1e-9 for actual, expected in zip(
        sleeps, [1.2, 3.6, 10.8]))
    assert report["attempts"] == 4
    assert report["latency_ms"] == 15600
    assert report["abilities_state"] == "abilities_failed"
    assert report["error_category"] == "timeout"
    assert adapter.descriptors == {}


async def test_describe_backoff_honours_minimum_jitter():
    adapter, transport, sleeps = await run_retry_case(0.0, [
        TimeoutError(), TimeoutError(), TimeoutError(), TimeoutError()])

    assert transport.async_describe.await_count == 4
    assert len(sleeps) == 3
    assert all(abs(actual - expected) < 1e-9 for actual, expected in zip(
        sleeps, [0.8, 2.4, 7.2]))
    assert abs(adapter._describe_reports["u1"]["latency_ms"] - 10400) <= 1


async def test_describe_deduplicates_first_occurrence_and_includes_offline_devices():
    first = SimpleNamespace(uuid="u1", dev_name="first", online=False)
    duplicate = SimpleNamespace(uuid="u1", dev_name="duplicate", online=True)
    missing_online = SimpleNamespace(uuid="u2", dev_name="second")
    transport = FakeTransport()
    transport.async_describe = AsyncMock(
        side_effect=lambda device_uuid, *, timeout=None: DeviceDescriptor(
            MSS310_PAYLOAD))

    adapter = await run_adapter(
        describe_catalog(), transport=lambda: transport,
        devices=[first, duplicate, missing_online])

    assert transport.async_describe.await_count == 2
    assert {call.args[0]
            for call in transport.async_describe.await_args_list} == {"u1", "u2"}
    assert adapter.descriptors["u1"]["name"] == "first"
    assert adapter.device_online == {"u1": False, "u2": False}
    assert set(adapter._describe_reports) == {"u1", "u2"}


async def test_describe_worker_pool_is_capped_at_four_and_uuid_attempts_are_sequential():
    active = 0
    maximum_active = 0
    active_by_uuid = {}
    maximum_by_uuid = {}

    class ConcurrentTransport(FakeTransport):
        async def async_describe(self, device_uuid, *, timeout=None):
            nonlocal active, maximum_active
            active += 1
            maximum_active = max(maximum_active, active)
            current = active_by_uuid.get(device_uuid, 0) + 1
            active_by_uuid[device_uuid] = current
            maximum_by_uuid[device_uuid] = max(
                maximum_by_uuid.get(device_uuid, 0), current)
            await asyncio.sleep(0)
            active_by_uuid[device_uuid] -= 1
            active -= 1
            return DeviceDescriptor(MSS310_PAYLOAD)

    devices = [SimpleNamespace(uuid=f"u{index}") for index in range(10)]
    adapter = await run_adapter(
        describe_catalog(), transport=ConcurrentTransport, devices=devices)

    assert maximum_active == 4
    assert maximum_by_uuid == {f"u{index}": 1 for index in range(10)}
    assert len(adapter._describe_reports) == 10


async def test_describe_cancellation_is_not_retried():
    from custom_components.meross_local_cloud import broker_adapter as module

    transport = FakeTransport()
    transport.async_describe = AsyncMock(side_effect=asyncio.CancelledError())
    with patch.object(module, "_describe_sleep", AsyncMock()) as sleep:
        try:
            await run_adapter(describe_catalog(), transport=lambda: transport)
        except asyncio.CancelledError:
            pass
        else:
            raise AssertionError("cancellation must propagate")

    assert transport.async_describe.await_count == 1
    sleep.assert_not_awaited()


async def test_global_worker_cancellation_preserves_only_completed_reports():
    adapter = BrokerProfileAdapter(SimpleNamespace(loop=None), coordinator())
    blocked_started = asyncio.Event()

    class Transport:
        async def async_describe(self, device_uuid, *, timeout=None):
            if device_uuid == "u2":
                blocked_started.set()
                await asyncio.Event().wait()
            return DeviceDescriptor(MSS310_PAYLOAD)

        async def async_stop(self):
            return None

    adapter._transport = Transport()
    task = asyncio.create_task(adapter._async_describe_devices([
        SimpleNamespace(uuid="u1", dev_name="done", online=True),
        SimpleNamespace(uuid="u2", dev_name="blocked", online=True),
    ]))
    await blocked_started.wait()
    for _ in range(20):
        if "u1" in adapter.descriptors:
            break
        await asyncio.sleep(0)
    assert "u1" in adapter.descriptors
    assert "u1" in adapter._describe_reports

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    else:
        raise AssertionError("global cancellation must propagate")
    assert "u2" in adapter._describe_pending
    assert "u2" not in adapter._describe_reports

    await adapter._async_rollback_generation(external_stop=False)

    assert set(adapter._describe_reports) == {"u1"}
    assert adapter._describe_pending == set()
    assert adapter.descriptors == {}
    assert adapter.runtimes == {}


def _adapter_for_returned_descriptor(descriptor):
    adapter = BrokerProfileAdapter.__new__(BrokerProfileAdapter)
    adapter._transport = SimpleNamespace(
        async_describe=AsyncMock(return_value=descriptor))
    adapter._describe_pending = set()
    adapter._describe_reports = {}
    adapter._undescribed = set()
    adapter.descriptors = {}
    adapter._startup_digests = {}
    return adapter


async def test_non_iterable_returned_ability_preserves_invalid_classification():
    for ability in (123, None):
        descriptor = SimpleNamespace(
            payload={"ability": ability}, ability=ability,
            type="mss310", subType="un", fw_version="3.0.0",
            macAddress="AA:BB:CC:DD:EE:FF", is_hub=False,
            channels=(0,), digest={},
        )
        adapter = _adapter_for_returned_descriptor(descriptor)

        await adapter._async_describe_device(
            SimpleNamespace(uuid="u1", dev_name="device", online=True))

        report = adapter._describe_reports["u1"]
        assert report["abilities_state"] == "abilities_failed"
        assert report["source"] is None
        assert report["attempts"] == 1
        assert isinstance(report["latency_ms"], int)
        assert report["latency_ms"] >= 0
        assert report["error_category"] == "ability_invalid"
        assert adapter._undescribed == {"u1"}
        assert adapter.descriptors == {}
        assert adapter._describe_pending == set()
        assert adapter._transport.async_describe.await_count == 1


async def test_other_descriptor_construction_errors_remain_describe_error():
    class BrokenDescriptor:
        payload = {"ability": {"Appliance.Control.ToggleX": {}}}
        ability = payload["ability"]
        subType = "un"
        fw_version = "3.0.0"
        macAddress = "AA:BB:CC:DD:EE:FF"
        is_hub = False
        channels = (0,)
        digest = {}

        @property
        def type(self):
            raise RuntimeError("broken type")

    adapter = _adapter_for_returned_descriptor(BrokenDescriptor())
    await adapter._async_describe_device(
        SimpleNamespace(uuid="u1", dev_name="device", online=True))

    report = adapter._describe_reports["u1"]
    assert report["abilities_state"] == "abilities_failed"
    assert report["error_category"] == "describe_error"
    assert report["attempts"] == 1
    assert adapter._undescribed == {"u1"}
    assert adapter.descriptors == {}
    assert adapter._transport.async_describe.await_count == 1


async def test_classification_argument_failure_is_isolated_without_unbound_report():
    from custom_components.meross_local_cloud import broker_adapter as module

    ability = {"Appliance.Control.ToggleX": {}}
    descriptor = SimpleNamespace(
        payload={"ability": ability}, ability=ability,
        type="mss310", subType="un", fw_version="3.0.0",
        macAddress="AA:BB:CC:DD:EE:FF", is_hub=False,
        channels=(0,), digest={},
    )
    adapter = _adapter_for_returned_descriptor(descriptor)

    with patch.object(
            module, "_describe_monotonic",
            Mock(side_effect=[0.0, RuntimeError("clock failure")])):
        await adapter._async_describe_device(
            SimpleNamespace(uuid="u1", dev_name="device", online=True))

    report = adapter._describe_reports["u1"]
    assert report["error_category"] == "describe_error"
    assert report["latency_ms"] == 0
    assert report["attempts"] == 1
    assert adapter._undescribed == {"u1"}
    assert adapter._describe_pending == set()
    assert adapter._transport.async_describe.await_count == 1


async def test_independent_construction_error_precedes_invalid_ability_category():
    class BothBadDescriptor:
        payload = {"ability": 123}
        ability = 123
        subType = "un"
        fw_version = "3.0.0"
        macAddress = "AA:BB:CC:DD:EE:FF"
        is_hub = False
        channels = (0,)
        digest = {}

        @property
        def type(self):
            raise RuntimeError("independent type failure")

    adapter = _adapter_for_returned_descriptor(BothBadDescriptor())
    await adapter._async_describe_device(
        SimpleNamespace(uuid="u1", dev_name="device", online=True))

    report = adapter._describe_reports["u1"]
    assert report["error_category"] == "describe_error"
    assert report["error_category"] != "ability_invalid"
    assert adapter._undescribed == {"u1"}
    assert adapter.descriptors == {}
    assert adapter._transport.async_describe.await_count == 1


async def test_handler_clock_failure_still_writes_report_and_cleans_pending():
    from custom_components.meross_local_cloud import broker_adapter as module

    descriptor = SimpleNamespace(
        payload={"ability": 123}, ability=123,
        type="mss310", subType="un", fw_version="3.0.0",
        macAddress="AA:BB:CC:DD:EE:FF", is_hub=False,
        channels=(0,), digest={},
    )
    adapter = _adapter_for_returned_descriptor(descriptor)

    with patch.object(
            module, "_describe_monotonic",
            Mock(side_effect=[0.0, 0.1, RuntimeError("handler clock")])):
        await adapter._async_describe_device(
            SimpleNamespace(uuid="u1", dev_name="device", online=True))

    report = adapter._describe_reports["u1"]
    assert report["error_category"] == "ability_invalid"
    assert report["latency_ms"] == 0
    assert report["attempts"] == 1
    assert adapter._undescribed == {"u1"}
    assert adapter._describe_pending == set()
    assert adapter.descriptors == {}
    assert adapter._transport.async_describe.await_count == 1


async def test_subdevice_exception_keeps_cloud_runtime_with_healthy_templates():
    entry = profile_entry("msh300_v4")
    entry["profile"]["subdevices"][2]["exceptions"] = {}

    adapter = await run_adapter({
        "schema_version": 1,
        "revision": "abc",
        "profiles": [entry],
    }, FakeHubTransport)

    summary = adapter.summary()
    expected = (f"{entry['id']}: subdevice[2]"
                ".exceptions is not supported")
    assert summary["state"] == "connected"
    assert summary["devices_matched"] == 1
    assert summary["compile_errors"] == [expected]
    assert summary["subdevices_matched"] == 1
    assert summary["subdevices_unmatched"] == 0
    assert "u1" in adapter.runtimes

    runtime = adapter.runtimes["u1"]
    assert "online" in runtime.profile.entities
    assert len(runtime.profile.subdevices) == 6
    assert "subdevice:2" not in {
        template.uid for template in runtime.profile.subdevices}

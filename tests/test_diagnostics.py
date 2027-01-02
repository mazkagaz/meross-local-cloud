import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meross_local_cloud.broker_devices import BrokerDeviceInfo
from custom_components.meross_local_cloud.broker_http import BrokerCredentials
from custom_components.meross_local_cloud.common import (
    BROKER_ADAPTER,
    CONF_CA_PEM,
    CONF_HTTP_ENDPOINT,
    CONF_OVERRIDE_MQTT_ENDPOINT,
    CONF_STORED_CREDS,
    DEVICE_LIST_COORDINATOR,
    DOMAIN,
)
from custom_components.meross_local_cloud.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.meross_local_cloud.profiles.models import (
    CompiledProfile,
    EntitySpec,
    SubDeviceTemplate,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _describe_report(**overrides):
    report = {
        "abilities_state": "abilities_ok",
        "source": "ability",
        "attempts": 1,
        "latency_ms": 12,
        "error_category": None,
    }
    report.update(overrides)
    return report


async def test_diagnostics_redacts_secrets(hass, ca_pem):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_OVERRIDE_MQTT_ENDPOINT: "10.0.0.5:2001",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {
                "token": "secret-token",
                "key": "secret-key",
                "password": "secret-password",
                "user_email": "local-user",
                "user_id": "1",
            },
        },
    )
    entry.add_to_hass(hass)

    device = BrokerDeviceInfo(
        uuid="uuid-1", name="volet", device_type="mrs100",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(
        data={"uuid-1": device},
        _mqtt_ssl_context_verified=object())
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        "TLS_INFO": {
            "http_verified": True,
            "mqtt_verified": True,
            "http_host": "10.0.0.5",
            "mqtt_host": "10.0.0.5",
            "http_check_hostname": True,
            "mqtt_check_hostname": True,
            "server": {
                "subject": "CN=Broker",
                "hostnames": ["10.0.0.5", "homeassistant.local"],
            },
        },
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    creds = result["entry"]["stored_credentials"]
    assert creds["token"] == "**REDACTED**"
    assert creds["key"] == "**REDACTED**"
    assert creds["password"] == "**REDACTED**"
    assert creds["user_email"] == "**REDACTED**"
    assert creds["user_id"] == "**REDACTED**"

    assert result["tls"]["ca"]["valid_ca"] is True
    assert len(result["tls"]["ca"]["fingerprint"]) == 64
    assert result["tls"]["server"]["hostnames"] == [
        "10.0.0.5", "homeassistant.local"]
    assert result["tls"]["http"]["check_hostname"] is True
    assert result["tls"]["mqtt"]["verified_context"] is True
    assert result["devices"][0]["uuid"] == "uuid-1"
    assert result["profile_backend"] is None


async def test_diagnostics_export_never_contains_credentials(hass, ca_pem):
    """The whole exported payload must not contain any credential value."""
    secrets = {
        "token": "leak-token-9f3a",
        "key": "leak-key-9f3a",
        "password": "leak-password-9f3a",
        "issued_on": "leak-issued-on-9f3a",
        "user_email": "leak-user@example.invalid",
        "user_id": "leak-user-id-9f3a",
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: dict(secrets),
        },
    )
    entry.add_to_hass(hass)
    hass.data[DOMAIN] = {}

    result = await async_get_config_entry_diagnostics(hass, entry)
    payload = json.dumps(result, sort_keys=True)

    for value in secrets.values():
        assert value not in payload
    assert payload.count("**REDACTED**") == len(secrets)


async def test_diagnostics_redacts_the_real_stored_credentials(hass, ca_pem):
    """The entry stores BrokerCredentials.as_dict(); no secret may leak."""
    creds = BrokerCredentials(
        token="real-token-9f3a",
        key="real-key-9f3a",
        user_id="real-user-id-9f3a",
        user_email="real-user@example.invalid",
        domain="https://10.0.0.5:2004",
        mqtt_domain="10.0.0.5:2001",
        issued_on=datetime.now(timezone.utc),
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: creds.as_dict(),
        },
    )
    entry.add_to_hass(hass)
    hass.data[DOMAIN] = {}

    result = await async_get_config_entry_diagnostics(hass, entry)
    stored = result["entry"]["stored_credentials"]

    for field in ("token", "key", "user_id", "user_email", "issued_on"):
        assert stored[field] == "**REDACTED**"
    assert stored["domain"] == "https://10.0.0.5:2004"
    assert stored["mqtt_domain"] == "10.0.0.5:2001"

    payload = json.dumps(result, sort_keys=True)
    for value in (creds.token, creds.key, creds.user_id, creds.user_email,
                  creds.issued_on.isoformat()):
        assert value not in payload


async def test_diagnostics_reports_clock_observation(hass, ca_pem):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    adapter = SimpleNamespace(
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda uuid: {
            "state": "warning", "sync_owner": "broker",
            "timestamp_usable": True, "offset_s": 3.0,
        },
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["devices"][0]["clock"]["state"] == "warning"
    assert result["devices"][0]["clock"]["sync_owner"] == "broker"


async def test_diagnostics_reports_the_profile_backend(hass, ca_pem):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="volet", device_type="mrs100",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    adapter = SimpleNamespace(summary=lambda: {
        "state": "connected", "devices_matched": 1})
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["devices"] == [{
        "name": "volet",
        "uuid": "uuid-1",
        "type": "mrs100",
        "firmware_version": "7.6.20",
        "hardware_version": "7.0.0",
        "online": "ONLINE",
    }]
    assert result["profile_backend"] == {
        "state": "connected", "devices_matched": 1}


async def test_diagnostics_reports_session_expiry(hass, ca_pem):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    expires = datetime(2027, 6, 23, 3, 14, 42, tzinfo=timezone.utc)
    idle = datetime(2027, 6, 30, 3, 14, 42, tzinfo=timezone.utc)
    coordinator = SimpleNamespace(
        data={},
        session_expires_at=expires,
        session_idle_expires_at=idle,
    )
    hass.data[DOMAIN] = {DEVICE_LIST_COORDINATOR: coordinator}

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["session"] == {
        "expires_at": "2027-06-23T03:14:42+00:00",
        "idle_expires_at": "2027-06-30T03:14:42+00:00",
    }


async def test_diagnostics_session_expiry_unknown_stays_null(hass, ca_pem):
    """Unknown expiry (old broker, endpoint in error): stable null values."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: SimpleNamespace(data={}),
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["session"] == {"expires_at": None, "idle_expires_at": None}


def _adapter_with_compiled_profile(abilities, exceptions, uuid="uuid-1",
                                   effective_abilities=None,
                                   abilities_unknown=False):
    """Build an adapter mock exposing a compiled runtime for ``uuid``."""
    compiled = SimpleNamespace(
        abilities=tuple(abilities),
        effective_abilities=tuple(
            abilities if effective_abilities is None else effective_abilities),
        abilities_unknown=abilities_unknown,
        exceptions=tuple(exceptions))
    runtime = SimpleNamespace(profile=compiled)
    return SimpleNamespace(
        runtimes={uuid: runtime},
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
    )


async def test_diagnostics_exports_compiled_profile(hass, ca_pem):
    """A device with a compiled runtime exports its abilities/exceptions."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    adapter = _adapter_with_compiled_profile(
        abilities=["Appliance.Control.ToggleX"],
        effective_abilities=["Appliance.Control.ToggleX",
                             "Appliance.Control.ElectricityX"],
        exceptions=[{
            "kind": "ability", "target": "Appliance.Control.ElectricityX",
            "action": "add", "reason": "fixture", "applied": True,
        }],
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    profile = result["devices"][0]["profile"]
    # Raw caller-supplied compiler input exported as-is.
    assert isinstance(profile["abilities"], list)
    assert profile["abilities"] == ["Appliance.Control.ToggleX"]
    # Effective set (after exceptions) exported additively.
    assert profile["effective_abilities"] == [
        "Appliance.Control.ToggleX", "Appliance.Control.ElectricityX"]
    assert profile["abilities_unknown"] is False
    assert isinstance(profile["exceptions"], list)
    assert isinstance(profile["exceptions"][0], dict)
    assert profile["exceptions"][0]["target"] == "Appliance.Control.ElectricityX"
    assert profile["exceptions"][0]["applied"] is True


async def test_diagnostics_profile_export_absent_without_compiled_runtime(
        hass, ca_pem):
    """A device without a compiled runtime exposes no "profile" key."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    adapter = SimpleNamespace(
        runtimes={},
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert "profile" not in result["devices"][0]


@pytest.mark.parametrize(
    "runtime_present", [False, True],
    ids=["without-runtime", "with-runtime"])
async def test_diagnostics_never_reads_adapter_descriptors(
        hass, ca_pem, runtime_present):
    """The deferred unmatched raw export must not read adapter.descriptors."""
    class Adapter(SimpleNamespace):
        @property
        def descriptors(self):
            raise AssertionError("diagnostics read adapter.descriptors")

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    runtimes = {}
    if runtime_present:
        runtimes = {
            "uuid-1": SimpleNamespace(
                profile=CompiledProfile(
                    profile_id="test", version="1", schema_version=4,
                    abilities=("Appliance.Control.ToggleX",))),
        }
    adapter = Adapter(
        runtimes=runtimes,
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    device_result = result["devices"][0]
    if runtime_present:
        assert device_result["profile"]["abilities"] == [
            "Appliance.Control.ToggleX"]
    else:
        assert "profile" not in device_result


async def test_diagnostics_profile_export_tolerates_adapter_without_runtimes(
        hass, ca_pem):
    """Adapters/mocks without a "runtimes" attribute are tolerated."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    adapter = SimpleNamespace(
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
    )  # deliberately no "runtimes" attribute
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert "profile" not in result["devices"][0]
    assert result["devices"][0]["uuid"] == "uuid-1"


async def test_diagnostics_compiled_profile_export_is_json_safe_and_redacted(
        hass, ca_pem):
    """Populated profile export stays JSON-serializable and credential-free."""
    secrets = {
        "token": "leak-token-9f3a",
        "key": "leak-key-9f3a",
        "password": "leak-password-9f3a",
        "user_email": "leak-user@example.invalid",
        "user_id": "leak-user-id-9f3a",
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: dict(secrets),
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    compiled = CompiledProfile(
        profile_id="test", version="1", schema_version=4,
        abilities=("Appliance.Control.ToggleX",),
        effective_abilities=("Appliance.Control.ToggleX",
                             "Appliance.Control.ElectricityX"),
        modules=("meross.cover@2",),
        exceptions=({
            "kind": "ability", "target": "Appliance.Control.ElectricityX",
            "action": "add", "reason": "fixture",
            "evidence": {"kind": "test", "id": "x"}, "applied": True,
            "record_version": 2,
            "module_validation": {
                "status": "valid", "reason": None,
                "entities": [{"key": "cover", "status": "present"}],
            },
        },),
        entities={
            "cover": EntitySpec(
                uid="cover:cover", key="cover", platform="cover",
                quirks=({"name": "calibration", "version": "1"},),
                capabilities={"onoff": {"type": "integer"}},
            ),
        },
        subdevices=(
            SubDeviceTemplate(
                uid="subdevice:0", name="mts100",
                entities={
                    "climate": EntitySpec(
                        uid="climate:climate", key="climate",
                        platform="climate",
                        capabilities={"mode": {"type": "string"}},
                    ),
                },
            ),
        ),
    )
    adapter = _adapter_with_model_profile(compiled)
    retry_report = _describe_report(
        abilities_state="abilities_failed", source=None, attempts=4,
        latency_ms=120600, error_category="timeout")
    adapter.describe_diagnostics = lambda device_uuid: {
        **retry_report,
        "raw_error": secrets["token"],
    }
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)
    payload = json.dumps(result, sort_keys=True)

    # The populated export is present and JSON-safe (lists/dicts/bool).
    profile = result["devices"][0]["profile"]
    assert profile["abilities"] == ["Appliance.Control.ToggleX"]
    assert profile["effective_abilities"] == [
        "Appliance.Control.ToggleX", "Appliance.Control.ElectricityX"]
    assert profile["abilities_unknown"] is False
    assert isinstance(profile["exceptions"], list)
    assert profile["exceptions"][0]["record_version"] == 2
    assert profile["exceptions"][0]["module_validation"] == {
        "status": "valid", "reason": None,
        "entities": [{"key": "cover", "status": "present"}],
    }
    assert "used_by" not in profile["exceptions"][0]
    assert profile["modules"] == ["meross.cover@2"]
    assert profile["entities"]["cover"]["quirks"] == [
        {"name": "calibration", "version": "1"}]
    assert profile["entities"]["cover"]["capabilities"] == {
        "onoff": {"type": "integer"}}
    assert profile["subdevices"]["subdevice:0"]["name"] == "mts100"
    assert profile["subdevices"]["subdevice:0"]["entities"]["climate"][
        "capabilities"] == {"mode": {"type": "string"}}
    assert result["devices"][0]["describe"] == retry_report
    assert result["devices"][0]["describe"]["attempts"] == 4
    assert "raw_error" not in result["devices"][0]["describe"]
    # No credential value leaks anywhere in the full payload.
    for value in secrets.values():
        assert value not in payload


async def test_diagnostics_export_distinguishes_unknown_abilities(hass, ca_pem):
    """A manual mock flag is serialized; it proves no compiler/device origin."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={"uuid-1": device})
    # Manual construction: this proves flag serialization, not its provenance.
    adapter = _adapter_with_compiled_profile(
        abilities=[],
        effective_abilities=["Appliance.Control.ElectricityX"],
        abilities_unknown=True,
        exceptions=[],
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    profile = result["devices"][0]["profile"]
    assert profile["abilities"] == []
    assert profile["abilities_unknown"] is True
    assert profile["effective_abilities"] == ["Appliance.Control.ElectricityX"]
    assert profile["exceptions"] == []


def _adapter_with_model_profile(compiled, uuid="uuid-1"):
    """Build an adapter mock exposing a real compiled profile for ``uuid``."""
    runtime = SimpleNamespace(profile=compiled)
    return SimpleNamespace(
        runtimes={uuid: runtime},
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
    )


async def _exported_profile(hass, ca_pem, adapter, uuid="uuid-1"):
    """Return the exported "profile" mapping for a device with ``adapter``."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    device = BrokerDeviceInfo(
        uuid=uuid, name="prise", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={uuid: device})
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }
    result = await async_get_config_entry_diagnostics(hass, entry)
    return result["devices"][0]["profile"]


async def test_diagnostics_exports_modules_and_entity_details(hass, ca_pem):
    compiled = CompiledProfile(
        profile_id="test", version="1", schema_version=4,
        modules=("meross.cover@2",),
        entities={
            "cover": EntitySpec(
                uid="cover:cover", key="cover", platform="cover",
                quirks=({"name": "calibration", "version": "1"},),
                capabilities={"onoff": {"type": "integer", "values": [0, 1]}},
            ),
            "empty": EntitySpec(
                uid="empty:empty", key="empty", platform="switch"),
        },
    )
    profile = await _exported_profile(
        hass, ca_pem, _adapter_with_model_profile(compiled))

    assert profile["modules"] == ["meross.cover@2"]
    assert profile["entities"] == {
        "cover": {
            "quirks": [{"name": "calibration", "version": "1"}],
            "capabilities": {"onoff": {"type": "integer", "values": [0, 1]}},
        }
    }
    assert "empty" not in profile["entities"]


async def test_diagnostics_entity_details_omit_empty_fields(hass, ca_pem):
    compiled = CompiledProfile(
        profile_id="test", version="1", schema_version=4,
        entities={
            "quirks_only": EntitySpec(
                uid="q:q", key="quirks_only", platform="switch",
                quirks=({"name": "q"},)),
            "caps_only": EntitySpec(
                uid="c:c", key="caps_only", platform="switch",
                capabilities={"onoff": {"type": "integer"}}),
            "none_caps": EntitySpec(
                uid="n:n", key="none_caps", platform="switch",
                capabilities=None, quirks=()),
        },
    )
    profile = await _exported_profile(
        hass, ca_pem, _adapter_with_model_profile(compiled))

    assert profile["entities"]["quirks_only"] == {"quirks": [{"name": "q"}]}
    assert profile["entities"]["caps_only"] == {
        "capabilities": {"onoff": {"type": "integer"}}}
    assert "none_caps" not in profile["entities"]


async def test_diagnostics_details_keys_absent_when_nothing_rich(hass, ca_pem):
    compiled = CompiledProfile(
        profile_id="test", version="1", schema_version=4,
        entities={"empty": EntitySpec(
            uid="e:e", key="empty", platform="switch")},
    )
    profile = await _exported_profile(
        hass, ca_pem, _adapter_with_model_profile(compiled))

    assert profile["modules"] == []
    assert "entities" not in profile
    assert "subdevices" not in profile


async def test_diagnostics_exports_subdevice_entities(hass, ca_pem):
    compiled = CompiledProfile(
        profile_id="test", version="1", schema_version=4,
        subdevices=(
            SubDeviceTemplate(
                uid="subdevice:0", name="mts100",
                entities={
                    "climate": EntitySpec(
                        uid="climate:climate", key="climate",
                        platform="climate",
                        capabilities={"mode": {"type": "string"}},
                    ),
                },
            ),
            SubDeviceTemplate(
                uid="subdevice:1", name="ms130",
                entities={
                    "humidity": EntitySpec(
                        uid="h:h", key="humidity", platform="humidifier"),
                },
            ),
        ),
    )
    profile = await _exported_profile(
        hass, ca_pem, _adapter_with_model_profile(compiled))

    assert profile["subdevices"] == {
        "subdevice:0": {
            "name": "mts100",
            "entities": {
                "climate": {"capabilities": {"mode": {"type": "string"}}},
            },
        }
    }
    assert "subdevice:1" not in profile["subdevices"]


async def test_diagnostics_mock_without_compiled_details_is_tolerated(
        hass, ca_pem):
    adapter = _adapter_with_compiled_profile(
        abilities=["Appliance.Control.ToggleX"],
        exceptions=[],
    )
    profile = await _exported_profile(hass, ca_pem, adapter)

    assert profile["modules"] == []
    assert "entities" not in profile
    assert "subdevices" not in profile


async def test_diagnostics_exports_describe_without_runtime_and_omits_missing(
        hass, ca_pem):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004",
            CONF_CA_PEM: ca_pem,
            CONF_STORED_CREDS: {"token": "t", "key": "k", "user_id": "1"},
        },
    )
    entry.add_to_hass(hass)
    first = BrokerDeviceInfo(
        uuid="uuid-1", name="prise", device_type="mss310",
        online=False, firmware="7.6.20", hardware="7.0.0")
    second = BrokerDeviceInfo(
        uuid="uuid-2", name="autre", device_type="mss310",
        online=True, firmware="7.6.20", hardware="7.0.0")
    coordinator = SimpleNamespace(data={
        "uuid-1": first,
        "uuid-2": second,
    })
    failed = _describe_report(
        abilities_state="abilities_failed",
        source=None,
        error_category="timeout",
    )
    adapter = SimpleNamespace(
        runtimes={},
        summary=lambda: {"state": "connected"},
        clock_diagnostics=lambda device_uuid: None,
        describe_diagnostics=(
            lambda device_uuid: failed if device_uuid == "uuid-1" else None),
    )
    hass.data[DOMAIN] = {
        DEVICE_LIST_COORDINATOR: coordinator,
        BROKER_ADAPTER: adapter,
    }

    result = await async_get_config_entry_diagnostics(hass, entry)

    first_result, second_result = result["devices"]
    assert first_result["describe"] == failed
    assert "profile" not in first_result
    assert "describe" not in second_result
    assert "profile" not in second_result



async def test_d2b_diagnostics_compiled_v2_export_is_additive_and_detached(
        hass, ca_pem):
    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile)
    from custom_components.meross_local_cloud.profiles.models import (
        ProfileMeta)

    compiled = compile_profile(
        ProfileMeta(
            id="test.d2b.diagnostics", version="1", source="test",
            digest=None, requires_engine=">=3.3",
            data={
                "schema_version": 4,
                "profile": {
                    "id": "test.d2b.diagnostics", "version": "1",
                    "requires_engine": ">=3.3",
                },
                "match": {"type": ["test"]},
                "entities": [],
                "modules": [],
                "exceptions": {"abilities": {"add": [{
                    "ability": "Appliance.Test",
                    "reason": "compiled provenance",
                    "evidence": {"nested": {"items": [1]}},
                }]}},
            }),
        [], firmware="7.7.0")
    assert compiled.errors == []
    source = compiled.exceptions[0]

    exported_profile = await _exported_profile(
        hass, ca_pem, _adapter_with_model_profile(compiled))

    assert set(exported_profile) == {
        "abilities", "effective_abilities", "abilities_unknown",
        "exceptions", "modules",
    }
    exported = exported_profile["exceptions"][0]
    assert exported == source
    assert exported is not source
    assert exported["record_version"] == 2
    assert exported["reason"] == "compiled provenance"
    assert "used_by" not in exported
    assert "module_validation" not in exported

    exported["evidence"]["nested"]["items"].append("payload")
    exported["reason"] = "payload mutation"
    assert source["evidence"] == {"nested": {"items": [1]}}
    assert source["reason"] == "compiled provenance"

    source["evidence"]["nested"]["items"].append("source")
    source["reason"] = "source mutation"
    assert exported["evidence"] == {
        "nested": {"items": [1, "payload"]}}
    assert exported["reason"] == "payload mutation"


async def test_d2b_diagnostics_manual_v2_preserves_content_with_deep_copy(
        hass, ca_pem):
    source = {
        "kind": "ability",
        "target": "Appliance.Manual",
        "action": "add",
        "firmware": None,
        "evidence": {"nested": {"items": [1]}},
        "activate": None,
        "entities": ["switch"],
        "reason": "manual direct",
        "applied": True,
        "record_version": 2,
        "used_by": ["manual.consumer"],
        "module_validation": {
            "status": "partial",
            "reason": "optional_entity_absent",
            "entities": [{
                "key": "switch", "status": "present",
                "extra": {"nested": [2]},
            }],
            "extra": {"keep": [3]},
        },
    }
    compiled = CompiledProfile(
        profile_id="test.manual", version="1", schema_version=4,
        exceptions=(source,))

    exported_profile = await _exported_profile(
        hass, ca_pem, _adapter_with_model_profile(compiled))
    exported = exported_profile["exceptions"][0]

    assert exported == source
    assert exported is not source
    assert exported["used_by"] == ["manual.consumer"]
    assert exported["module_validation"] == source["module_validation"]
    assert exported["module_validation"] is not source["module_validation"]

    exported["used_by"].append("payload")
    exported["module_validation"]["entities"][0]["extra"]["nested"].append(4)
    exported["module_validation"]["extra"]["keep"].append(5)
    assert source["used_by"] == ["manual.consumer"]
    assert source["module_validation"]["entities"][0]["extra"] == {
        "nested": [2]}
    assert source["module_validation"]["extra"] == {"keep": [3]}

    source["evidence"]["nested"]["items"].append("source")
    source["module_validation"]["entities"][0]["key"] = "changed"
    assert exported["evidence"] == {"nested": {"items": [1]}}
    assert exported["module_validation"]["entities"][0]["key"] == "switch"


@pytest.mark.parametrize("version", ["missing", 1, None, "2", 2.0])
async def test_d2b_diagnostics_legacy_and_unknown_keep_shallow_export(
        hass, ca_pem, version):
    record = {
        "kind": "ability",
        "target": "Appliance.Manual",
        "action": "add",
        "reason": "shallow compatibility",
        "evidence": {"nested": []},
        "used_by": ["manual.consumer"],
        "module_validation": {"status": "valid", "entities": []},
    }
    if version != "missing":
        record["record_version"] = version
    compiled = CompiledProfile(
        profile_id="test.shallow", version="1", schema_version=4,
        exceptions=(record,))

    exported_profile = await _exported_profile(
        hass, ca_pem, _adapter_with_model_profile(compiled))
    exported = exported_profile["exceptions"][0]

    assert exported == record
    assert exported is not record
    assert exported["evidence"] is record["evidence"]
    assert exported["used_by"] is record["used_by"]
    assert exported["module_validation"] is record["module_validation"]
    if version == "missing":
        assert "record_version" not in exported
    else:
        assert exported["record_version"] == version
        assert type(exported["record_version"]) is type(version)

    exported["evidence"]["nested"].append("payload")
    assert record["evidence"]["nested"] == ["payload"]


class _D2BDiagnosticsExplodingCopy:
    def __deepcopy__(self, memo):
        raise LookupError("d2b diagnostics copy failure")


async def test_d2b_diagnostics_deepcopy_failure_propagates_without_payload(
        hass, ca_pem):
    exploding = _D2BDiagnosticsExplodingCopy()
    source = {
        "record_version": 2,
        "reason": "manual direct",
        "evidence": exploding,
        "used_by": ["preserved"],
    }
    compiled = CompiledProfile(
        profile_id="test.exploding", version="1", schema_version=4,
        exceptions=(source,))
    payload = None

    with pytest.raises(LookupError, match="d2b diagnostics copy failure"):
        payload = await _exported_profile(
            hass, ca_pem, _adapter_with_model_profile(compiled))

    assert payload is None
    assert compiled.exceptions == (source,)
    assert source["evidence"] is exploding
    assert source["used_by"] == ["preserved"]

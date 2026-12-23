from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from homeassistant import config_entries
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meross_local_cloud.common import (
    CONF_BROKER_HOST,
    CONF_CA_FINGERPRINT,
    CONF_CA_PEM,
    CONF_HTTP_ENDPOINT,
    CONF_HTTPS_PORT,
    CONF_MQTT_PORT,
    CONF_OVERRIDE_MQTT_ENDPOINT,
    CONF_STORED_CREDS,
    DOMAIN,
)
from custom_components.meross_local_cloud.config_flow import MerossFlowHandler
from custom_components.meross_local_cloud.config_flow import CONF_CONFIRM_CA_CHANGE
from custom_components.meross_local_cloud.broker_http import (
    BrokerAuthError,
    BrokerHttpError,
    BrokerTokenError,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def skip_entry_setup(monkeypatch):
    """Keep these tests focused on the flow, not on broker connectivity."""
    async def _setup(*args, **kwargs):
        return True

    monkeypatch.setattr(
        "custom_components.meross_local_cloud.async_setup_entry", _setup)


@pytest.fixture(autouse=True)
def fake_ca(monkeypatch, ca_pem):
    async def _fetch(endpoint):
        return ca_pem

    monkeypatch.setattr(
        "custom_components.meross_local_cloud.config_flow.async_fetch_ca", _fetch)
    return ca_pem


def _creds(endpoint, username, token="new-token"):
    creds = SimpleNamespace(
        domain=endpoint,
        mqtt_domain="",
        token=token,
        key="key",
        user_id="1",
        user_email=username,
        issued_on=datetime.now(),
    )
    creds.as_dict = lambda: {
        "domain": creds.domain, "mqtt_domain": creds.mqtt_domain,
        "token": creds.token, "key": creds.key,
        "user_id": creds.user_id, "user_email": creds.user_email,
        "issued_on": creds.issued_on.isoformat(),
    }
    return creds


def _defaults(result):
    return {
        str(marker.schema): marker.default()
        for marker in result["data_schema"].schema
    }


async def test_discovery_failure_opens_empty_form(hass, monkeypatch):
    async def fake_discover(self):
        return None

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", fake_discover)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "configure_manager_missing"
    assert result["errors"]["base"] == "mdns_lookup_failed"
    defaults = _defaults(result)
    assert defaults[CONF_BROKER_HOST] == ""
    assert defaults[CONF_HTTPS_PORT] == "2004"
    assert defaults[CONF_MQTT_PORT] == "2001"


async def test_initial_flow_survives_discovery_exception(hass, monkeypatch):
    async def broken_discover(self):
        raise RuntimeError("mDNS unavailable")

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", broken_discover)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "configure_manager_missing"
    assert result["errors"]["base"] == "mdns_lookup_failed"


async def test_manual_settings_create_entry_when_discovery_fails(
        hass, monkeypatch, fake_ca):
    async def fake_discover(self):
        return None

    async def fake_test_authorization(api_base_url, username, password, mfa_code=None, ssl_context=None):
        return _creds(api_base_url, username)

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", fake_discover)
    monkeypatch.setattr(
        MerossFlowHandler, "_test_authorization", staticmethod(fake_test_authorization)
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_BROKER_HOST: "10.0.0.6",
            CONF_HTTPS_PORT: "2004",
            CONF_MQTT_PORT: "2001",
            CONF_USERNAME: "local-user",
            CONF_PASSWORD: "secret",
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_HTTP_ENDPOINT] == "https://10.0.0.6:2004"
    assert data[CONF_OVERRIDE_MQTT_ENDPOINT] == "10.0.0.6:2001"
    assert data[CONF_CA_PEM] == fake_ca


async def test_invalid_port_is_rejected(hass, monkeypatch):
    async def fake_discover(self):
        return None

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", fake_discover)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_BROKER_HOST: "10.0.0.6",
            CONF_HTTPS_PORT: "0",
            CONF_MQTT_PORT: "2001",
            CONF_USERNAME: "local-user",
            CONF_PASSWORD: "secret",
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "configure_manager_missing"
    assert result["errors"]["base"] == "invalid_port"
    assert _defaults(result)[CONF_PASSWORD] == ""


async def test_port_2003_is_reserved(hass, monkeypatch):
    async def fake_discover(self):
        return None

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", fake_discover)

    for field in (CONF_HTTPS_PORT, CONF_MQTT_PORT):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        user_input = {
            CONF_BROKER_HOST: "10.0.0.6",
            CONF_HTTPS_PORT: "2004",
            CONF_MQTT_PORT: "2001",
            CONF_USERNAME: "local-user",
            CONF_PASSWORD: "secret",
        }
        user_input[field] = "2003"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=user_input)
        assert result["type"] is FlowResultType.FORM
        assert result["errors"]["base"] == "port_reserved"


async def test_host_accepts_pasted_url(hass, monkeypatch, fake_ca):
    async def fake_discover(self):
        return None

    async def fake_test_authorization(api_base_url, username, password, mfa_code=None, ssl_context=None):
        return _creds(api_base_url, username)

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", fake_discover)
    monkeypatch.setattr(
        MerossFlowHandler, "_test_authorization", staticmethod(fake_test_authorization)
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_BROKER_HOST: "https://10.0.0.6:2004",
            CONF_HTTPS_PORT: "2004",
            CONF_MQTT_PORT: "2001",
            CONF_USERNAME: "local-user",
            CONF_PASSWORD: "secret",
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HTTP_ENDPOINT] == "https://10.0.0.6:2004"


async def test_yaml_import_is_rejected_explicitly(hass, monkeypatch):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_IMPORT},
        data={CONF_HTTP_ENDPOINT: "https://10.0.0.5:2004"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "yaml_import_removed"


async def test_second_entry_is_rejected(hass, monkeypatch):
    existing = MockConfigEntry(domain=DOMAIN, data={})
    existing.add_to_hass(hass)

    async def fake_discover(self):
        return None

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", fake_discover)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_reauth_requires_explicit_ca_confirmation(
        hass, monkeypatch, fake_ca):
    endpoint = "https://10.0.0.5:2004"
    entry = MockConfigEntry(
        domain=DOMAIN, title=endpoint, unique_id=endpoint,
        data={
            CONF_HTTP_ENDPOINT: endpoint,
            CONF_OVERRIDE_MQTT_ENDPOINT: "10.0.0.5:2001",
            CONF_CA_FINGERPRINT: "stored-fingerprint",
            CONF_STORED_CREDS: {
                "domain": endpoint, "mqtt_domain": "", "token": "old-token",
                "key": "key", "user_id": "1", "user_email": "local-user",
                "issued_on": datetime.now().isoformat(),
            },
        })
    entry.add_to_hass(hass)

    async def fake_test_authorization(
            api_base_url, username, password, mfa_code=None, ssl_context=None):
        return _creds(api_base_url, username, token="new-token")

    monkeypatch.setattr(
        MerossFlowHandler, "_test_authorization",
        staticmethod(fake_test_authorization))
    monkeypatch.setattr(type(hass.config_entries), "async_reload", AsyncMock())
    # The stored entry has no CA PEM: keep the old-token revocation out of
    # this flow-focused test.
    monkeypatch.setattr(
        MerossFlowHandler, "_async_revoke_old_token", AsyncMock())

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={
            CONF_BROKER_HOST: "10.0.0.5",
            CONF_HTTPS_PORT: "2004",
            CONF_MQTT_PORT: "2001",
            CONF_USERNAME: "local-user",
            CONF_PASSWORD: "secret",
        })
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "ca_changed"
    assert CONF_CONFIRM_CA_CHANGE in {
        str(marker.schema) for marker in result["data_schema"].schema}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={
            CONF_BROKER_HOST: "10.0.0.5",
            CONF_HTTPS_PORT: "2004",
            CONF_MQTT_PORT: "2001",
            CONF_USERNAME: "local-user",
            CONF_PASSWORD: "secret",
            CONF_CONFIRM_CA_CHANGE: True,
        })
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"

async def test_reauth_reuses_existing_entry(hass, monkeypatch):
    endpoint = "https://10.0.0.5:2004"
    mqtt_endpoint = "10.0.0.5:2001"
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=endpoint,
        unique_id=endpoint,
        data={
            CONF_HTTP_ENDPOINT: endpoint,
            CONF_OVERRIDE_MQTT_ENDPOINT: mqtt_endpoint,
            CONF_STORED_CREDS: {
                "domain": endpoint,
                "mqtt_domain": "",
                "token": "old-token",
                "key": "key",
                "user_id": "1",
                "user_email": "local-user",
                "issued_on": datetime.now().isoformat(),
            },
        },
    )
    entry.add_to_hass(hass)

    async def fake_test_authorization(api_base_url, username, password, mfa_code=None, ssl_context=None):
        assert password == "secret"
        return _creds(api_base_url, username, token="new-token")

    monkeypatch.setattr(
        MerossFlowHandler, "_test_authorization", staticmethod(fake_test_authorization)
    )
    # The stored entry has no CA PEM: keep the old-token revocation out of
    # this flow-focused test.
    monkeypatch.setattr(
        MerossFlowHandler, "_async_revoke_old_token", AsyncMock())
    reload = AsyncMock()
    monkeypatch.setattr(type(hass.config_entries), "async_reload", reload)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data,
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "configure_manager_reauth"

    defaults = _defaults(result)
    assert defaults[CONF_USERNAME] == "local-user"
    assert defaults[CONF_BROKER_HOST] == "10.0.0.5"
    assert defaults[CONF_HTTPS_PORT] == "2004"
    assert defaults[CONF_MQTT_PORT] == "2001"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_BROKER_HOST: "10.0.0.5",
            CONF_HTTPS_PORT: "2004",
            CONF_MQTT_PORT: "2001",
            CONF_USERNAME: "local-user",
            CONF_PASSWORD: "secret",
        },
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    reload.assert_not_awaited()
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].data[CONF_STORED_CREDS]["token"] == "new-token"
    assert entries[0].data[CONF_HTTP_ENDPOINT] == endpoint
    assert entries[0].data[CONF_OVERRIDE_MQTT_ENDPOINT] == mqtt_endpoint
    assert entries[0].unique_id == endpoint
    assert entries[0].title == endpoint


async def test_discovery_prefills_form_and_creates_entry(
        hass, monkeypatch, fake_ca):
    async def fake_discover(self):
        return ("10.0.0.5", "https://10.0.0.5:2004", "10.0.0.5:2001", True)

    async def fake_test_authorization(api_base_url, username, password, mfa_code=None, ssl_context=None):
        return _creds(api_base_url, username)

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", fake_discover)
    monkeypatch.setattr(
        MerossFlowHandler, "_test_authorization", staticmethod(fake_test_authorization)
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "configure_manager"
    defaults = _defaults(result)
    assert defaults[CONF_BROKER_HOST] == "10.0.0.5"
    assert defaults[CONF_HTTPS_PORT] == "2004"
    assert defaults[CONF_MQTT_PORT] == "2001"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_USERNAME: "local-user",
            CONF_PASSWORD: "secret",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_HTTP_ENDPOINT] == "https://10.0.0.5:2004"
    assert data[CONF_OVERRIDE_MQTT_ENDPOINT] == "10.0.0.5:2001"
    assert data[CONF_CA_PEM] == fake_ca


async def test_discovered_form_requires_credentials(hass, monkeypatch):
    async def fake_discover(self):
        return ("10.0.0.5", "https://10.0.0.5:2004", "10.0.0.5:2001", True)

    monkeypatch.setattr(MerossFlowHandler, "_discover_services", fake_discover)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "configure_manager"
    assert result["errors"]["base"] == "missing_credentials"


def test_setup_schema_has_no_certificate_options():
    keys = {
        str(key.schema) for key in MerossFlowHandler()._build_form_schema().schema
    }
    assert "broker_host" in keys
    assert "skip_http_cert_validation" not in keys
    assert "skip_mqtt_cert_validation" not in keys


async def test_options_update_reloads_the_entry(hass, monkeypatch):
    from custom_components.meross_local_cloud import update_listener

    reload = AsyncMock()
    monkeypatch.setattr(hass.config_entries, "async_reload", reload)

    await update_listener(hass, SimpleNamespace(entry_id="options-test"))

    reload.assert_awaited_once_with("options-test")


async def test_options_flow_loads(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={}, entry_id="options-test")
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    keys = {str(key.schema) for key in result["data_schema"].schema}
    assert keys == {"custom_user_agent"}


# --- R2.c: revocation of the previous session token during reauth ----------


def _reauth_entry_with_ca(hass, endpoint, ca_pem, token="old-token"):
    data = {
        CONF_HTTP_ENDPOINT: endpoint,
        CONF_OVERRIDE_MQTT_ENDPOINT: "10.0.0.5:2001",
        CONF_STORED_CREDS: {
            "domain": endpoint, "mqtt_domain": "", "token": token,
            "key": "key", "user_id": "1", "user_email": "local-user",
            "issued_on": datetime.now().isoformat(),
        },
    }
    if ca_pem is not None:
        data[CONF_CA_PEM] = ca_pem
    entry = MockConfigEntry(
        domain=DOMAIN, title=endpoint, unique_id=endpoint, data=data)
    entry.add_to_hass(hass)
    return entry


def _reauth_input(host="10.0.0.5"):
    return {
        CONF_BROKER_HOST: host,
        CONF_HTTPS_PORT: "2004",
        CONF_MQTT_PORT: "2001",
        CONF_USERNAME: "local-user",
        CONF_PASSWORD: "secret",
    }


def _patch_old_client(monkeypatch, error=None):
    """Replace the flow's BrokerHttpClient with a recording fake."""
    created = []

    class FakeClient:
        def __init__(self, endpoint, token, ssl_context, **kwargs):
            self.endpoint = endpoint
            self.token = token
            self.ssl_context = ssl_context
            self.posts = []
            created.append(self)

        async def async_post(self, path, payload=None):
            self.posts.append((path, payload))
            if error is not None:
                raise error
            return {}

    monkeypatch.setattr(
        "custom_components.meross_local_cloud.config_flow.BrokerHttpClient",
        FakeClient)
    return created


def _record_service_calls(hass, monkeypatch, fail_service=None):
    """Record ServiceRegistry.async_call; optionally fail one service.

    ServiceRegistry uses __slots__, so the patch must happen on the class.
    """
    calls = []

    async def recording(self, domain, service, service_data=None,
                        blocking=False, **kwargs):
        calls.append({
            "domain": domain,
            "service": service,
            "service_data": service_data,
            "blocking": blocking,
        })
        if service == fail_service:
            raise RuntimeError("service failed")

    monkeypatch.setattr(type(hass.services), "async_call", recording)
    return calls


async def _run_reauth(hass, monkeypatch, entry, user_input, signin_error=None):
    """Drive a reauth flow; return (result, signin endpoint urls)."""
    signin_urls = []

    async def fake_test_authorization(api_base_url, username, password,
                                     mfa_code=None, ssl_context=None):
        signin_urls.append(api_base_url)
        if signin_error is not None:
            raise signin_error
        return _creds(api_base_url, username, token="new-token")

    monkeypatch.setattr(
        MerossFlowHandler, "_test_authorization",
        staticmethod(fake_test_authorization))
    monkeypatch.setattr(
        type(hass.config_entries), "async_reload", AsyncMock())

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=user_input)
    return result, signin_urls


async def test_reauth_revokes_the_old_token_on_the_old_client(
        hass, monkeypatch, fake_ca):
    endpoint = "https://10.0.0.5:2004"
    entry = _reauth_entry_with_ca(hass, endpoint, fake_ca)
    created = _patch_old_client(monkeypatch)
    calls = _record_service_calls(hass, monkeypatch)

    result, signin_urls = await _run_reauth(
        hass, monkeypatch, entry, _reauth_input())

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    # The old client is built from entry.data: old endpoint, old token.
    assert len(created) == 1
    old_client = created[0]
    assert old_client.endpoint == endpoint
    assert old_client.token == "old-token"
    assert old_client.posts == [("/v1/Profile/logout", {})]
    assert signin_urls == [endpoint]
    # The new token is stored and the failure notification is dismissed.
    assert entry.data[CONF_STORED_CREDS]["token"] == "new-token"
    await hass.async_block_till_done()
    dismiss = [c for c in calls if c["service"] == "dismiss"]
    assert len(dismiss) == 1
    assert dismiss[0]["domain"] == "persistent_notification"
    assert dismiss[0]["service_data"] == {
        "notification_id": "meross_local_cloud.old_token_revoke_failed"}
    assert dismiss[0]["blocking"] is True
    assert not [c for c in calls if c["service"] == "create"]


async def test_reauth_revokes_on_the_old_broker_not_the_form_one(
        hass, monkeypatch, fake_ca):
    """The logout must never follow the editable form host/port."""
    old_endpoint = "https://10.0.0.5:2004"
    entry = _reauth_entry_with_ca(hass, old_endpoint, fake_ca)
    created = _patch_old_client(monkeypatch)
    _record_service_calls(hass, monkeypatch)

    result, signin_urls = await _run_reauth(
        hass, monkeypatch, entry, _reauth_input(host="10.0.0.9"))

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    # signIn went to the new form endpoint...
    assert signin_urls == ["https://10.0.0.9:2004"]
    # ...but the logout went to the OLD broker with the OLD token.
    assert len(created) == 1
    assert created[0].endpoint == old_endpoint
    assert created[0].token == "old-token"
    assert created[0].posts == [("/v1/Profile/logout", {})]
    assert entry.data[CONF_HTTP_ENDPOINT] == "https://10.0.0.9:2004"
    assert entry.data[CONF_STORED_CREDS]["token"] == "new-token"


async def test_reauth_ignores_an_already_invalid_old_token(
        hass, monkeypatch, fake_ca):
    endpoint = "https://10.0.0.5:2004"
    entry = _reauth_entry_with_ca(hass, endpoint, fake_ca)
    created = _patch_old_client(
        monkeypatch, error=BrokerTokenError("token_expired", 1022))
    calls = _record_service_calls(hass, monkeypatch)

    result, _ = await _run_reauth(hass, monkeypatch, entry, _reauth_input())

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_STORED_CREDS]["token"] == "new-token"
    assert created[0].posts == [("/v1/Profile/logout", {})]
    await hass.async_block_till_done()
    # 1022: the old token is already invalid — no notification, no dismiss.
    assert not [c for c in calls if c["service"] in ("create", "dismiss")]


@pytest.mark.parametrize("error", [
    BrokerHttpError("HTTP 500 on /v1/Profile/logout", status=500),
    TimeoutError("timed out"),
])
async def test_reauth_completes_and_notifies_when_revocation_fails(
        hass, monkeypatch, fake_ca, error):
    endpoint = "https://10.0.0.5:2004"
    entry = _reauth_entry_with_ca(hass, endpoint, fake_ca)
    _patch_old_client(monkeypatch, error=error)
    calls = _record_service_calls(hass, monkeypatch)

    result, _ = await _run_reauth(hass, monkeypatch, entry, _reauth_input())

    # The reauth completes: the new token is never orphaned.
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_STORED_CREDS]["token"] == "new-token"
    await hass.async_block_till_done()
    creates = [c for c in calls if c["service"] == "create"]
    assert len(creates) == 1
    assert creates[0]["domain"] == "persistent_notification"
    assert creates[0]["service_data"]["notification_id"] == \
        "meross_local_cloud.old_token_revoke_failed"
    assert not [c for c in calls if c["service"] == "dismiss"]


async def test_reauth_survives_a_failing_dismiss(hass, monkeypatch, fake_ca):
    """A dismiss failure must not recreate the notification (inner try)."""
    endpoint = "https://10.0.0.5:2004"
    entry = _reauth_entry_with_ca(hass, endpoint, fake_ca)
    created = _patch_old_client(monkeypatch)
    calls = _record_service_calls(hass, monkeypatch, fail_service="dismiss")

    result, _ = await _run_reauth(hass, monkeypatch, entry, _reauth_input())

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_STORED_CREDS]["token"] == "new-token"
    assert created[0].posts == [("/v1/Profile/logout", {})]
    await hass.async_block_till_done()
    assert [c for c in calls if c["service"] == "dismiss"]
    assert not [c for c in calls if c["service"] == "create"]


async def test_reauth_completes_and_notifies_when_old_data_is_incomplete(
        hass, monkeypatch, fake_ca):
    """No pinned CA on the old entry: revocation cannot be built, but the
    reauth still completes and the failure is surfaced."""
    endpoint = "https://10.0.0.5:2004"
    entry = _reauth_entry_with_ca(hass, endpoint, None)
    created = _patch_old_client(monkeypatch)
    calls = _record_service_calls(hass, monkeypatch)

    result, _ = await _run_reauth(hass, monkeypatch, entry, _reauth_input())

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_STORED_CREDS]["token"] == "new-token"
    assert created == []
    await hass.async_block_till_done()
    creates = [c for c in calls if c["service"] == "create"]
    assert len(creates) == 1
    assert creates[0]["service_data"]["notification_id"] == \
        "meross_local_cloud.old_token_revoke_failed"


async def test_reauth_aborts_without_revocation_when_signin_fails(
        hass, monkeypatch, fake_ca):
    """A failed signIn abandons the flow: no revocation, entry data intact."""
    endpoint = "https://10.0.0.5:2004"
    entry = _reauth_entry_with_ca(hass, endpoint, fake_ca)
    original_data = dict(entry.data)
    created = _patch_old_client(monkeypatch)
    calls = _record_service_calls(hass, monkeypatch)

    result, _ = await _run_reauth(
        hass, monkeypatch, entry, _reauth_input(),
        signin_error=BrokerAuthError("invalid_credentials"))

    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_credentials"
    assert created == []
    assert dict(entry.data) == original_data
    await hass.async_block_till_done()
    assert not calls

"""Tests for the session token expiry alert and poll robustness (R2.b/R2.d)."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest
from homeassistant.components import repairs as repairs_component
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.meross_local_cloud import MerossCoordinator, repairs
from custom_components.meross_local_cloud.broker_devices import BrokerDeviceInfo
from custom_components.meross_local_cloud.broker_http import (
    BrokerHttpError,
    BrokerTokenError,
)
from custom_components.meross_local_cloud.common import DOMAIN
from custom_components.meross_local_cloud.repairs import (
    TOKEN_EXPIRY_ISSUE_PREFIX,
    async_create_token_expiry_issue,
    token_expiry_issue_id,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    return entry


def _devices():
    return [BrokerDeviceInfo(uuid="u1", name="Shutter",
                             device_type="mrs100", online=True)]


def _coordinator(hass, entry, session_response=None, session_error=None):
    """Build a coordinator around a fake broker client, without __init__."""
    instance = object.__new__(MerossCoordinator)
    instance.hass = hass
    instance._entry = entry
    instance._missing_tracker = SimpleNamespace(async_update=AsyncMock())
    instance._session_expires_at = None
    instance._session_idle_expires_at = None
    client = SimpleNamespace()
    if session_error is not None:
        client.async_post = AsyncMock(side_effect=session_error)
    else:
        client.async_post = AsyncMock(return_value=session_response)
    instance._broker_http = client
    return instance


async def _poll(instance):
    """Run one poll with the device list mocked."""
    with patch(
            "custom_components.meross_local_cloud.async_list_devices",
            AsyncMock(return_value=_devices())):
        return await instance._async_fetch_http_data()


def _issue(hass, entry):
    return ir.async_get(hass).async_get_issue(
        DOMAIN, token_expiry_issue_id(entry.entry_id))


async def _repairs_flow_manager(hass):
    assert await async_setup_component(hass, repairs_component.DOMAIN, {})
    # HA 2026.12 stores a RepairsData dataclass and a lazy platform loader.
    hass.data[repairs_component.DOMAIN].platforms._processed[DOMAIN] = repairs
    return hass.data[repairs_component.DOMAIN].flow_manager


async def test_expiry_within_60_days_creates_a_single_fixable_issue(
        hass, monkeypatch):
    entry = _entry(hass)
    expires = datetime.now(timezone.utc) + timedelta(days=30)
    idle = datetime.now(timezone.utc) + timedelta(days=7)
    instance = _coordinator(hass, entry, session_response={
        "session_expires_at": expires.isoformat(),
        "session_idle_expires_at": idle.isoformat(),
    })

    created = []
    real_create = ir.async_create_issue

    def counting_create(*args, **kwargs):
        created.append(args)
        return real_create(*args, **kwargs)

    monkeypatch.setattr(ir, "async_create_issue", counting_create)

    data = await _poll(instance)
    assert set(data) == {"u1"}

    issue = _issue(hass, entry)
    assert issue is not None
    assert issue.is_fixable is True
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.translation_key == "token_expiry_detected"
    # Simple JSON types only: the expiry is serialized once as an UTC ISO
    # string, shared by data and translation placeholders.
    expires_iso = expires.astimezone(timezone.utc).isoformat()
    assert issue.data == {
        "entry_id": entry.entry_id, "expires_at": expires_iso}
    assert issue.translation_placeholders == {
        "entry_id": entry.entry_id, "expires_at": expires_iso}
    assert len(created) == 1

    assert instance.session_expires_at == expires
    assert instance.session_idle_expires_at == idle

    # Dedup: a second poll keeps the single issue, without re-creating it.
    await _poll(instance)
    assert len(created) == 1
    assert _issue(hass, entry) is not None


async def test_renewal_beyond_60_days_deletes_the_issue(hass):
    entry = _entry(hass)
    soon = datetime.now(timezone.utc) + timedelta(days=30)
    instance = _coordinator(hass, entry, session_response={
        "session_expires_at": soon.isoformat(),
        "session_idle_expires_at": None,
    })
    await _poll(instance)
    assert _issue(hass, entry) is not None

    # The token was renewed: the expiry moved back beyond the 60-day window.
    renewed = datetime.now(timezone.utc) + timedelta(days=90)
    instance._broker_http.async_post = AsyncMock(return_value={
        "session_expires_at": renewed.isoformat(),
        "session_idle_expires_at": None,
    })
    await _poll(instance)
    assert _issue(hass, entry) is None
    assert instance.session_expires_at == renewed
    assert instance.session_idle_expires_at is None

    # Idempotent: further polls change nothing and raise nothing.
    await _poll(instance)
    assert _issue(hass, entry) is None


async def test_repair_flow_starts_reauth_and_keeps_the_issue(hass):
    entry = _entry(hass)
    expires = datetime.now(timezone.utc) + timedelta(days=30)
    issue_id = async_create_token_expiry_issue(hass, entry, expires)
    flow_manager = await _repairs_flow_manager(hass)

    result = await flow_manager.async_init(
        DOMAIN, context={"source": "user", "issue_id": issue_id})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_started"
    # The abort conserves the token_expiry issue; the poll clears it once
    # the renewed token is valid for more than 60 days.
    assert _issue(hass, entry) is not None

    # The standard helper started a visible reauth flow for the entry.
    await hass.async_block_till_done()
    assert entry.async_get_active_flows(hass, {SOURCE_REAUTH})


async def test_repair_flow_aborts_when_the_entry_is_missing(hass):
    issue_id = f"{TOKEN_EXPIRY_ISSUE_PREFIX}missing-entry"
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="token_expiry_detected",
        translation_placeholders={
            "expires_at": "2027-01-01T00:00:00+00:00",
            "entry_id": "missing-entry",
        },
        data={
            "entry_id": "missing-entry",
            "expires_at": "2027-01-01T00:00:00+00:00",
        },
    )
    flow_manager = await _repairs_flow_manager(hass)

    result = await flow_manager.async_init(
        DOMAIN, context={"source": "user", "issue_id": issue_id})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "entry_missing"
    # The abort conserves the issue.
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None


@pytest.mark.parametrize("session", [
    {"session_expires_at": "not-a-date"},
    {"session_expires_at": 1798761600},
    {"session_expires_at": None},
    {},
    ["not", "a", "dict"],
])
async def test_malformed_session_keeps_the_poll_intact(hass, session):
    entry = _entry(hass)
    instance = _coordinator(hass, entry, session_response=session)

    data = await _poll(instance)

    assert set(data) == {"u1"}
    assert instance.session_expires_at is None
    assert instance.session_idle_expires_at is None
    assert _issue(hass, entry) is None


async def test_naive_expiry_is_normalized_to_utc(hass):
    entry = _entry(hass)
    naive = (datetime.now(timezone.utc)
             + timedelta(days=30)).replace(tzinfo=None)
    naive_idle = (datetime.now(timezone.utc)
                  + timedelta(days=7)).replace(tzinfo=None)
    instance = _coordinator(hass, entry, session_response={
        "session_expires_at": naive.isoformat(),
        "session_idle_expires_at": naive_idle.isoformat(),
    })

    await _poll(instance)

    assert instance.session_expires_at is not None
    assert instance.session_expires_at.tzinfo is timezone.utc
    assert instance.session_expires_at.replace(tzinfo=None) == naive
    assert instance.session_idle_expires_at is not None
    assert instance.session_idle_expires_at.tzinfo is timezone.utc
    assert instance.session_idle_expires_at.replace(tzinfo=None) == naive_idle
    # Within the 60-day window: the issue is created with an UTC ISO string.
    issue = _issue(hass, entry)
    assert issue is not None
    assert issue.data["expires_at"].endswith("+00:00")


async def test_issue_registry_failure_does_not_break_the_poll(
        hass, monkeypatch):
    entry = _entry(hass)
    expires = datetime.now(timezone.utc) + timedelta(days=30)
    instance = _coordinator(hass, entry, session_response={
        "session_expires_at": expires.isoformat(),
        "session_idle_expires_at": None,
    })

    def broken_get(_hass):
        raise RuntimeError("registry unavailable")

    monkeypatch.setattr(ir, "async_get", broken_get)

    data = await _poll(instance)

    assert set(data) == {"u1"}
    # The expiry was still recorded; only the issue update failed.
    assert instance.session_expires_at == expires


@pytest.mark.parametrize("error", [
    BrokerHttpError("HTTP 404 on /v1/Auth/session", status=404),
    BrokerHttpError("HTTP 500 on /v1/Auth/session", status=500),
    aiohttp.ClientError("connection failed"),
    TimeoutError("timed out"),
])
async def test_session_endpoint_errors_keep_the_poll_intact(hass, error):
    entry = _entry(hass)
    instance = _coordinator(hass, entry, session_error=error)

    data = await _poll(instance)

    assert set(data) == {"u1"}
    assert instance.session_expires_at is None
    assert instance.session_idle_expires_at is None
    assert _issue(hass, entry) is None


async def test_invalid_session_token_raises_config_entry_auth_failed(hass):
    entry = _entry(hass)
    instance = _coordinator(
        hass, entry, session_error=BrokerTokenError("token_expired", 1022))

    with pytest.raises(ConfigEntryAuthFailed):
        await _poll(instance)


def test_translation_keys_present_in_all_locales():
    """The issue and its two abort reasons must exist in every locale file."""
    component = (Path(__file__).resolve().parents[1]
                 / "custom_components" / "meross_local_cloud")
    files = [component / "strings.json"] + [
        component / "translations" / f"{lang}.json"
        for lang in ("en", "fr", "es", "it")
    ]
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        issue = data["issues"]["token_expiry_detected"]
        assert issue["title"], path
        # hassfest 'fixable' exclusion group: a fixable issue carries a
        # fix_flow, not a top-level description; the expiry placeholder
        # lives in the fix-flow step description.
        assert "description" not in issue, path
        assert "{expires_at}" in issue["fix_flow"]["step"]["init"]["description"], path
        abort = issue["fix_flow"]["abort"]
        assert abort["reauth_started"], path
        assert abort["entry_missing"], path

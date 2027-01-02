"""Diagnostics support for Meross Local Cloud."""

from copy import deepcopy
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .common import (
    BROKER_ADAPTER,
    CONF_CA_FINGERPRINT,
    CONF_CA_PEM,
    CONF_HTTP_ENDPOINT,
    CONF_OPT_CUSTOM_USER_AGENT,
    CONF_OVERRIDE_MQTT_ENDPOINT,
    CONF_STORED_CREDS,
    DEVICE_LIST_COORDINATOR,
    DOMAIN,
)
from .profiles.models import exception_record_contract
from .tls import fingerprint, is_ca, parse_certificate
from .version import MEROSS_INTEGRATION_VERSION

TO_REDACT = {
    "token",
    "key",
    "password",
    "issued_on",
    "user_email",
    "user_id",
}


def _ca_diagnostics(entry: ConfigEntry) -> dict[str, Any]:
    ca_pem = entry.data.get(CONF_CA_PEM)
    certificate = parse_certificate(ca_pem) if ca_pem else None
    if certificate is None:
        return {
            "available": False,
            "stored_fingerprint": entry.data.get(CONF_CA_FINGERPRINT),
            "valid_ca": False,
        }
    return {
        "available": True,
        "fingerprint": fingerprint(certificate),
        "stored_fingerprint": entry.data.get(CONF_CA_FINGERPRINT),
        "valid_ca": is_ca(certificate),
        "subject": certificate.subject.rfc4514_string(),
        "issuer": certificate.issuer.rfc4514_string(),
        "valid_until": certificate.not_valid_after_utc.isoformat(),
    }


def _entity_diagnostics(entities: Any) -> dict[str, Any]:
    """Export compiled quirks/capabilities per entity, omitting empty ones.

    The compiled structure is exported as-is, without derivation. Entities
    with neither quirks nor capabilities are omitted to keep the diagnostics
    payload small. getattr() tolerates mocks lacking these attributes, and
    the explicit list()/dict() normalization keeps the export JSON-safe.
    """
    result = {}
    for key, entity in (entities or {}).items():
        quirks = tuple(getattr(entity, "quirks", ()) or ())
        capabilities = getattr(entity, "capabilities", None)
        details = {}
        if quirks:
            details["quirks"] = [dict(quirk) for quirk in quirks]
        if capabilities:
            details["capabilities"] = dict(capabilities)
        if details:
            result[key] = details
    return result


def _subdevice_diagnostics(compiled: Any) -> dict[str, Any]:
    """Export compiled subdevice template entities, indexed by template uid.

    Same per-entity format as the top-level export. Templates without rich
    entities are omitted, as is the whole mapping when empty. The template
    name is included when available because uids (``subdevice:0``…) are not
    human-readable.
    """
    result = {}
    for template in (getattr(compiled, "subdevices", ()) or ()):
        entities = _entity_diagnostics(getattr(template, "entities", {}))
        uid = getattr(template, "uid", None)
        if not entities or uid is None:
            continue
        details = {}
        name = getattr(template, "name", None)
        if name is not None:
            details["name"] = name
        details["entities"] = entities
        result[uid] = details
    return result


def _device_diagnostics(coordinator, adapter=None) -> list[dict[str, Any]]:
    # Compiled runtimes keyed by device uuid, when the adapter exposes them.
    # getattr() tolerates adapters/mocks that do not expose "runtimes".
    runtimes = getattr(adapter, "runtimes", None) or {}
    devices = []
    for device in (getattr(coordinator, "data", None) or {}).values():
        entry = {
            "name": device.name,
            "uuid": device.uuid,
            "type": device.device_type,
            "firmware_version": device.firmware,
            "hardware_version": device.hardware,
            "online": "ONLINE" if device.online else "OFFLINE",
        }
        get_clock = getattr(adapter, "clock_diagnostics", None)
        clock = get_clock(device.uuid) if get_clock is not None else None
        if clock is not None:
            entry["clock"] = clock
        # Last describe observation, independent of any compiled runtime.
        get_describe = getattr(adapter, "describe_diagnostics", None)
        describe = (
            get_describe(device.uuid) if get_describe is not None else None)
        if describe is not None:
            entry["describe"] = {
                "abilities_state": str(describe["abilities_state"]),
                "source": describe.get("source"),
                "attempts": int(describe["attempts"]),
                "latency_ms": int(describe["latency_ms"]),
                "error_category": describe.get("error_category"),
            }
        # Export already-compiled profile data (raw/effective ability split).
        # For compiler-emitted profiles, "abilities" is caller-supplied compiler
        # input frozen BEFORE exceptions, not necessarily device-reported;
        # "effective_abilities" is the set used AFTER exceptions.
        # "abilities_unknown" records compiler input abilities=None; manual
        # constructions and mocks can set it independently. Compilers emit
        # tuples; __post_init__ only defaults effective_abilities when None and
        # does not enforce types for manual constructions. The getattr()/or ()
        # normalization only tolerates mocks and never falls back from
        # effective to raw. "profile" is absent without a runtime.
        # adapter.descriptors is deliberately not read or exported in this
        # increment; unmatched raw descriptor export remains a separate
        # security/specification follow-up. "modules" lists compiled entity
        # modules (name@version).
        # "entities" and "subdevices" export compiled quirks/capabilities only
        # when non-empty (hub templates indexed by uid), not a complete entity
        # inventory. For compiler-emitted V2 exception records, "applied" is
        # only the firmware-match result, "reason"/"evidence" remain input
        # provenance, "module_validation" holds late validation and "used_by"
        # is omitted. Manual V2 helper-treated records keep their root fields
        # without root validation; only root-conformant records share these
        # guarantees, and absence of module_validation then describes only
        # that helper pass. Export is observational: V2 records are deepcopied
        # without normalization, while legacy/unknown use dict(record).
        # Manual direct exports preserve used_by/module_validation; for direct,
        # legacy, unknown or root-nonconformant records, absence proves nothing.
        # Deepcopy errors propagate; JSON projection
        # and redaction are deliberately unchanged in D2-B. Source tuples are
        # converted to lists/dicts for JSON-safe serialization.
        runtime = runtimes.get(device.uuid)
        compiled = (
            getattr(runtime, "profile", None) if runtime is not None else None
        )
        if compiled is not None:
            profile = {
                "abilities": list(getattr(compiled, "abilities", ()) or ()),
                "effective_abilities": list(
                    getattr(compiled, "effective_abilities", ()) or ()),
                "abilities_unknown": bool(
                    getattr(compiled, "abilities_unknown", False)),
                "exceptions": [
                    deepcopy(record)
                    if exception_record_contract(record) == "v2"
                    else dict(record)
                    for record in (getattr(compiled, "exceptions", ()) or ())
                ],
                "modules": [
                    str(module)
                    for module in (getattr(compiled, "modules", ()) or ())
                ],
            }
            entities = _entity_diagnostics(getattr(compiled, "entities", {}))
            if entities:
                profile["entities"] = entities
            subdevices = _subdevice_diagnostics(compiled)
            if subdevices:
                profile["subdevices"] = subdevices
            entry["profile"] = profile
        devices.append(entry)
    return devices


async def async_get_config_entry_diagnostics(
        hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    runtime = hass.data.get(DOMAIN) or {}
    coordinator = runtime.get(DEVICE_LIST_COORDINATOR)
    adapter = runtime.get(BROKER_ADAPTER)
    tls_info = runtime.get("TLS_INFO") or {}

    return {
        "version": {
            "integration": MEROSS_INTEGRATION_VERSION,
        },
        "entry": {
            "http_endpoint": entry.data.get(CONF_HTTP_ENDPOINT),
            "mqtt_endpoint": entry.data.get(CONF_OVERRIDE_MQTT_ENDPOINT),
            "options": {
                "custom_user_agent": entry.options.get(
                    CONF_OPT_CUSTOM_USER_AGENT),
            },
            "stored_credentials": async_redact_data(
                entry.data.get(CONF_STORED_CREDS) or {}, TO_REDACT),
        },
        "tls": {
            "ca": _ca_diagnostics(entry),
            "ca_change": tls_info.get("ca_change"),
            "server": tls_info.get("server"),
            "http": {
                "verified": tls_info.get("http_verified", True),
                "check_hostname": tls_info.get("http_check_hostname"),
                "host": tls_info.get("http_host"),
            },
            "mqtt": {
                "verified": tls_info.get("mqtt_verified", True),
                "check_hostname": tls_info.get("mqtt_check_hostname"),
                "host": tls_info.get("mqtt_host"),
                "verified_context": bool(
                    getattr(coordinator, "_mqtt_ssl_context_verified", None)),
            },
        },
        "session": {
            "expires_at": (
                coordinator.session_expires_at.isoformat()
                if getattr(coordinator, "session_expires_at", None)
                else None),
            "idle_expires_at": (
                coordinator.session_idle_expires_at.isoformat()
                if getattr(coordinator, "session_idle_expires_at", None)
                else None),
        },
        "devices": _device_diagnostics(coordinator, adapter),
        "profile_backend": adapter.summary() if adapter else None,
    }

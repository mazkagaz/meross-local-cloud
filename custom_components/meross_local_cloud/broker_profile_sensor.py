"""Diagnostic sensor for the opt-in broker profile backend."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.entity import EntityCategory

from .broker_adapter import BrokerProfileAdapter


class BrokerProfileSensor(SensorEntity):
    """Expose the state of the D1 profile-backend probe."""

    _attr_name = "Broker profile backend"
    _attr_unique_id = "broker_profile_backend"
    _attr_icon = "mdi:file-code-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = True

    def __init__(self, adapter: BrokerProfileAdapter) -> None:
        self._adapter = adapter

    @property
    def native_value(self) -> str:
        return self._adapter.summary()["state"]

    @property
    def extra_state_attributes(self) -> dict:
        summary = dict(self._adapter.summary())

        manifest = summary.pop("engine_manifest", None)
        if isinstance(manifest, dict):
            summary["engine_manifest_version"] = manifest.get("version")
            summary["engine_modules"] = len(manifest.get("modules") or ())
            summary["engine_capabilities"] = len(
                manifest.get("capabilities") or ())

        clocks = summary.pop("clocks", None)
        if isinstance(clocks, dict):
            summary["clock_devices"] = len(clocks)
            summary["clocks_warning"] = sum(
                1 for item in clocks.values()
                if isinstance(item, dict) and item.get("state") == "warning")
            summary["clocks_critical"] = sum(
                1 for item in clocks.values()
                if isinstance(item, dict) and item.get("state") == "critical")

        for key, count_key in (
                ("compile_errors", "compile_error_count"),
                ("runtime_errors", "runtime_error_count"),
                ("registry_errors", "registry_error_count"),
                ("skipped_profiles", "skipped_profile_count")):
            value = summary.pop(key, None)
            if isinstance(value, list):
                summary[count_key] = len(value)
        return summary

"""Tests for the schema 4 engine manifest builder."""
from __future__ import annotations

from custom_components.meross_local_cloud.profiles import (
    DEFAULT_CAPABILITIES,
    DEFAULT_ENTITY_MODULES,
    build_engine_manifest,
)


def test_manifest_contains_entity_modules_and_capabilities():
    manifest = build_engine_manifest()

    assert manifest["engine"] == "3.2.0"
    assert manifest["version"] == "3.2.0"
    assert manifest["schema"] == 4
    assert manifest["module_fingerprint"] == DEFAULT_ENTITY_MODULES.fingerprint
    assert manifest["capability_fingerprint"] == DEFAULT_CAPABILITIES.fingerprint
    modules = {item["name"]: item for item in manifest["modules"]}
    capabilities = {item["name"]: item for item in manifest["capabilities"]}
    assert modules["meross.toggle"]["provides"] == ["switch"]
    assert modules["meross.energy"]["provides"] == [
        "power", "voltage", "current", "consumption"]
    assert "meross.cap.onoff.togglex" in capabilities
    assert "meross.cap.energy.electricity" in capabilities
    assert all(len(item["contract_hash"]) == 64
               for item in manifest["modules"] + manifest["capabilities"])


def test_manifest_is_deterministic():
    assert build_engine_manifest() == build_engine_manifest()

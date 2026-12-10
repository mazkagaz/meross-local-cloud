"""Tests for the schema 4 engine manifest builder."""
from __future__ import annotations

from custom_components.meross_local_cloud.profiles import (
    DEFAULT_CAPABILITIES,
    DEFAULT_ENTITY_MODULES,
    build_engine_manifest,
)


def test_manifest_contains_entity_modules_and_capabilities():
    manifest = build_engine_manifest()

    assert manifest["engine"] == "3.0.0"
    assert manifest["version"] == "3.0.0"
    assert manifest["schema"] == 4
    assert manifest["module_fingerprint"] == DEFAULT_ENTITY_MODULES.fingerprint
    assert manifest["capability_fingerprint"] == DEFAULT_CAPABILITIES.fingerprint
    assert manifest["modules"][0]["name"] == "meross.toggle"
    assert manifest["modules"][0]["provides"] == ["switch"]
    assert manifest["capabilities"][0]["name"] == "meross.cap.onoff.togglex"
    assert all(len(item["contract_hash"]) == 64
               for item in manifest["modules"] + manifest["capabilities"])


def test_manifest_is_deterministic():
    assert build_engine_manifest() == build_engine_manifest()

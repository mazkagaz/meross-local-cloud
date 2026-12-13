"""Tests for the schema 4 engine manifest builder."""
from __future__ import annotations

import hashlib
import json

from custom_components.meross_local_cloud.profiles import (
    DEFAULT_CAPABILITIES,
    DEFAULT_ENTITY_MODULES,
    build_engine_manifest,
)


def test_manifest_contains_entity_modules_and_capabilities():
    manifest = build_engine_manifest()

    assert manifest["engine"] == "3.3.0"
    assert manifest["version"] == "3.3.0"
    assert manifest["schema"] == 4
    assert manifest["module_fingerprint"] == DEFAULT_ENTITY_MODULES.fingerprint
    assert manifest["capability_fingerprint"] == DEFAULT_CAPABILITIES.fingerprint
    modules = {item["name"]: item for item in manifest["modules"]}
    capabilities = {item["name"]: item for item in manifest["capabilities"]}
    assert modules["meross.toggle"]["provides"]["entities"][0] == {
        "key": "switch", "platform": "switch", "defaults": {}}
    energy = modules["meross.energy"]["provides"]["entities"]
    assert [item["key"] for item in energy] == [
        "power", "voltage", "current", "consumption"]
    for item in energy:
        assert item["platform"] == "sensor"
        assert isinstance(item["defaults"], dict)
    assert "meross.cap.onoff.togglex" in capabilities
    assert "meross.cap.energy.electricity" in capabilities
    assert all(len(item["contract_hash"]) == 64
               for item in manifest["modules"] + manifest["capabilities"])


def test_manifest_is_deterministic():
    assert build_engine_manifest() == build_engine_manifest()


def test_contract_hashes_recompute_from_published_entries():
    manifest = build_engine_manifest()
    for entry in manifest["modules"] + manifest["capabilities"]:
        published = dict(entry)
        expected = published.pop("contract_hash")
        body = json.dumps(
            published, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False).encode("utf-8")
        assert hashlib.sha256(body).hexdigest() == expected


def test_module_manifest_exposes_quirks():
    modules = {item["name"]: item
               for item in build_engine_manifest()["modules"]}
    for module in modules.values():
        assert isinstance(module["quirks"], list)

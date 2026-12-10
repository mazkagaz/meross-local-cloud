"""Build the schema 4 engine manifest from typed registries."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterable, Optional

from .capabilities import CapabilityRegistry
from .constants import ENGINE_VERSION
from .entity_modules import EntityModuleRegistry


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def build_engine_manifest(
        capabilities: Optional[CapabilityRegistry] = None,
        modules: Optional[EntityModuleRegistry] = None,
        coverage_hash: Optional[str] = None,
) -> Dict[str, Any]:
    from .builtin import DEFAULT_CAPABILITIES, DEFAULT_ENTITY_MODULES

    cap_registry = capabilities or DEFAULT_CAPABILITIES
    module_registry = modules or DEFAULT_ENTITY_MODULES
    module_entries = []
    for manifest in module_registry.manifest():
        entry = {
            "name": manifest["name"],
            "version": manifest["version"],
            "min_engine": manifest["min_engine"],
            "provides": [
                entity["key"]
                for entity in (manifest.get("provides") or {}).get("entities", [])
            ],
            "composes": manifest.get("composes") or [],
            "quirks": [],
            "contract_hash": _hash(manifest),
        }
        module_entries.append(entry)
    capability_entries = []
    for manifest in cap_registry.manifest():
        entry = dict(manifest)
        entry["contract_hash"] = _hash(manifest)
        capability_entries.append(entry)
    result = {
        "engine": ENGINE_VERSION,
        "version": ENGINE_VERSION,
        "schema": 4,
        "module_registry": module_registry.fingerprint,
        "modules": module_entries,
        "capabilities": capability_entries,
        "module_fingerprint": module_registry.fingerprint,
        "capability_fingerprint": cap_registry.fingerprint,
    }
    if coverage_hash is not None:
        result["coverage_hash"] = coverage_hash
    return result


__all__ = ["build_engine_manifest"]

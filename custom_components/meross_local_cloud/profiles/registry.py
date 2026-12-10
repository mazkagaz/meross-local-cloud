"""Load and index the profile catalog served by the broker."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from packaging.version import InvalidVersion, Version

from .constants import ENGINE_VERSION
from .models import ProfileMeta

_LOGGER = logging.getLogger(__name__)
SUPPORTED_SCHEMA_VERSIONS = (1, 2)
_REQUIREMENT_RE = re.compile(r"^\s*(>=|<=|==|>|<)?\s*([0-9][0-9A-Za-z.\-]*)\s*$")


@dataclass
class SkippedProfile:
    id: str
    reason: str
    requires_newer_engine: bool = False


@dataclass
class ProfileRegistry:
    """Validated catalog entries indexed by profile id."""

    revision: Optional[str] = None
    schema_version: Optional[int] = None
    profiles: Dict[str, ProfileMeta] = field(default_factory=dict)
    skipped: List[SkippedProfile] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    engine_manifest: Dict[str, Any] = field(default_factory=dict)
    requires_integration_update: bool = False

    @classmethod
    def from_catalog(cls, payload: Optional[Dict[str, Any]]) -> "ProfileRegistry":
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            return cls(errors=["malformed catalog: payload is not an object"])

        raw_errors = payload.get("errors")
        if raw_errors is None:
            errors = []
        elif isinstance(raw_errors, list):
            errors = [str(error) for error in raw_errors]
        else:
            errors = [f"malformed catalog errors: {raw_errors!r}"]

        engine_manifest = payload.get("engine")
        if engine_manifest is None:
            engine_manifest = {}
        elif not isinstance(engine_manifest, dict):
            errors.append("malformed catalog: engine is not an object")
            engine_manifest = {}
        registry = cls(
            revision=payload.get("revision"),
            schema_version=payload.get("schema_version"),
            errors=errors,
            engine_manifest=dict(engine_manifest),
        )
        if registry.revision is None:
            _LOGGER.warning("Profile catalog has no revision")

        if (isinstance(registry.schema_version, bool)
                or registry.schema_version not in SUPPORTED_SCHEMA_VERSIONS):
            registry.errors.append(
                f"unsupported schema_version {registry.schema_version!r}")
            return registry

        entries = payload.get("profiles")
        if entries is None:
            entries = []
        elif not isinstance(entries, list):
            registry.errors.append("malformed catalog: profiles is not a list")
            entries = []

        for entry in entries:
            profile_id = entry.get("id") if isinstance(entry, dict) else None
            data = entry.get("profile") if isinstance(entry, dict) else None
            if not isinstance(profile_id, str) or not isinstance(data, dict):
                registry.errors.append(f"malformed profile entry: {entry!r}")
                continue
            if profile_id in registry.profiles:
                registry.skipped.append(
                    SkippedProfile(profile_id, "duplicate profile id"))
                continue
            requires = ((data.get("profile") or {}).get("requires_engine")
                        or entry.get("requires_engine"))
            if requires and not engine_satisfies(str(requires)):
                requirement = str(requires)
                registry.skipped.append(
                    SkippedProfile(
                        profile_id,
                        f"requires engine {requirement} (running "
                        f"{ENGINE_VERSION})",
                        requires_newer_engine=(
                            engine_requirement_needs_newer(requirement)),
                    ))
                continue
            meta = ProfileMeta.from_entry(entry)
            if not meta.version:
                registry.skipped.append(
                    SkippedProfile(profile_id, "missing profile version"))
                continue
            registry.profiles[profile_id] = meta

        engine_version = registry.engine_manifest.get("version")
        registry.requires_integration_update = bool(
            any(item.requires_newer_engine for item in registry.skipped)
            or engine_manifest_is_newer(engine_version)
        )
        return registry

    def summary(self) -> Dict[str, Any]:
        return {
            "engine_version": ENGINE_VERSION,
            "schema_version": self.schema_version,
            "revision": self.revision,
            "profiles_loaded": len(self.profiles),
            "profiles_skipped": len(self.skipped),
            "registry_errors": list(self.errors),
            "engine_manifest": dict(self.engine_manifest),
            "requires_integration_update": self.requires_integration_update,
            "skipped_profiles": [
                {"id": item.id, "reason": item.reason}
                for item in self.skipped
            ],
        }


def engine_requirement_needs_newer(requirement: str) -> bool:
    """Return True when only a newer engine could satisfy the requirement.

    A profile requiring an older engine (for example ``<2.8``) is obsolete
    for the current engine, not a reason to ask the user to update the
    integration.
    """
    match = _REQUIREMENT_RE.fullmatch(requirement)
    if match is None:
        return False
    operator = match.group(1) or ">="
    try:
        required = Version(match.group(2))
        current = Version(ENGINE_VERSION)
    except InvalidVersion:
        return False
    if operator == ">=":
        return current < required
    if operator == ">":
        return current <= required
    if operator == "==":
        return required > current
    return False


def engine_manifest_is_newer(value: Any) -> bool:
    """Return True when the broker engine is newer than this integration."""
    if not isinstance(value, str):
        return False
    try:
        return Version(value) > Version(ENGINE_VERSION)
    except InvalidVersion:
        _LOGGER.warning("Invalid engine manifest version %r", value)
        return False


def engine_satisfies(requirement: str) -> bool:
    """Evaluate a simple version requirement against ENGINE_VERSION."""
    match = _REQUIREMENT_RE.fullmatch(requirement)
    if match is None:
        _LOGGER.warning("Invalid requires_engine %r", requirement)
        return False
    operator = match.group(1) or ">="
    try:
        required = Version(match.group(2))
        current = Version(ENGINE_VERSION)
    except InvalidVersion:
        _LOGGER.warning("Invalid requires_engine %r", requirement)
        return False
    if operator == ">=":
        return current >= required
    if operator == "<=":
        return current <= required
    if operator == ">":
        return current > required
    if operator == "<":
        return current < required
    return current == required

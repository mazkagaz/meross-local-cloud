#!/usr/bin/env python3
"""Verify cloud-owned Home Assistant unique_id fixtures.

The broker owns EntitySpec fixtures. The integration owns the final unique_id
because it depends on the device UUID and HA identity rules.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "unique_ids"
sys.path.insert(0, str(ROOT / "custom_components"))

from meross_local_cloud.common import calculate_id  # noqa: E402


def load_fixture(path: Path) -> Dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path}: fixture must be an object")
    return value


def check_fixture(fixture: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    uuid = fixture.get("device_uuid")
    entities = fixture.get("entities")
    if not isinstance(uuid, str) or not uuid:
        errors.append("device_uuid is required")
    if not isinstance(entities, dict):
        return errors + ["entities must be an object"]
    for key, value in entities.items():
        if not isinstance(value, str) or not value:
            errors.append(f"{key}: unique_id must be a string")
            continue
        # The fixture stores the final string; recompute it from the profile
        # identity when the optional identity block is present.
        identity = fixture.get("identity", {}).get(key)
        if identity is None:
            continue
        platform = identity.get("platform")
        channel = int(identity.get("channel") or 0)
        classifiers = identity.get("legacy_classifiers") or []
        identity_uuid = identity.get("device_uuid") or uuid
        expected = calculate_id(platform, identity_uuid, channel, classifiers)
        if expected != value:
            errors.append(f"{key}: expected {expected}, got {value}")
    return errors


def check_all(fixtures: Path = FIXTURES) -> List[str]:
    errors: List[str] = []
    if not fixtures.is_dir():
        return [f"missing fixture directory {fixtures}"]
    for path in sorted(fixtures.glob("*.json")):
        try:
            fixture = load_fixture(path)
        except Exception as error:  # noqa: BLE001 - report every fixture
            errors.append(f"{path.name}: {error}")
            continue
        for error in check_fixture(fixture):
            errors.append(f"{path.name}: {error}")
    return errors


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", default=str(FIXTURES))
    args = parser.parse_args(list(argv) if argv is not None else None)
    errors = check_all(Path(args.fixtures))
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if errors:
        return 1
    print("unique_id fixtures are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

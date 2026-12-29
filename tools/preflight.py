#!/usr/bin/env python3
"""Check the cloud fixtures and the broker pin before pushing."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BROKER = Path(os.environ.get(
    "MEROSS_BROKER_REPO", ROOT.parent / "meross-local-broker"))
PROFILES = (BROKER / "meross_local_broker" / "rootfs" / "opt" /
            "custom_broker" / "device_profiles")
FIXTURES = ROOT / "tests" / "fixtures" / "profiles"
PIN_RE = re.compile(r"^\s*ref:\s*([0-9a-f]{40})\s*$", re.MULTILINE)


def sync_or_check(sync_fixtures: bool) -> None:
    if not PROFILES.is_dir() or not FIXTURES.is_dir():
        print("preflight: broker profiles or cloud fixtures not found")
        return
    mismatched = []
    for fixture in sorted(FIXTURES.glob("*.yaml")):
        source = PROFILES / fixture.name
        if not source.is_file():
            continue
        if fixture.read_bytes() == source.read_bytes():
            continue
        mismatched.append(fixture.name)
        if sync_fixtures:
            fixture.write_bytes(source.read_bytes())
            print(f"preflight: synced {fixture}")
    if sync_fixtures and not mismatched:
        print("preflight: cloud fixtures already in sync")
    elif mismatched:
        raise SystemExit(
            "cloud profile fixtures differ from the broker profiles: "
            + ", ".join(mismatched)
            + "\nRun tools/preflight.py --sync-fixtures after the broker "
              "profile is final.")


def pin_checks() -> None:
    if not PROFILES.is_dir():
        return
    # Authoritative coherence of the two broker-contracts refs (tool from PR #221):
    # catches divergence, a missing ref or a broken broker block in ci.yaml/release.yaml.
    # broker_contracts_pin.py sits next to this file; make its directory importable whether
    # preflight is run as a script or imported as a module (e.g. under pytest).
    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        from broker_contracts_pin import check_pin
    except ModuleNotFoundError:
        raise SystemExit(
            "preflight: tools/broker_contracts_pin.py not found; "
            "update the cloud clone (PR #221)"
        ) from None
    if not check_pin(ROOT):
        raise SystemExit(
            "preflight: broker refs incoherent between ci.yaml and release.yaml "
            "(divergent, missing or broken block); "
            "run tools/broker_contracts_pin.py --check"
        )
    pins = set()
    for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yaml")):
        pins.update(PIN_RE.findall(workflow.read_text(encoding="utf-8")))
    if not pins:
        raise SystemExit("preflight: no broker commit pin found in workflows")
    for pin in sorted(pins):
        exists = subprocess.run(
            ["git", "-C", str(BROKER), "cat-file", "-e", f"{pin}^{{commit}}"],
            capture_output=True,
        ).returncode == 0
        if not exists:
            raise SystemExit(
                f"broker pin {pin[:10]} is not available locally; fetch the "
                "broker commit before pushing")
        stale = []
        for fixture in sorted(FIXTURES.glob("*.yaml")):
            relative = (PROFILES / fixture.name).relative_to(BROKER)
            source = subprocess.run(
                ["git", "-C", str(BROKER), "show", f"{pin}:{relative}"],
                capture_output=True,
            )
            if source.returncode != 0:
                continue
            if source.stdout != fixture.read_bytes():
                stale.append(fixture.name)
        if stale:
            raise SystemExit(
                f"broker pin {pin[:10]} does not contain the current cloud "
                "fixtures: " + ", ".join(stale)
                + "\nUpdate the pin after the broker profile commit is pushed.")


def docs_checks(fix: bool) -> None:
    translator = Path(__file__).resolve().parents[1] / "tools" / "check_docs_translations.py"
    command = [sys.executable, str(translator),
               "--update" if fix else "--check"]
    print("$ " + " ".join(command))
    subprocess.run(command, cwd=ROOT, check=True)
    identity = ROOT / "tools" / "check_unique_id_fixtures.py"
    command = [sys.executable, str(identity)]
    print("$ " + " ".join(command))
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync-fixtures", action="store_true",
                        help="copy matching broker profiles into cloud fixtures")
    parser.add_argument("--fix-docs", action="store_true",
                        help="refresh documentation translation hashes")
    args = parser.parse_args()
    try:
        docs_checks(args.fix_docs)
        sync_or_check(args.sync_fixtures)
        pin_checks()
    except subprocess.CalledProcessError as error:
        print(f"preflight: FAILED ({error.cmd[-1]})", file=sys.stderr)
        return 1
    print("preflight: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

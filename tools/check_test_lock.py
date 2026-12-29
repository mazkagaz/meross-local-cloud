#!/usr/bin/env python3
"""Verify that the test dependency lock matches the declared pins.

The CI and the Release workflow install the test dependencies from
``tests/requirements_test.lock`` (hashed, deterministic) instead of resolving
``tests/requirements_test.txt`` freshly. This checker ensures the lock has not
drifted from the direct pins declared in ``tests/requirements_test.txt``:

- forward: every declared ``name==version`` pin is installed at exactly that
  version (catches a declaration that was bumped/edited without regenerating
  the lock);
- reverse (best-effort): every direct pin recorded in the lock (its ``# via``
  block references ``-r tests/requirements_test.txt``) is still declared
  (catches a pin removed from the declaration without regenerating the lock).
  If the lock marker format is not recognised this direction returns an empty
  set, so it degrades to a safe no-op and never fails spuriously.

Exit code 0 when consistent, 1 otherwise.
"""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import re
import sys
from pathlib import Path
from typing import Callable, Dict, List, Set

PIN_RE = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s;]+)")


def normalize(name: str) -> str:
    """Return the PEP 503 normalized project name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_declared(text: str) -> Dict[str, str]:
    """Return the direct ``name==version`` pins declared in requirements_test.txt."""
    declared: Dict[str, str] = {}
    for line in text.splitlines():
        match = PIN_RE.match(line.strip())
        if match:
            declared[normalize(match.group(1))] = match.group(2)
    return declared


def parse_lock_direct(text: str, source_marker: str) -> Set[str]:
    """Return the normalized names of the lock's direct pins.

    A direct pin is a top-level ``name==version`` entry whose comment block
    references the requirements source (``-r <source>``). Transitive entries are
    ignored. Returns an empty set when the marker format is not recognised, so
    the reverse check degrades to a safe no-op rather than failing spuriously.
    """
    direct: Set[str] = set()
    current: str | None = None
    for line in text.splitlines():
        if line and not line[0].isspace():
            # Top-level line: a new entry (or a header comment, which resets).
            match = PIN_RE.match(line)
            current = match.group(1) if match else None
            continue
        stripped = line.strip()
        if current and stripped.startswith("#") and source_marker in stripped:
            direct.add(normalize(current))
    return direct


def check(
    declared: Dict[str, str],
    lock_direct: Set[str],
    version_of: Callable[[str], str],
) -> List[str]:
    """Return the consistency errors between the declaration and the lock."""
    errors: List[str] = []
    for name, version in declared.items():
        try:
            installed = version_of(name)
        except metadata.PackageNotFoundError:
            errors.append(f"{name}: declared {version} but not installed")
            continue
        if installed != version:
            errors.append(f"{name}: declared {version} but lock installed {installed}")
    for name in sorted(lock_direct):
        if name not in declared:
            errors.append(f"{name}: direct pin in the lock but removed from the declaration")
    return errors


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirements", default="tests/requirements_test.txt")
    parser.add_argument("--lock", default="tests/requirements_test.lock")
    args = parser.parse_args(argv)

    declared = parse_declared(Path(args.requirements).read_text(encoding="utf-8"))
    if not declared:
        print(f"no pinned requirements found in {args.requirements}", file=sys.stderr)
        return 1
    lock_direct = parse_lock_direct(
        Path(args.lock).read_text(encoding="utf-8"),
        source_marker=f"-r {args.requirements}",
    )
    errors = check(declared, lock_direct, metadata.version)
    if errors:
        print("lock/declaration mismatch:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(f"lock matches {len(declared)} declared pin(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

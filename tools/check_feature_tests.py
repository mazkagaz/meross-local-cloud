#!/usr/bin/env python3
"""Enforce the feature-test policy for a pull request.

A behaviour change must bring both a unit test and a functional test file.
The path patterns are repository-specific and live in
``tools/test_gate_paths.json``.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Iterable


def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatchcase(path, pattern) for pattern in patterns)


def _rule_matches(path: str, rule: dict) -> bool:
    return _matches(path, rule.get("include", [])) and not _matches(
        path, rule.get("exclude", [])
    )


def evaluate(changed_paths: Iterable[str], config: dict) -> tuple[list[tuple[str, dict]], list[str]]:
    """Return (classified code files, missing test layers)."""
    classified: list[tuple[str, dict]] = []
    for path in changed_paths:
        for rule in config["rules"]:
            if _rule_matches(path, rule):
                classified.append((path, rule))
                break

    changed = set(changed_paths)
    unit_changed = _has_changed_tests(changed, config["unit_tests"])
    functional_changed = _has_changed_tests(changed, config["functional_tests"])

    missing: list[str] = []
    if any(rule.get("unit", True) for _, rule in classified) and not unit_changed:
        missing.append("unit")
    if any(rule.get("functional", True) for _, rule in classified) and not functional_changed:
        missing.append("functional")
    return classified, missing


def _has_changed_tests(changed: set[str], test_config: dict) -> bool:
    include = test_config.get("include", [])
    exclude = test_config.get("exclude", [])
    return any(
        _matches(path, include) and not _matches(path, exclude)
        for path in changed
    )


def _git_diff(base: str, head: str) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-status", "--diff-filter=ACMR", f"{base}...{head}"],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    paths: list[str] = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        # Rename/copy entries have: R100<TAB>old<TAB>new
        paths.append(parts[-1])
    return paths


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, help="PR base commit")
    parser.add_argument("--head", default="HEAD", help="PR head commit")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).with_name("test_gate_paths.json"),
    )
    parser.add_argument(
        "--exception",
        default="",
        help="Reviewed exception label or reason; skips the blocking failure",
    )
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    changed = _git_diff(args.base, args.head)
    classified, missing = evaluate(changed, config)

    if not classified:
        print("feature-test gate: no behaviour code changed")
        return 0

    print("feature-test gate: behaviour files")
    for path, rule in classified:
        print(f"  {path} ({rule['name']})")

    if not missing:
        print("feature-test gate: unit and functional requirements satisfied")
        return 0

    detail = ", ".join(missing)
    if args.exception:
        print(
            f"feature-test gate: WARNING missing {detail}; "
            f"exception accepted: {args.exception}"
        )
        return 0

    print(f"feature-test gate: FAIL missing {detail} test change(s)")
    print(
        "Add a test file in the repository unit-test and functional-test paths "
        "or apply the reviewed test-gate:exception label."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())

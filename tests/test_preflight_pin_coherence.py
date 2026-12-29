#!/usr/bin/env python3
"""Tests for the broker-refs coherence gate added to ``tools/preflight.py``.

The gate calls ``broker_contracts_pin.check_pin(ROOT)`` (authoritative) and fails
loudly on divergent refs, a missing ref or a broken broker block.  These tests
point the module globals at temporary directories so no real file is touched.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tools import preflight

OLD = "799aa5d419bb6b54f2caacc95c79059db75d5077"
NEW = "1111111111111111111111111111111111111111"
ACTION_SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"

TEMPLATE = """name: CI
on: push
jobs:
  tests:
    steps:
      - uses: actions/checkout@{action} # v7
      - name: Check out the broker contracts (pinned)
        uses: actions/checkout@{action} # v7
        with:
          repository: mazkagaz/meross-local-broker
          ref: {sha}
          path: broker-src
"""


def _write_workflows(root: Path, ci_sha: str, release_sha: str) -> None:
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True, exist_ok=True)
    (workflows / "ci.yaml").write_text(
        TEMPLATE.format(action=ACTION_SHA, sha=ci_sha), encoding="utf-8")
    (workflows / "release.yaml").write_text(
        TEMPLATE.format(action=ACTION_SHA, sha=release_sha), encoding="utf-8")


def _make_broker_repo(path: Path) -> str:
    """Create a local git repo and return its HEAD commit sha."""
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "t@example.com"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "t"], check=True)
    (path / "f.txt").write_text("x", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "f.txt"], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-q", "-m", "c"], check=True)
    return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()


def _patch_globals(monkeypatch, root: Path, broker: Path, fixtures: Path, profiles: Path) -> None:
    monkeypatch.setattr(preflight, "ROOT", root)
    monkeypatch.setattr(preflight, "BROKER", broker)
    monkeypatch.setattr(preflight, "FIXTURES", fixtures)
    monkeypatch.setattr(preflight, "PROFILES", profiles)


def test_divergent_refs_raise(tmp_path, monkeypatch):
    root = tmp_path / "cloud"
    _write_workflows(root, OLD, NEW)
    # PROFILES must exist to pass the guard; the coherence check fires before the loop.
    _patch_globals(monkeypatch, root, tmp_path / "broker", tmp_path / "fixtures", tmp_path)
    with pytest.raises(SystemExit):
        preflight.pin_checks()


def test_missing_ref_raises(tmp_path, monkeypatch):
    root = tmp_path / "cloud"
    _write_workflows(root, OLD, OLD)
    release = root / ".github" / "workflows" / "release.yaml"
    release.write_text(release.read_text(encoding="utf-8").replace(f"          ref: {OLD}\n", ""),
                       encoding="utf-8")
    _patch_globals(monkeypatch, root, tmp_path / "broker", tmp_path / "fixtures", tmp_path)
    with pytest.raises(SystemExit):
        preflight.pin_checks()


def test_coherent_refs_pass(tmp_path, monkeypatch):
    broker = tmp_path / "broker"
    sha = _make_broker_repo(broker)
    root = tmp_path / "cloud"
    _write_workflows(root, sha, sha)
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()  # empty: the fixtures loop is a no-op, only the existence check runs
    _patch_globals(monkeypatch, root, broker, fixtures, tmp_path)
    preflight.pin_checks()  # must not raise

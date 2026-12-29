#!/usr/bin/env python3
"""Tests for the broker-contracts pin update tool."""
from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from tools import broker_contracts_pin as pin

OLD = "799aa5d419bb6b54f2caacc95c79059db75d5077"
NEW = "1111111111111111111111111111111111111111"
OTHER = "2222222222222222222222222222222222222222"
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
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7
"""


def _workflow(sha: str, extra: str = "") -> str:
    return TEMPLATE.format(action=ACTION_SHA, sha=sha) + extra


def _make_root(tmp_path: Path, ci_sha: str = OLD, release_sha: str = OLD,
               ci_extra: str = "", release_extra: str = "") -> Path:
    root = tmp_path / "cloud"
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yaml").write_text(_workflow(ci_sha, ci_extra), encoding="utf-8")
    (workflows / "release.yaml").write_text(_workflow(release_sha, release_extra), encoding="utf-8")
    return root


def _read(root: Path, name: str) -> str:
    return (root / ".github" / "workflows" / name).read_text(encoding="utf-8")


def _make_git_repo(path: Path, with_origin_main: bool = True) -> str:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "t@example.com"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "t"], check=True)
    (path / "f.txt").write_text("x", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "f.txt"], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-q", "-m", "c"], check=True)
    sha = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"],
                         capture_output=True, text=True, check=True).stdout.strip()
    if with_origin_main:
        subprocess.run(["git", "-C", str(path), "update-ref", "refs/remotes/origin/main", sha],
                       check=True)
    return sha


def test_update_valid_both_workflows(tmp_path):
    root = _make_root(tmp_path)
    pin.update_pin(root, NEW, broker_repo=None)
    assert f"ref: {NEW}" in _read(root, "ci.yaml")
    assert f"ref: {NEW}" in _read(root, "release.yaml")
    assert pin.check_pin(root) is True
    # the action pins (uses: …@sha) are untouched
    assert f"uses: actions/checkout@{ACTION_SHA}" in _read(root, "ci.yaml")


def test_idempotent_same_sha(tmp_path):
    root = _make_root(tmp_path)
    before = _read(root, "ci.yaml")
    pin.update_pin(root, OLD, broker_repo=None)
    assert _read(root, "ci.yaml") == before


def test_check_ok_and_divergent(tmp_path):
    root = _make_root(tmp_path)
    assert pin.check_pin(root) is True
    divergent = _make_root(tmp_path / "d", ci_sha=OLD, release_sha=NEW)
    assert pin.check_pin(divergent) is False


def test_invalid_sha_format_refused_without_write(tmp_path):
    root = _make_root(tmp_path)
    before = _read(root, "ci.yaml")
    with pytest.raises(pin.PinError):
        pin.update_pin(root, "not-a-sha", broker_repo=None)
    assert _read(root, "ci.yaml") == before


def test_divergent_initial_refs_refused(tmp_path):
    root = _make_root(tmp_path, ci_sha=OLD, release_sha=NEW)
    before_ci, before_rel = _read(root, "ci.yaml"), _read(root, "release.yaml")
    with pytest.raises(pin.PinError):
        pin.update_pin(root, OTHER, broker_repo=None)
    assert _read(root, "ci.yaml") == before_ci
    assert _read(root, "release.yaml") == before_rel


def test_missing_ref_refused(tmp_path):
    root = _make_root(tmp_path)
    ci = root / ".github" / "workflows" / "ci.yaml"
    ci.write_text(_read(root, "ci.yaml").replace(f"          ref: {OLD}\n", ""), encoding="utf-8")
    with pytest.raises(pin.PinError):
        pin.update_pin(root, NEW, broker_repo=None)


def test_duplicated_broker_block_refused(tmp_path):
    block = (
        "      - name: Dup broker\n"
        "        uses: actions/checkout@" + ACTION_SHA + " # v7\n"
        "        with:\n"
        "          repository: mazkagaz/meross-local-broker\n"
        "          ref: " + OTHER + "\n"
        "          path: broker-src\n"
    )
    root = _make_root(tmp_path, ci_extra=block)
    with pytest.raises(pin.PinError):
        pin.update_pin(root, NEW, broker_repo=None)


def test_ambiguous_extra_ref_refused(tmp_path):
    root = _make_root(tmp_path, ci_extra=f"          ref: {OTHER}\n")
    with pytest.raises(pin.PinError):
        pin.update_pin(root, NEW, broker_repo=None)


def test_other_checkout_and_ref_main_not_touched(tmp_path):
    # a non-40-hex ref (ref: main) and another repository must not confuse the tool
    extra = (
        "      - name: Other checkout\n"
        "        uses: actions/checkout@" + ACTION_SHA + " # v7\n"
        "        with:\n"
        "          repository: mazkagaz/other-repo\n"
        "          ref: main\n"
    )
    root = _make_root(tmp_path, ci_extra=extra)
    pin.update_pin(root, NEW, broker_repo=None)
    content = _read(root, "ci.yaml")
    assert f"ref: {NEW}" in content
    assert "ref: main" in content  # the other checkout is untouched
    assert "repository: mazkagaz/other-repo" in content


def test_unknown_sha_blocked_with_broker_repo_but_ignored_without(tmp_path):
    root = _make_root(tmp_path)
    repo = tmp_path / "broker"
    _make_git_repo(repo, with_origin_main=True)  # does not contain NEW
    with pytest.raises(pin.PinError):
        pin.update_pin(root, NEW, broker_repo=repo)
    assert f"ref: {OLD}" in _read(root, "ci.yaml")  # unchanged
    # without --broker-repo the validation is skipped and the update succeeds
    pin.update_pin(root, NEW, broker_repo=None)
    assert f"ref: {NEW}" in _read(root, "ci.yaml")


def test_commit_validated_when_present(tmp_path):
    root = _make_root(tmp_path)
    repo = tmp_path / "broker"
    sha = _make_git_repo(repo, with_origin_main=True)
    pin.update_pin(root, sha, broker_repo=repo)  # exists and is ancestor of origin/main
    assert f"ref: {sha}" in _read(root, "ci.yaml")


def test_broker_repo_without_origin_main_explicit_error(tmp_path):
    root = _make_root(tmp_path)
    repo = tmp_path / "broker"
    sha = _make_git_repo(repo, with_origin_main=False)
    with pytest.raises(pin.PinError) as excinfo:
        pin.update_pin(root, sha, broker_repo=repo)
    assert "origin/main" in str(excinfo.value)


def test_rollback_when_second_replace_fails(tmp_path, monkeypatch):
    root = _make_root(tmp_path)
    before_ci, before_rel = _read(root, "ci.yaml"), _read(root, "release.yaml")
    real_replace = pin._atomic_replace
    calls = {"n": 0}

    def fake_replace(src, dst):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("simulated failure on the second replace")
        return real_replace(src, dst)

    monkeypatch.setattr(pin, "_atomic_replace", fake_replace)
    with pytest.raises(OSError):
        pin.update_pin(root, NEW, broker_repo=None)
    # inter-file rollback: both files are back to their initial state
    assert _read(root, "ci.yaml") == before_ci
    assert _read(root, "release.yaml") == before_rel


def test_file_mode_preserved(tmp_path):
    root = _make_root(tmp_path)
    for name in ("ci.yaml", "release.yaml"):
        os.chmod(root / ".github" / "workflows" / name, 0o664)
    pin.update_pin(root, NEW, broker_repo=None)
    for name in ("ci.yaml", "release.yaml"):
        mode = stat.S_IMODE((root / ".github" / "workflows" / name).stat().st_mode)
        assert mode == 0o664


def test_sha_with_trailing_newline_refused(tmp_path):
    root = _make_root(tmp_path)
    before = _read(root, "ci.yaml")
    with pytest.raises(pin.PinError):
        pin.update_pin(root, NEW + "\n", broker_repo=None)
    assert _read(root, "ci.yaml") == before


def test_missing_workflow_file_clean_error(tmp_path):
    root = tmp_path / "empty"  # no .github/workflows
    root.mkdir()
    with pytest.raises(pin.PinError) as excinfo:
        pin.update_pin(root, NEW, broker_repo=None)
    assert "not found" in str(excinfo.value)
    # the CLI returns 1 cleanly (no traceback)
    assert pin.main(["--root", str(root), "--check"]) == 1

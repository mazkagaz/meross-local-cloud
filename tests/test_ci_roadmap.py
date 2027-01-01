#!/usr/bin/env python3
"""Execute the real Roadmap workflow step against disposable Git merges."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
from typing import TypeAlias

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yaml"
DOCUMENT = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
STEP = next(
    step
    for step in DOCUMENT["jobs"]["roadmap"]["steps"]
    if step.get("name") == "Require roadmap update"
)
SCRIPT = STEP["run"]

BOT = "dependabot[bot]"
VALID_REF = "dependabot/github_actions/github-actions-9430a8089c"
HUMAN_REF = "maintainer-branch"
EXEMPTION_MESSAGE = "Dependabot GitHub Actions update: roadmap not required."
ERROR_PREFIX = "::error file=docs/ROADMAP.md::"
REAL_GIT = shutil.which("git")
assert REAL_GIT is not None

Operation: TypeAlias = tuple[str, str, str | None]

BASE_FILES = {
    ".github/workflows/ci.yaml": "base\n",
    ".github/workflows/old.yaml": "same\n",
    ".github/workflows/reusable.yaml": "base\n",
    ".github/workflows-evil/file": "base\n",
    "custom_components/meross_local_cloud/__init__.py": "base\n",
    "custom_components/meross_local_cloud/old.py": "same\n",
    "docs/ROADMAP.md": "base\n",
    "docs/other.md": "base\n",
}

WORKFLOW_WRITE = ("write", ".github/workflows/ci.yaml", "changed\n")
CODE_WRITE = (
    "write",
    "custom_components/meross_local_cloud/__init__.py",
    "changed\n",
)
OTHER_DOC_WRITE = ("write", "docs/other.md", "changed\n")
ROADMAP_WRITE = ("write", "docs/ROADMAP.md", "changed\n")


@dataclass(frozen=True)
class Case:
    name: str
    operations: tuple[Operation, ...] = ()
    expected: int = 1
    author: str = "human"
    actor: str = "maintainer"
    head_ref: str = HUMAN_REF
    body: str = ""
    expected_exemption: bool | None = None
    marker_only: bool = False
    default_paths: frozenset[str] | None = None
    no_renames_paths: frozenset[str] | None = None


@dataclass(frozen=True)
class Outcome:
    returncode: int
    stdout: str
    stderr: str
    default_paths: frozenset[str]
    no_renames_paths: frozenset[str]

    @property
    def exemption_message(self) -> bool:
        return EXEMPTION_MESSAGE in self.stdout


def bot_case(name: str, operations: tuple[Operation, ...], expected: int, **kwargs) -> Case:
    kwargs.setdefault("author", BOT)
    kwargs.setdefault("head_ref", VALID_REF)
    return Case(
        name=name,
        operations=operations,
        expected=expected,
        **kwargs,
    )


def base_env() -> dict[str, str]:
    """Isolate Git from user/system configuration and record the fixed keys."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update({
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "LC_ALL": "C",
    })
    return env


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=base_env(),
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=20,
    )
    return result.stdout.strip()


def write_file(repo: Path, relative: str, content: str) -> None:
    target = repo / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def make_merge_repo(root: Path, operations: tuple[Operation, ...]) -> Path:
    repo = root / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "ci-roadmap@example.invalid")
    git(repo, "config", "user.name", "CI Roadmap Test")
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "config", "diff.renames", "true")
    git(repo, "config", "diff.renameLimit", "1000")
    for relative, content in BASE_FILES.items():
        write_file(repo, relative, content)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")

    git(repo, "checkout", "-q", "-b", "head")
    for operation, relative, value in operations:
        if operation == "write":
            assert value is not None
            write_file(repo, relative, value)
        elif operation == "delete":
            (repo / relative).unlink()
        elif operation == "rename":
            assert value is not None
            target = repo / value
            target.parent.mkdir(parents=True, exist_ok=True)
            git(repo, "mv", relative, value)
        else:
            raise AssertionError(operation)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", "head")
    head = git(repo, "rev-parse", "HEAD")

    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "head", "-m", "merge")
    assert git(repo, "rev-parse", "HEAD^1") == base
    assert git(repo, "rev-parse", "HEAD^2") == head
    return repo


def run_gate(
    repo: Path, case: Case, gate_env: dict[str, str] | None = None
) -> Outcome:
    env = base_env()
    env.update({
        "PR_BODY": case.body,
        "PR_AUTHOR": case.author,
        "ACTOR": case.actor,
        "PR_HEAD_REF": case.head_ref,
    })
    if gate_env:
        env.update(gate_env)
    result = subprocess.run(
        ["bash", "-e", "-c", SCRIPT],
        cwd=repo,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=20,
    )
    default_paths = git(repo, "diff", "--name-only", "HEAD^1...HEAD").splitlines()
    no_renames_paths = git(
        repo, "diff", "--name-only", "--no-renames", "HEAD^1...HEAD"
    ).splitlines()
    return Outcome(
        returncode=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
        default_paths=frozenset(default_paths),
        no_renames_paths=frozenset(no_renames_paths),
    )


def execute_case(tmp_path: Path, case: Case) -> Outcome:
    repo = make_merge_repo(tmp_path / case.name, case.operations)
    return run_gate(repo, case)


def make_git_stub(root: Path) -> tuple[Path, Path]:
    """Return a PATH stub and a marker written only by the second diff."""
    root.mkdir(parents=True)
    stub_dir = root / "bin"
    stub_dir.mkdir()
    marker = root / "second-diff-called"
    script = stub_dir / "git"
    template = """#!/bin/bash
if [[ "$1" == "diff" ]]; then
  if [[ " $* " == *" --no-renames "* ]]; then
    touch "$CI_ROADMAP_STUB_MARKER"
    case "$CI_ROADMAP_STUB_MODE" in
      roadmap_accept)
        exit 99
        ;;
      exemption_error)
        exit 2
        ;;
      roadmap_error)
        exit 0
        ;;
    esac
  else
    case "$CI_ROADMAP_STUB_MODE" in
      roadmap_accept)
        echo 'docs/ROADMAP.md'
        exit 0
        ;;
      roadmap_error)
        exit 1
        ;;
      exemption_error)
        exit 0
        ;;
    esac
  fi
fi
exec __REAL_GIT__ "$@"
"""
    script.write_text(template.replace("__REAL_GIT__", REAL_GIT), encoding="utf-8")
    script.chmod(0o755)
    return stub_dir, marker


def stub_env(stub_dir: Path, marker: Path, mode: str) -> dict[str, str]:
    return {
        "PATH": str(stub_dir) + os.pathsep + base_env().get("PATH", ""),
        "CI_ROADMAP_STUB_MODE": mode,
        "CI_ROADMAP_STUB_MARKER": str(marker),
    }


def assert_outcome(outcome: Outcome, case: Case) -> None:
    assert outcome.returncode == case.expected, outcome
    assert outcome.stderr == "", outcome.stderr
    if case.expected == 1:
        assert ERROR_PREFIX in outcome.stdout, outcome.stdout
    if case.expected_exemption is not None:
        assert outcome.exemption_message is case.expected_exemption, outcome.stdout
    if case.default_paths is not None:
        assert outcome.default_paths == case.default_paths
    if case.no_renames_paths is not None:
        assert outcome.no_renames_paths == case.no_renames_paths
    if case.marker_only:
        # Roadmap did not accept and the exemption did not run: only the
        # existing body marker can explain this successful return code.
        assert "docs/ROADMAP.md" not in outcome.default_paths
        assert not outcome.exemption_message
        assert outcome.returncode == 0


GENERAL_CASES = [
    bot_case(
        "workflow_only_dependabot",
        (WORKFLOW_WRITE,),
        0,
        expected_exemption=True,
    ),
    Case(
        name="workflow_only_actor_fallback_rejected",
        operations=(WORKFLOW_WRITE,),
        actor=BOT,
        head_ref=VALID_REF,
        expected_exemption=False,
    ),
    Case(
        name="workflow_only_human",
        operations=(WORKFLOW_WRITE,),
        expected_exemption=False,
    ),
    bot_case(
        "workflow_only_pip_head_ref_rejected",
        (WORKFLOW_WRITE,),
        1,
        head_ref="dependabot/pip/example-1.0",
        expected_exemption=False,
    ),
    bot_case(
        "workflow_only_head_ref_lookalike_rejected",
        (WORKFLOW_WRITE,),
        1,
        head_ref="dependabot/github_actions_evil/example",
        expected_exemption=False,
    ),
    bot_case(
        "workflow_only_missing_head_ref_rejected",
        (WORKFLOW_WRITE,),
        1,
        head_ref="",
        expected_exemption=False,
    ),
    bot_case(
        "nested_workflow_only_dependabot",
        (("write", ".github/workflows/reusable.yaml", "changed\n"),),
        0,
        expected_exemption=True,
    ),
    bot_case(
        "workflow_path_lookalike_rejected",
        (("write", ".github/workflows-evil/file", "changed\n"),),
        1,
        expected_exemption=False,
    ),
    bot_case(
        "workflow_and_code_rejected",
        (WORKFLOW_WRITE, CODE_WRITE),
        1,
        expected_exemption=False,
    ),
    bot_case(
        "workflow_and_other_doc_rejected",
        (WORKFLOW_WRITE, OTHER_DOC_WRITE),
        1,
        expected_exemption=False,
    ),
    bot_case(
        "delete_code_rejected",
        (("delete", "custom_components/meross_local_cloud/old.py", None),),
        1,
        expected_exemption=False,
    ),
    bot_case("empty_diff_dependabot_rejected", (), 1, expected_exemption=False),
    Case(
        name="empty_diff_marker_accepted",
        body="Roadmap: none",
        expected=0,
        expected_exemption=False,
        marker_only=True,
    ),
    Case(
        name="exact_marker_mixed_accepted",
        operations=(WORKFLOW_WRITE, CODE_WRITE),
        body="Roadmap: none",
        expected=0,
        expected_exemption=False,
        marker_only=True,
    ),
    Case(
        name="case_whitespace_marker_mixed_accepted",
        operations=(WORKFLOW_WRITE, CODE_WRITE),
        body="  roadmap: NONE  ",
        expected=0,
        expected_exemption=False,
        marker_only=True,
    ),
    bot_case(
        "nonexact_marker_mixed_rejected",
        (WORKFLOW_WRITE, OTHER_DOC_WRITE),
        1,
        body="Roadmap: none please",
        expected_exemption=False,
    ),
    Case(
        name="roadmap_changed_mixed_accepted",
        operations=(WORKFLOW_WRITE, CODE_WRITE, ROADMAP_WRITE),
        expected=0,
        expected_exemption=False,
    ),
]

RENAME_CASES = [
    bot_case(
        "rename_code_to_workflow_without_marker",
        (("rename", "custom_components/meross_local_cloud/old.py", ".github/workflows/new.yaml"),),
        1,
        expected_exemption=False,
        default_paths=frozenset({".github/workflows/new.yaml"}),
        no_renames_paths=frozenset({
            ".github/workflows/new.yaml",
            "custom_components/meross_local_cloud/old.py",
        }),
    ),
    bot_case(
        "rename_code_to_workflow_with_marker",
        (("rename", "custom_components/meross_local_cloud/old.py", ".github/workflows/new.yaml"),),
        0,
        body="Roadmap: none",
        expected_exemption=False,
        marker_only=True,
        default_paths=frozenset({".github/workflows/new.yaml"}),
        no_renames_paths=frozenset({
            ".github/workflows/new.yaml",
            "custom_components/meross_local_cloud/old.py",
        }),
    ),
    bot_case(
        "rename_workflow_to_code_without_marker",
        (("rename", ".github/workflows/old.yaml", "custom_components/meross_local_cloud/new.py"),),
        1,
        expected_exemption=False,
        default_paths=frozenset({"custom_components/meross_local_cloud/new.py"}),
        no_renames_paths=frozenset({
            ".github/workflows/old.yaml",
            "custom_components/meross_local_cloud/new.py",
        }),
    ),
    bot_case(
        "rename_roadmap_to_workflow_dependabot_without_marker",
        (("rename", "docs/ROADMAP.md", ".github/workflows/new.yaml"),),
        1,
        expected_exemption=False,
        default_paths=frozenset({".github/workflows/new.yaml"}),
        no_renames_paths=frozenset({
            ".github/workflows/new.yaml",
            "docs/ROADMAP.md",
        }),
    ),
    bot_case(
        "rename_roadmap_to_workflow_dependabot_with_marker",
        (("rename", "docs/ROADMAP.md", ".github/workflows/new.yaml"),),
        0,
        body="Roadmap: none",
        expected_exemption=False,
        marker_only=True,
        default_paths=frozenset({".github/workflows/new.yaml"}),
        no_renames_paths=frozenset({
            ".github/workflows/new.yaml",
            "docs/ROADMAP.md",
        }),
    ),
    Case(
        name="rename_roadmap_to_workflow_human_without_marker",
        operations=(("rename", "docs/ROADMAP.md", ".github/workflows/new.yaml"),),
        expected_exemption=False,
        default_paths=frozenset({".github/workflows/new.yaml"}),
        no_renames_paths=frozenset({
            ".github/workflows/new.yaml",
            "docs/ROADMAP.md",
        }),
    ),
    Case(
        name="rename_roadmap_to_workflow_human_with_marker",
        operations=(("rename", "docs/ROADMAP.md", ".github/workflows/new.yaml"),),
        expected=0,
        body="Roadmap: none",
        expected_exemption=False,
        marker_only=True,
        default_paths=frozenset({".github/workflows/new.yaml"}),
        no_renames_paths=frozenset({
            ".github/workflows/new.yaml",
            "docs/ROADMAP.md",
        }),
    ),
    Case(
        name="rename_roadmap_to_other_human_without_marker",
        operations=(("rename", "docs/ROADMAP.md", "docs/renamed.md"),),
        expected_exemption=False,
        default_paths=frozenset({"docs/renamed.md"}),
        no_renames_paths=frozenset({"docs/ROADMAP.md", "docs/renamed.md"}),
    ),
    Case(
        name="rename_roadmap_to_other_human_with_marker",
        operations=(("rename", "docs/ROADMAP.md", "docs/renamed.md"),),
        expected=0,
        body="Roadmap: none",
        expected_exemption=False,
        marker_only=True,
        default_paths=frozenset({"docs/renamed.md"}),
        no_renames_paths=frozenset({"docs/ROADMAP.md", "docs/renamed.md"}),
    ),
]


def test_step_wiring_uses_narrow_identity_and_scoped_diff() -> None:
    assert STEP["env"] == {
        "PR_BODY": "${{ github.event.pull_request.body }}",
        "PR_AUTHOR": "${{ github.event.pull_request.user.login }}",
        "PR_HEAD_REF": "${{ github.event.pull_request.head.ref }}",
    }
    roadmap_check = 'if git diff --name-only "$BASE_SHA"...HEAD | grep -qx \'docs/ROADMAP.md\'; then'
    exemption_diff = 'changed_exemption=$(git diff --name-only --no-renames "$BASE_SHA"...HEAD)'
    assert roadmap_check in SCRIPT
    assert exemption_diff in SCRIPT
    assert SCRIPT.index(roadmap_check) < SCRIPT.index(exemption_diff)
    assert '"$PR_AUTHOR" == "dependabot[bot]" && "$PR_HEAD_REF" == dependabot/github_actions/*' in SCRIPT
    assert '|| "$ACTOR"' not in SCRIPT
    assert 'printf \'%s\\n\' "$changed_exemption" | grep -qvE' in SCRIPT


def test_git_environment_is_pinned(tmp_path: Path) -> None:
    repo = make_merge_repo(tmp_path / "git-environment", ())
    assert git(repo, "config", "--get", "diff.renames") == "true"
    assert git(repo, "config", "--get", "diff.renameLimit") == "1000"
    assert git(repo, "config", "--get", "commit.gpgsign") == "false"
    env = base_env()
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_CONFIG_GLOBAL"] == os.devnull
    assert env["LC_ALL"] == "C"
    assert sorted(key for key in env if key.startswith("GIT_")) == [
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_NOSYSTEM",
    ]


def test_roadmap_accept_skips_exemption_diff(tmp_path: Path) -> None:
    repo = make_merge_repo(tmp_path / "roadmap-accept", ())
    stub_dir, marker = make_git_stub(tmp_path / "roadmap-accept-stub")
    outcome = run_gate(
        repo,
        Case(name="roadmap-accept", expected=0),
        gate_env=stub_env(stub_dir, marker, "roadmap_accept"),
    )
    assert outcome.returncode == 0
    assert not marker.exists(), "the exemption diff ran before the Roadmap exit"


def test_default_diff_error_preserves_original_marker_path(tmp_path: Path) -> None:
    repo = make_merge_repo(tmp_path / "default-diff-error", ())
    stub_dir, marker = make_git_stub(tmp_path / "default-diff-error-stub")
    outcome = run_gate(
        repo,
        Case(name="default-diff-error", expected=0, body="Roadmap: none"),
        gate_env=stub_env(stub_dir, marker, "roadmap_error"),
    )
    # The original pipeline is an if condition: its diff failure does not
    # trigger bash -e, so the existing marker can still be evaluated.
    assert outcome.returncode == 0
    assert not outcome.exemption_message
    assert marker.exists(), "the second diff was not reached after the default diff error"


def test_exemption_diff_error_stops_before_marker(tmp_path: Path) -> None:
    repo = make_merge_repo(tmp_path / "exemption-diff-error", ())
    stub_dir, marker = make_git_stub(tmp_path / "exemption-diff-error-stub")
    outcome = run_gate(
        repo,
        Case(name="exemption-diff-error", expected=2, body="Roadmap: none"),
        gate_env=stub_env(stub_dir, marker, "exemption_error"),
    )
    assert outcome.returncode == 2
    assert ERROR_PREFIX not in outcome.stdout
    assert not outcome.exemption_message
    assert marker.exists(), "the failing second diff was not called"


@pytest.mark.parametrize("case", GENERAL_CASES, ids=lambda case: case.name)
def test_general_roadmap_cases(tmp_path: Path, case: Case) -> None:
    assert_outcome(execute_case(tmp_path, case), case)


@pytest.mark.parametrize("case", RENAME_CASES, ids=lambda case: case.name)
def test_rename_roadmap_cases(tmp_path: Path, case: Case) -> None:
    assert_outcome(execute_case(tmp_path, case), case)

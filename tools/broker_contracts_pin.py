#!/usr/bin/env python3
"""Update the pinned broker-contracts commit in the cloud workflows atomically.

The broker-contracts pin is a 40-hex commit referenced by the broker checkout
block (``repository: mazkagaz/meross-local-broker`` / ``ref:`` / ``path: broker-src``)
in ``.github/workflows/ci.yaml`` and ``.github/workflows/release.yaml``.  This
tool updates both references atomically — with inter-file rollback — and can
check them, so a re-pin cannot forget one of the two files.

It never commits, tags or releases.  It only edits the two workflow files.
"""
from __future__ import annotations

import argparse
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

TARGETS = (".github/workflows/ci.yaml", ".github/workflows/release.yaml")
BROKER_REPOSITORY = "repository: mazkagaz/meross-local-broker"
BROKER_PATH = "path: broker-src"
SHA_RE = re.compile(r"[0-9a-f]{40}")
REF_LINE_RE = re.compile(r"^ref:\s*([0-9a-f]{40})$")
ANY_REF40_RE = re.compile(r"^ref:\s*[0-9a-f]{40}$")


class PinError(Exception):
    """Raised when the pin cannot be read or updated safely."""


def _indent(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def find_broker_ref(lines: list[str], name: str) -> tuple[int, str]:
    """Return ``(line_index, sha)`` of the broker-contracts ``ref:`` in *lines*.

    Raises :class:`PinError` if the broker block is absent, duplicated, malformed
    or if another ambiguous 40-hex ``ref:`` is present in the file.
    """
    repo_idx = [i for i, line in enumerate(lines) if line.strip() == BROKER_REPOSITORY]
    if len(repo_idx) != 1:
        raise PinError(
            f"{name}: expected exactly one '{BROKER_REPOSITORY}' block, found {len(repo_idx)}"
        )
    ri = repo_idx[0]
    ind = _indent(lines[ri])
    ref_idx = None
    for j in range(ri + 1, len(lines)):
        line = lines[j]
        if not line.strip():
            continue
        cur = _indent(line)
        if len(cur) < len(ind):
            break  # dedented out of the block
        if line.strip().startswith("repository:"):
            break  # another repository before any ref -> malformed block
        if cur == ind and REF_LINE_RE.match(line.strip()):
            ref_idx = j
            break
    if ref_idx is None:
        raise PinError(f"{name}: no 'ref: <40-hex>' at the broker block indentation")
    sha = REF_LINE_RE.match(lines[ref_idx].strip()).group(1)  # type: ignore[union-attr]
    # the block must be the broker-contracts checkout (path: broker-src)
    path_ok = False
    for j in range(ref_idx + 1, min(ref_idx + 3, len(lines))):
        line = lines[j]
        if not line.strip():
            continue
        if len(_indent(line)) < len(ind):
            break
        if line.strip() == BROKER_PATH and _indent(line) == ind:
            path_ok = True
            break
    if not path_ok:
        raise PinError(f"{name}: broker block not followed by '{BROKER_PATH}'")
    # ambiguity guard: no other 40-hex ref anywhere else in the file
    for i, line in enumerate(lines):
        if i != ref_idx and ANY_REF40_RE.match(line.strip()):
            raise PinError(f"{name}: ambiguous extra 'ref: <40-hex>' at line {i + 1}")
    return ref_idx, sha


def _read_target(root: Path, rel: str) -> tuple[Path, str, int, list[str], int, str]:
    path = root / rel
    try:
        content = path.read_text(encoding="utf-8")
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        raise PinError(f"workflow not found: {path}") from None
    lines = content.splitlines(keepends=True)
    idx, sha = find_broker_ref(lines, path.name)
    return path, content, mode, lines, idx, sha


def read_refs(root: Path) -> dict[str, str]:
    """Return the broker-contracts sha of each target workflow."""
    refs = {}
    for rel in TARGETS:
        *_, sha = _read_target(root, rel)
        refs[rel] = sha
    return refs


def check_pin(root: Path) -> bool:
    """Return True if both target workflows pin the same 40-hex commit."""
    try:
        refs = read_refs(root)
    except (PinError, FileNotFoundError) as error:
        print(f"check: {error}", file=sys.stderr)
        return False
    for rel, sha in refs.items():
        print(f"{rel}: {sha}")
    if len(set(refs.values())) != 1:
        print("check: the two refs diverge", file=sys.stderr)
        return False
    print(f"check: both refs identical ({next(iter(refs.values()))[:12]}…)")
    return True


def _validate_sha(sha: str) -> None:
    if not SHA_RE.fullmatch(sha):
        raise PinError(f"invalid SHA (expected 40 lowercase hex): {sha!r}")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def _validate_commit(broker_repo: Path, sha: str) -> None:
    """Block unless *sha* exists in *broker_repo* and is an ancestor of origin/main."""
    if not broker_repo.is_dir():
        raise PinError(f"broker clone not found: {broker_repo}")
    if _git(broker_repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        raise PinError(f"commit {sha[:12]}… not found in {broker_repo}")
    if _git(broker_repo, "rev-parse", "--verify", "origin/main").returncode != 0:
        raise PinError(
            f"{broker_repo} has no 'origin/main' ref (missing remote?) ; "
            "cannot verify membership in main"
        )
    if _git(broker_repo, "merge-base", "--is-ancestor", sha, "origin/main").returncode != 0:
        raise PinError(f"commit {sha[:12]}… is not an ancestor of 'origin/main' in {broker_repo}")


def _write_temp(target: Path, content: str, mode: int) -> Path:
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=target.name + ".", suffix=".tmp")
    tmppath = Path(tmp)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)
    os.chmod(tmppath, mode)
    return tmppath


def _atomic_replace(src: Path, dst: Path) -> None:
    """Single replace primitive (kept as one helper so tests can simulate failure)."""
    os.replace(src, dst)


def _restore(target: Path, content: str, mode: int) -> None:
    """Restore *target* atomically (temp + replace) from a backup."""
    tmp = _write_temp(target, content, mode)
    _atomic_replace(tmp, target)


def _verify(path: Path, sha: str, mode: int) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    _, found = find_broker_ref(lines, path.name)
    if found != sha:
        raise PinError(f"{path.name}: post-write verification failed (ref={found[:12]}…)")
    if stat.S_IMODE(path.stat().st_mode) != mode:
        raise PinError(f"{path.name}: file mode changed")


def _apply_atomically(originals: dict, new_contents: dict, sha: str) -> None:
    """Replace both targets, rolling back every replaced file on any failure."""
    paths = list(originals.keys())
    temps: dict[Path, Path] = {}
    replaced: list[Path] = []
    try:
        for path in paths:
            temps[path] = _write_temp(path, new_contents[path], originals[path]["mode"])
        for path in paths:
            _atomic_replace(temps[path], path)
            replaced.append(path)
            del temps[path]
        for path in paths:
            _verify(path, sha, originals[path]["mode"])
    except Exception:
        for path in replaced:
            _restore(path, originals[path]["content"], originals[path]["mode"])
        raise
    finally:
        for tmp in temps.values():
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass


def update_pin(root: Path, sha: str, broker_repo: Path | None = None) -> None:
    """Set both workflow refs to *sha*, atomically.  Never commits."""
    _validate_sha(sha)
    if broker_repo is not None:
        _validate_commit(broker_repo, sha)

    originals = {}
    for rel in TARGETS:
        path, content, mode, lines, idx, old_sha = _read_target(root, rel)
        originals[path] = {
            "content": content, "mode": mode, "lines": lines, "idx": idx, "old_sha": old_sha,
        }

    old_shas = {info["old_sha"] for info in originals.values()}
    if len(old_shas) != 1:
        raise PinError(f"the two refs diverge: {sorted(old_shas)}")
    old_sha = next(iter(old_shas))
    if old_sha == sha:
        print(f"pin already at {sha[:12]}… ; nothing to do")
        return

    new_contents = {}
    for path, info in originals.items():
        lines = list(info["lines"])
        lines[info["idx"]] = lines[info["idx"]].replace(old_sha, sha, 1)
        new_contents[path] = "".join(lines)

    _apply_atomically(originals, new_contents, sha)
    print(f"pin updated: {old_sha[:12]}… -> {sha[:12]}… in {len(TARGETS)} workflows")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]),
                        help="cloud repository root (default: this repository)")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--set", "--commit", dest="sha", metavar="SHA",
                        help="new 40-hex broker-contracts pin")
    action.add_argument("--check", action="store_true",
                        help="verify both refs are present and identical")
    parser.add_argument("--broker-repo", default=None,
                        help="local broker clone used to validate the target commit")
    args = parser.parse_args(argv)
    root = Path(args.root)

    if args.check:
        return 0 if check_pin(root) else 1

    broker_repo = Path(args.broker_repo) if args.broker_repo else None
    if broker_repo is None:
        default = root.parent / "meross-local-broker"
        if default.is_dir():
            broker_repo = default
        else:
            print(f"warning: no broker clone at {default} ; commit validation skipped",
                  file=sys.stderr)
    try:
        update_pin(root, args.sha, broker_repo)
    except PinError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Enable the tracked .githooks directory for this clone."""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    subprocess.run(
        ["git", "-C", str(ROOT), "config", "core.hooksPath", ".githooks"],
        check=True,
    )
    print("preflight: core.hooksPath=.githooks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

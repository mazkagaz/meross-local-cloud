#!/usr/bin/env python3
"""Tests for the cloud unique_id fixture checker."""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_unique_id_fixtures as checker  # noqa: E402

FIXTURE = (Path(__file__).resolve().parents[1] / "tests" / "fixtures" /
           "unique_ids" / "meross_mss310.json")


class UniqueIdFixturesTest(unittest.TestCase):
    def fixture(self):
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_repository_fixtures_are_valid(self):
        self.assertEqual(checker.check_all(), [])

    def test_unique_id_drift_is_reported(self):
        fixture = self.fixture()
        key = next(iter(fixture["entities"]))
        fixture["entities"][key] = "wrong"

        errors = checker.check_fixture(fixture)

        self.assertTrue(any(key in error for error in errors))

    def test_missing_identity_is_not_recomputed(self):
        fixture = self.fixture()
        key = next(iter(fixture["identity"]))
        fixture["identity"][key]["platform"] = "wrong"

        errors = checker.check_fixture(fixture)

        self.assertTrue(any(key in error for error in errors))


if __name__ == "__main__":
    unittest.main()

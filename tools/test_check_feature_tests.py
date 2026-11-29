#!/usr/bin/env python3
"""Unit tests for the feature-test gate."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("check_feature_tests.py")
SPEC = importlib.util.spec_from_file_location("check_feature_tests", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

CONFIG = {
    "rules": [
        {
            "name": "code",
            "include": ["src/*"],
            "exclude": ["src/*test*"],
            "unit": True,
            "functional": True,
        },
        {
            "name": "profile",
            "include": ["profiles/*.yaml"],
            "unit": False,
            "functional": True,
        },
        {
            "name": "infra",
            "include": ["services/*"],
            "unit": False,
            "functional": True,
        },
    ],
    "unit_tests": {"include": ["tests/*"], "exclude": ["tests/functional/*"]},
    "functional_tests": {"include": ["tests/functional/*"]},
}


class FeatureTestGateTest(unittest.TestCase):
    def test_feature_needs_both_layers(self):
        _, missing = MODULE.evaluate(["src/app.py"], CONFIG)
        self.assertEqual(missing, ["unit", "functional"])

        _, missing = MODULE.evaluate(
            ["src/app.py", "tests/test_app.py"], CONFIG
        )
        self.assertEqual(missing, ["functional"])

        _, missing = MODULE.evaluate(
            ["src/app.py", "tests/test_app.py", "tests/functional/test_app.py"],
            CONFIG,
        )
        self.assertEqual(missing, [])

    def test_profile_needs_functional_only(self):
        _, missing = MODULE.evaluate(
            ["profiles/device.yaml", "tests/functional/test_bus.py"], CONFIG
        )
        self.assertEqual(missing, [])

    def test_infra_needs_functional_only(self):
        _, missing = MODULE.evaluate(
            ["services/api/run", "tests/functional/test_docker.py"], CONFIG
        )
        self.assertEqual(missing, [])

    def test_docs_only_passes(self):
        classified, missing = MODULE.evaluate(["README.md"], CONFIG)
        self.assertEqual(classified, [])
        self.assertEqual(missing, [])

    def test_excluded_code_is_ignored(self):
        classified, missing = MODULE.evaluate(["src/app_test.py"], CONFIG)
        self.assertEqual(classified, [])
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()

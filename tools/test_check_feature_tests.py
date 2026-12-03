#!/usr/bin/env python3
"""Unit tests for the feature-test gate."""
from __future__ import annotations

import importlib.util
import json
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
            "exclude": ["src/*test*", "src/*.spec.ts"],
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
    "unit_tests": {"include": ["tests/*", "src/**/*.spec.ts"], "exclude": ["tests/functional/*"]},
    "functional_tests": {"include": ["tests/functional/*"]},
}

LINKED_CONFIG = {
    **CONFIG,
    "rules": [
        {**CONFIG["rules"][0], "test_link": True},
        *CONFIG["rules"][1:],
    ],
    "module_links": {
        "rules": [
            {
                "source": "src/*.py",
                "tests": ["tests/test_{stem}.py"],
            },
            {
                "source": "src/**/*.ts",
                "tests": ["{dir}/{stem}.spec.ts"],
            },
        ],
        "overrides": [
            {
                "source": "src/special.py",
                "tests": ["tests/test_special_unit.py"],
            },
        ],
    },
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

    def test_linked_test_satisfies_module_link(self):
        _, missing = MODULE.evaluate(
            ["src/app.py", "tests/test_app.py", "tests/functional/test_app.py"],
            LINKED_CONFIG,
        )
        self.assertEqual(missing, [])

    def test_unrelated_test_does_not_satisfy_module_link(self):
        _, missing = MODULE.evaluate(
            ["src/app.py", "tests/test_other.py", "tests/functional/test_app.py"],
            LINKED_CONFIG,
        )
        self.assertIn("link:src/app.py", missing)

    def test_unmapped_source_is_reported(self):
        _, missing = MODULE.evaluate(
            ["src/missing.rs", "tests/test_missing.py",
             "tests/functional/test_app.py"],
            LINKED_CONFIG,
        )
        self.assertIn("link:src/missing.rs", missing)

    def test_override_wins_over_generic_module_pattern(self):
        _, missing = MODULE.evaluate(
            ["src/special.py", "tests/test_special_unit.py",
             "tests/functional/test_app.py"],
            LINKED_CONFIG,
        )
        self.assertEqual(missing, [])

    def test_web_spec_pattern_expands_directory_and_stem(self):
        _, missing = MODULE.evaluate(
            ["src/app/download.ts", "src/app/download.spec.ts",
             "tests/functional/test_app.py"],
            LINKED_CONFIG,
        )
        self.assertEqual(missing, [])

    def test_real_config_links_integration_changes(self):
        config = json.loads(
            SCRIPT.with_name("test_gate_paths.json").read_text(encoding="utf-8"))
        _, missing = MODULE.evaluate(
            [
                "custom_components/meross_local_cloud/config_flow.py",
                "tests/test_config_flow.py",
                "custom_components/meross_local_cloud/profiles/compiler.py",
                "tests/test_profile_compiler.py",
                "custom_components/meross_local_cloud/cover.py",
                "tests/test_profile_entities.py",
                "tests/functional/test_mrs100_functional.py",
                "tests/functional/test_d5_cutover_functional.py",
            ],
            config,
        )
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()

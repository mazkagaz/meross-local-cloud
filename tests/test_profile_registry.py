import logging

import pytest

from custom_components.meross_local_cloud.profiles import (
    ENGINE_VERSION,
    ProfileRegistry,
)
from custom_components.meross_local_cloud.profiles.registry import (
    engine_manifest_is_newer,
    engine_requirement_needs_newer,
    engine_satisfies,
)


def entry(profile_id, requires=None):
    data = {
        "schema_version": 2,
        "profile": {"id": profile_id, "version": "1"},
        "match": {"type": ["x"]},
        "payloads": {},
        "entities": [{"key": "sw", "platform": "switch"}],
    }
    if requires:
        data["profile"]["requires_engine"] = requires
    return {
        "id": profile_id,
        "version": "1",
        "requires_engine": requires,
        "source": "bundled",
        "hash": "h",
        "profile": data,
    }


def catalog(*entries, schema=2, errors=None):
    return {
        "schema_version": schema,
        "revision": "rev1",
        "profiles": list(entries),
        "errors": errors or [],
    }


def test_loads_profiles_and_metadata():
    registry = ProfileRegistry.from_catalog(
        catalog(entry("a"), entry("b"), entry("c")))

    assert registry.revision == "rev1"
    assert registry.schema_version == 2
    assert sorted(registry.profiles) == ["a", "b", "c"]
    assert registry.profiles["a"].version == "1"
    assert registry.profiles["a"].source == "bundled"
    summary = registry.summary()
    assert summary["profiles_loaded"] == 3
    assert summary["profiles_skipped"] == 0
    assert summary["engine_version"] == ENGINE_VERSION


def test_unsupported_schema_is_reported_and_not_loaded():
    registry = ProfileRegistry.from_catalog(catalog(entry("a"), schema=3))

    assert registry.profiles == {}
    assert any("unsupported schema_version" in error for error in registry.errors)


def test_requires_engine_too_recent_is_skipped():
    registry = ProfileRegistry.from_catalog(
        catalog(entry("old", ">=1.0"), entry("future", ">=99.0")))

    assert sorted(registry.profiles) == ["old"]
    assert len(registry.skipped) == 1
    assert registry.skipped[0].id == "future"
    assert "requires engine" in registry.skipped[0].reason


def test_engine_3_6_0_is_required_for_the_current_engine():
    accepted = ProfileRegistry.from_catalog(
        catalog(entry("msl610", ">=3.6.0")))
    rejected = ProfileRegistry.from_catalog(
        catalog(entry("msl610", ">=3.6.1")))

    assert list(accepted.profiles) == ["msl610"]
    assert accepted.requires_integration_update is False
    assert rejected.profiles == {}
    assert rejected.skipped[0].id == "msl610"
    assert rejected.skipped[0].requires_newer_engine is True
    assert rejected.requires_integration_update is True


def test_duplicate_profile_is_skipped():
    registry = ProfileRegistry.from_catalog(catalog(entry("a"), entry("a")))

    assert list(registry.profiles) == ["a"]
    assert registry.skipped[0].reason == "duplicate profile id"


def test_malformed_entry_is_reported():
    registry = ProfileRegistry.from_catalog(catalog({"id": "a"}))

    assert registry.profiles == {}
    assert any("malformed profile" in error for error in registry.errors)


def test_catalog_errors_are_surfaced():
    registry = ProfileRegistry.from_catalog(
        catalog(entry("a"), errors=["broken.yaml: invalid"]))

    assert any("broken.yaml" in error for error in registry.errors)


def test_non_object_catalog_is_rejected():
    registry = ProfileRegistry.from_catalog(["not", "a", "catalog"])

    assert registry.profiles == {}
    assert any("not an object" in error for error in registry.errors)


def test_non_list_profiles_is_reported():
    registry = ProfileRegistry.from_catalog({
        "schema_version": 2,
        "revision": "rev1",
        "profiles": "nope",
    })

    assert registry.profiles == {}
    assert any("profiles is not a list" in error
               for error in registry.errors)


def test_non_list_catalog_errors_are_normalized():
    registry = ProfileRegistry.from_catalog({
        "schema_version": 2,
        "revision": "rev1",
        "profiles": [],
        "errors": "boom",
    })

    assert any("malformed catalog errors" in error
               for error in registry.errors)


def test_null_and_string_entries_are_rejected():
    registry = ProfileRegistry.from_catalog(
        catalog(None, "nope", {"id": "a", "profile": "nope"}))

    assert registry.profiles == {}
    assert len([error for error in registry.errors
                if "malformed profile" in error]) == 3


def test_entry_without_id_is_rejected():
    registry = ProfileRegistry.from_catalog(catalog({
        "version": "1",
        "profile": {"schema_version": 2, "profile": {"version": "1"}},
    }))

    assert registry.profiles == {}
    assert any("malformed profile" in error for error in registry.errors)


def test_entry_without_version_is_skipped():
    data = {
        "schema_version": 2,
        "profile": {"id": "a"},
        "match": {"type": ["x"]},
        "payloads": {},
        "entities": [],
    }
    registry = ProfileRegistry.from_catalog(catalog({
        "id": "a",
        "profile": data,
    }))

    assert registry.profiles == {}
    assert registry.skipped[0].reason == "missing profile version"


def test_non_string_requires_engine_is_skipped():
    registry = ProfileRegistry.from_catalog(
        catalog(entry("a", 5)))

    assert registry.profiles == {}
    assert registry.skipped[0].id == "a"


def test_invalid_requires_engine_is_skipped():
    registry = ProfileRegistry.from_catalog(
        catalog(entry("a", "nonsense")))

    assert registry.profiles == {}
    assert registry.skipped[0].id == "a"
    assert "requires engine" in registry.skipped[0].reason


def test_missing_revision_warns(caplog):
    caplog.set_level(logging.WARNING)
    registry = ProfileRegistry.from_catalog(
        catalog(entry("a")) | {"revision": None})

    assert registry.revision is None
    assert "no revision" in caplog.text


def test_boolean_schema_version_is_rejected():
    registry = ProfileRegistry.from_catalog(
        catalog(entry("a"), schema=True))

    assert registry.profiles == {}
    assert any("unsupported schema_version" in error
               for error in registry.errors)


def test_missing_hash_is_tolerated():
    item = entry("a")
    item.pop("hash")

    registry = ProfileRegistry.from_catalog(catalog(item))

    assert registry.profiles["a"].digest is None


def test_profile_level_requires_engine_is_evaluated():
    item = entry("a")
    item.pop("requires_engine")
    item["profile"]["profile"]["requires_engine"] = ">=99.0"

    registry = ProfileRegistry.from_catalog(catalog(item))

    assert registry.profiles == {}
    assert registry.skipped[0].id == "a"


def test_extension_keys_are_preserved():
    item = entry("a")
    item["profile"]["x-vendor"] = {"nested": True}

    registry = ProfileRegistry.from_catalog(catalog(item))

    assert registry.profiles["a"].data["x-vendor"] == {"nested": True}


def test_engine_requirements():
    assert engine_satisfies(">=1.0")
    assert engine_satisfies(f">={ENGINE_VERSION}")
    assert engine_satisfies(f"=={ENGINE_VERSION}")
    assert not engine_satisfies(">99.0")
    assert not engine_satisfies("nonsense")


def test_release_engine_version_is_installed():
    assert ENGINE_VERSION == "3.6.0"


def test_skipped_engine_profile_requests_integration_update():
    payload = catalog(entry("future", ">=99.0"))
    payload["engine"] = {"version": ENGINE_VERSION, "modules": []}

    registry = ProfileRegistry.from_catalog(payload)

    assert registry.requires_integration_update is True
    assert registry.summary()["requires_integration_update"] is True


def test_engine_manifest_is_exposed_in_summary():
    payload = catalog(entry("a"))
    payload["engine"] = {
        "version": ENGINE_VERSION,
        "module_registry": "abc",
        "modules": [],
    }

    registry = ProfileRegistry.from_catalog(payload)

    assert registry.requires_integration_update is False
    assert registry.summary()["engine_manifest"]["module_registry"] == "abc"


def test_legacy_mss_optional_is_skipped_by_the_current_engine():
    payload = catalog(entry("legacy", "<2.8"))
    payload["engine"] = {"version": ENGINE_VERSION, "modules": []}

    registry = ProfileRegistry.from_catalog(payload)

    assert registry.profiles == {}
    assert registry.skipped[0].id == "legacy"
    assert registry.skipped[0].requires_newer_engine is False
    assert registry.requires_integration_update is False


@pytest.mark.parametrize(
    ("requirement", "expected"),
    [
        ("<3.1", False),
        ("<=3.0", False),
        ("==3.0", False),
        ("<=3.4", False),
        ("<3.5", False),
        ("==3.4", False),
        ("<3.6", False),
        ("<=3.5", False),
        ("==3.5", False),
        (">=3.7", True),
        (">3.6", True),
        ("==3.7", True),
        ("nonsense", False),
        ("==2..8", False),
    ],
)
def test_skipped_engine_profile_update_flag_is_directional(
        requirement, expected):
    payload = catalog(entry("profile", requirement))
    payload["engine"] = {"version": ENGINE_VERSION, "modules": []}

    registry = ProfileRegistry.from_catalog(payload)

    assert registry.profiles == {}
    assert registry.skipped[0].id == "profile"
    assert registry.skipped[0].requires_newer_engine is expected
    assert registry.requires_integration_update is expected


@pytest.mark.parametrize(
    "requirement",
    [">=3.4", ">3.3", ">=3.5", ">3.4", ">=3.6", ">3.5", "==3.6"],
)
def test_satisfied_engine_profile_is_loaded_without_update(requirement):
    payload = catalog(entry("profile", requirement))
    payload["engine"] = {"version": ENGINE_VERSION, "modules": []}

    registry = ProfileRegistry.from_catalog(payload)

    assert list(registry.profiles) == ["profile"]
    assert registry.requires_integration_update is False


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("3.0.0", False),
        ("3.1.0", False),
        ("3.2.0", False),
        ("3.3.0", False),
        ("3.4.0", False),
        ("3.5.0", False),
        ("3.6.0", False),
        ("3.7.0", True),
        ("nonsense", False),
    ],
)
def test_engine_manifest_update_flag_is_directional(version, expected):
    payload = catalog(entry("profile"))
    payload["engine"] = {"version": version, "modules": []}

    registry = ProfileRegistry.from_catalog(payload)

    assert list(registry.profiles) == ["profile"]
    assert registry.requires_integration_update is expected


def test_engine_requirement_helpers():
    assert engine_requirement_needs_newer(">=3.7") is True
    assert engine_requirement_needs_newer(">3.6") is True
    assert engine_requirement_needs_newer("==3.7") is True
    assert engine_requirement_needs_newer(">=3.6") is False
    assert engine_requirement_needs_newer(">3.5") is False
    assert engine_requirement_needs_newer("==3.6") is False
    assert engine_requirement_needs_newer(">=3.5") is False
    assert engine_requirement_needs_newer(">3.4") is False
    assert engine_requirement_needs_newer("==3.5") is False
    assert engine_requirement_needs_newer(">=3.4") is False
    assert engine_requirement_needs_newer(">3.3") is False
    assert engine_requirement_needs_newer("==3.4") is False
    assert engine_requirement_needs_newer("<3.1") is False
    assert engine_requirement_needs_newer("<=3.2") is False
    assert engine_requirement_needs_newer("==3.2") is False
    assert engine_requirement_needs_newer("nonsense") is False
    assert engine_requirement_needs_newer("==2..8") is False

    assert engine_manifest_is_newer("3.7.0") is True
    assert engine_manifest_is_newer("3.6.0") is False
    assert engine_manifest_is_newer("3.5.0") is False
    assert engine_manifest_is_newer("3.4.0") is False
    assert engine_manifest_is_newer("3.3.0") is False
    assert engine_manifest_is_newer("3.0.0") is False
    assert engine_manifest_is_newer(None) is False
    assert engine_manifest_is_newer("nonsense") is False


def test_schema4_profile_is_loaded_by_engine_3():
    data = {
        "schema_version": 4,
        "profile": {
            "id": "meross.schema4",
            "version": "1",
            "requires_engine": ">=3.0",
        },
        "match": {"kind": "device", "type": ["schema4"]},
        "entities": [{"key": "switch", "platform": "switch", "channel": 0}],
        "modules": [{"name": "meross.toggle", "version": "2"}],
    }
    payload = catalog({
        "id": "meross.schema4",
        "version": "1",
        "requires_engine": ">=3.0",
        "source": "test",
        "hash": "h",
        "profile": data,
    })
    payload["engine"] = {"version": ENGINE_VERSION, "modules": []}

    registry = ProfileRegistry.from_catalog(payload)

    assert list(registry.profiles) == ["meross.schema4"]
    assert registry.skipped == []
    assert registry.requires_integration_update is False


def test_engine_3_2_skips_slim_and_loads_full_fallback(monkeypatch):
    from custom_components.meross_local_cloud.profiles import registry as mod

    monkeypatch.setattr(mod, "ENGINE_VERSION", "3.2.0")
    registry = ProfileRegistry.from_catalog(catalog(
        entry("slim", ">=3.3"), entry("full", ">=3.2")))

    assert sorted(registry.profiles) == ["full"]
    assert [item.id for item in registry.skipped] == ["slim"]


def test_upgrade_downgrade_selects_slim_full_then_schema3(monkeypatch):
    import yaml
    from pathlib import Path
    from custom_components.meross_local_cloud.common import calculate_id
    from custom_components.meross_local_cloud.profiles import (
        MatchContext, ProfileMeta, compile_profile, match_profile,
    )
    from custom_components.meross_local_cloud.profiles import registry as mod

    fixtures = Path(__file__).parent / "fixtures" / "profiles"

    def profile_entry(name):
        data = yaml.safe_load((fixtures / f"{name}.yaml").read_text())
        return {
            "id": data["profile"]["id"],
            "version": data["profile"].get("version"),
            "requires_engine": data["profile"].get("requires_engine"),
            "source": "bundled",
            "hash": "h",
            "profile": data,
        }

    entries = [
        profile_entry("mss310"),
        profile_entry("mss310_v4"),
        profile_entry("mss310_v4s"),
    ]
    context = MatchContext(
        type="mss310",
        abilities=frozenset({"Appliance.Control.ToggleX"}))

    def selected(version, selected_entries):
        monkeypatch.setattr(mod, "ENGINE_VERSION", version)
        registry = ProfileRegistry.from_catalog(catalog(*selected_entries))
        result = match_profile(registry, context)
        assert result.profile is not None
        return result.profile

    slim = selected("3.3.0", entries)
    full = selected("3.2.0", entries)
    schema = selected("3.2.0", [entries[0]])
    assert slim.id == "meross.mss310.v4s"
    assert full.id == "meross.mss310.v4"
    assert schema.id == "meross.mss310"
    monkeypatch.setattr(mod, "ENGINE_VERSION", "3.3.0")

    def ids(meta):
        compiled = compile_profile(
            meta, ["Appliance.Control.ToggleX",
                   "Appliance.Control.Electricity"])
        return {
            key: calculate_id(entity.platform, "u1",
                              entity.channel or 0,
                              list(entity.legacy_classifiers) or None)
            for key, entity in compiled.entities.items()
        }

    assert ids(slim) == ids(full) == ids(schema)


def test_mrs100_engine_3_2_selects_the_full_v4_profile(monkeypatch):
    import yaml
    from pathlib import Path
    from custom_components.meross_local_cloud.common import calculate_id
    from custom_components.meross_local_cloud.profiles import (
        MatchContext, ProfileMeta, compile_profile, match_profile,
    )
    from custom_components.meross_local_cloud.profiles import registry as mod

    fixtures = Path(__file__).parent / "fixtures" / "profiles"

    def profile_entry(name):
        data = yaml.safe_load((fixtures / f"{name}.yaml").read_text())
        return {
            "id": data["profile"]["id"],
            "version": data["profile"].get("version"),
            "requires_engine": data["profile"].get("requires_engine"),
            "source": "bundled", "hash": "h", "profile": data,
        }

    entries = [
        profile_entry("mrs100"),
        profile_entry("mrs100_v4"),
        profile_entry("mrs100_v4s"),
    ]
    monkeypatch.setattr(mod, "ENGINE_VERSION", "3.2.0")
    registry = ProfileRegistry.from_catalog(catalog(*entries))
    result = match_profile(
        registry,
        MatchContext(
            type="mrs100",
            abilities=frozenset({"Appliance.RollerShutter.State"}),
        ),
    )
    assert result.profile is not None
    assert result.profile.id == "meross.mrs100.v4"
    monkeypatch.setattr(mod, "ENGINE_VERSION", "3.3.0")

    abilities = [
        "Appliance.RollerShutter.State",
        "Appliance.RollerShutter.Position",
        "Appliance.RollerShutter.Config",
        "Appliance.RollerShutter.Adjust",
        "Appliance.Control.Light",
    ]
    full = compile_profile(result.profile, abilities)
    slim = compile_profile(ProfileMeta.from_entry(entries[2]), abilities)
    def ids(compiled):
        return {
            key: calculate_id(entity.platform, "u1",
                              entity.channel or 0,
                              list(entity.legacy_classifiers) or None)
            for key, entity in compiled.entities.items()
        }
    assert ids(full) == ids(slim)

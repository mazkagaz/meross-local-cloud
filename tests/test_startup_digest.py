"""Unit tests for startup digest ingestion (issue #215).

Covers the projection of the System.All digest onto compiled StateSpec for the
MSS305 profile shapes (schema 3, schema 4 and v4s capability), multi-channel
devices, malformed digests, precedence over restored state, and the
persist-then-restore roundtrip.
"""
from pathlib import Path

import pytest
import yaml

from custom_components.meross_local_cloud.profiles.compiler import compile_profile
from custom_components.meross_local_cloud.profiles.models import (
    FieldSpec,
    ProfileMeta,
    StateSpec,
)
from custom_components.meross_local_cloud.profiles.runtime import DeviceRuntime
from custom_components.meross_local_cloud.runtime_store import (
    restore_runtimes,
    snapshot_runtimes,
)
from custom_components.meross_local_cloud.startup_digest import (
    _document_for_spec,
    apply_startup_digest,
)
from custom_components.meross_local_cloud.vendor.merossclient.protocol.namespaces import (
    NAMESPACES,
)

FIXTURES = Path(__file__).parent / "fixtures" / "profiles"
TOGGLEX = "Appliance.Control.ToggleX"
ELECTRICITY = "Appliance.Control.Electricity"
LIGHT = "Appliance.Control.Light"


def compiled(name, abilities=None):
    data = yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())
    return compile_profile(ProfileMeta(
        id=data["profile"]["id"], version=data["profile"].get("version"),
        source="test", digest=None, requires_engine=None, data=data,
    ), abilities=abilities or {TOGGLEX, ELECTRICITY})


def runtime_for(name, abilities=None):
    return DeviceRuntime("u1", compiled(name, abilities))


def test_vendor_digest_keys_drive_the_scope():
    """Only namespaces with a vendor digest key are ingested (no hardcoded list)."""
    assert NAMESPACES.get(TOGGLEX).key_digest == "togglex"
    assert NAMESPACES.get(ELECTRICITY).key_digest is None
    assert NAMESPACES.get("Appliance.Control.NoSuch") is None


@pytest.mark.parametrize("profile", ["mss305", "mss305_v4", "mss305_v4s"])
@pytest.mark.parametrize("digest", [
    {"togglex": [{"channel": 0, "onoff": 1}]},
    {"togglex": {"channel": 0, "onoff": 1}},
])
def test_relay_on_at_startup_sets_switch_on(profile, digest):
    runtime = runtime_for(profile)
    assert apply_startup_digest(runtime, digest) == 1
    assert runtime.entities["switch"].values["onoff"] == 1


@pytest.mark.parametrize("profile", ["mss305", "mss305_v4", "mss305_v4s"])
def test_relay_off_at_startup_sets_switch_off(profile):
    runtime = runtime_for(profile)
    assert apply_startup_digest(
        runtime, {"togglex": [{"channel": 0, "onoff": 0}]}) == 1
    assert runtime.entities["switch"].values["onoff"] == 0


def test_multichannel_each_channel_gets_its_own_state():
    runtime = runtime_for("mss425f")
    digest = {"togglex": [
        {"channel": 0, "onoff": 1}, {"channel": 1, "onoff": 0},
        {"channel": 2, "onoff": 1}, {"channel": 3, "onoff": 0},
    ]}
    assert apply_startup_digest(runtime, digest) == 4
    assert runtime.entities["outlet_1"].values["onoff"] == 1
    assert runtime.entities["outlet_2"].values["onoff"] == 0
    assert runtime.entities["outlet_3"].values["onoff"] == 1
    assert runtime.entities["outlet_4"].values["onoff"] == 0
    # Channels absent from the digest keep their (empty) state.
    assert runtime.entities["outlet_5"].values == {}
    assert runtime.entities["outlet_6"].values == {}


@pytest.mark.parametrize("profile", ["mss305", "mss305_v4", "mss305_v4s"])
@pytest.mark.parametrize("digest", [
    None,
    {},
    {"togglex": "not-a-payload"},
    {"togglex": []},
    {"togglex": {}},
    {"unrelated": 1},
    ["not", "a", "mapping"],
])
def test_absent_or_malformed_digest_leaves_runtime_untouched(profile, digest):
    runtime = runtime_for(profile)
    calls = []
    runtime.add_listener(lambda: calls.append(1))
    assert apply_startup_digest(runtime, digest) == 0
    assert runtime.entities["switch"].values == {}
    assert calls == []


def test_namespace_without_vendor_digest_key_is_ignored():
    runtime = runtime_for("mss305")
    digest = {"electricity": {"power": 1000, "voltage": 2300, "current": 500}}
    assert apply_startup_digest(runtime, digest) == 0
    assert runtime.entities["power"].values == {}


def test_notify_only_when_something_was_applied():
    runtime = runtime_for("mss305")
    calls = []
    runtime.add_listener(lambda: calls.append(1))
    apply_startup_digest(runtime, {"togglex": [{"channel": 0, "onoff": 1}]})
    assert len(calls) == 1
    apply_startup_digest(runtime, {"unrelated": 1})
    assert len(calls) == 1


def test_dispatch_counters_are_left_untouched():
    """Startup ingestion is not a device message: dispatch counters stay at 0."""
    runtime = runtime_for("mss305")
    apply_startup_digest(runtime, {"togglex": [{"channel": 0, "onoff": 1}]})
    assert runtime.messages == 0
    assert runtime.updates == 0
    assert runtime.ignored == 0
    assert runtime.last_touched == set()


def test_scope_covers_togglex_and_light():
    """Option A étendue (arbitrage Mathieu): real initial state for ToggleX+Light."""
    from custom_components.meross_local_cloud.startup_digest import (
        STARTUP_DIGEST_NAMESPACES,
    )
    assert STARTUP_DIGEST_NAMESPACES == frozenset({TOGGLEX, LIGHT})


def test_light_namespace_is_ingested():
    """The Light digest seeds native brightness/color_temp; the HA entity converts."""
    assert NAMESPACES.get(LIGHT).key_digest == "light"
    runtime = runtime_for("msl610", {LIGHT, TOGGLEX})
    applied = apply_startup_digest(runtime, {
        "light": {"capacity": 6, "channel": 0, "temperature": 50, "luminance": 50},
        "togglex": [{"channel": 0, "onoff": 1}],
    })
    assert applied == 3
    assert runtime.entities["light"].values == {
        "brightness": 50, "color_temp": 50, "onoff": 1}


def test_light_missing_fields_are_ignored():
    runtime = runtime_for("msl120", {LIGHT})
    applied = apply_startup_digest(
        runtime, {"light": {"onoff": 1, "luminance": 80}})
    assert applied == 2
    assert runtime.entities["light"].values == {"onoff": 1, "brightness": 80}


def test_malformed_light_digest_leaves_runtime_untouched():
    runtime = runtime_for("msl610", {LIGHT, TOGGLEX})
    assert apply_startup_digest(runtime, {"light": "broken"}) == 0
    assert runtime.entities["light"].values == {}


def test_digest_wins_on_covered_fields_and_preserves_the_others():
    runtime = runtime_for("mss305")
    # Simulate state restored from the previous run.
    runtime.entities["switch"].values["onoff"] = 0
    runtime.entities["power"].values["value"] = 42.0

    apply_startup_digest(runtime, {"togglex": [{"channel": 0, "onoff": 1}]})
    assert runtime.entities["switch"].values["onoff"] == 1
    # Electricity has no vendor digest key: restored values are preserved.
    assert runtime.entities["power"].values["value"] == 42.0


def test_malformed_digest_does_not_overwrite_restored_state():
    runtime = runtime_for("mss305")
    runtime.entities["switch"].values["onoff"] = 1
    assert apply_startup_digest(runtime, {"togglex": "broken"}) == 0
    assert runtime.entities["switch"].values["onoff"] == 1


def test_persist_then_restore_roundtrip():
    """State seeded from the digest is snapshot then restored on a fresh runtime."""
    source = runtime_for("mss305_v4s")
    apply_startup_digest(source, {"togglex": [{"channel": 0, "onoff": 1}]})
    data = snapshot_runtimes({"u1": source})

    target = runtime_for("mss305_v4s")
    assert restore_runtimes(data, {"u1": target}) == 1
    assert target.entities["switch"].values["onoff"] == 1


def test_document_for_spec_select_path_forms():
    spec = StateSpec(namespace=TOGGLEX, select_path="togglex", select_key="channel")
    assert _document_for_spec(spec, [{"channel": 0, "onoff": 1}]) == {
        "togglex": [{"channel": 0, "onoff": 1}]}
    nested = StateSpec(namespace=TOGGLEX, select_path="a.b")
    assert _document_for_spec(nested, {"onoff": 1}) == {"a": {"b": {"onoff": 1}}}
    indexed = StateSpec(namespace=TOGGLEX, select_path="togglex[0]")
    assert _document_for_spec(indexed, {"onoff": 1}) is None


def test_document_for_spec_field_forms():
    indexed = StateSpec(namespace=TOGGLEX, fields={"onoff": FieldSpec(path="togglex[0].onoff")})
    # A single channel payload is normalized to a one-item list for indexed roots.
    assert _document_for_spec(indexed, {"channel": 0, "onoff": 1}) == {
        "togglex": [{"channel": 0, "onoff": 1}]}
    assert _document_for_spec(indexed, [{"channel": 0, "onoff": 1}]) == {
        "togglex": [{"channel": 0, "onoff": 1}]}

    plain = StateSpec(namespace=TOGGLEX, fields={"onoff": FieldSpec(path="togglex.onoff")})
    assert _document_for_spec(plain, {"onoff": 1}) == {"togglex": {"onoff": 1}}

    single = StateSpec(namespace=TOGGLEX, fields={"onoff": FieldSpec(path="onoff")})
    assert _document_for_spec(single, {"channel": 0, "onoff": 1}) == {
        "channel": 0, "onoff": 1}
    assert _document_for_spec(single, [{"channel": 0, "onoff": 1}]) is None

    divergent = StateSpec(namespace=TOGGLEX, fields={
        "onoff": FieldSpec(path="togglex[0].onoff"),
        "other": FieldSpec(path="electricity.power"),
    })
    assert _document_for_spec(divergent, {"onoff": 1}) is None

    assert _document_for_spec(StateSpec(namespace=TOGGLEX), {"onoff": 1}) is None
    assert _document_for_spec(
        StateSpec(namespace=TOGGLEX, fields={"onoff": FieldSpec(path="bad path!")}),
        {"onoff": 1}) is None

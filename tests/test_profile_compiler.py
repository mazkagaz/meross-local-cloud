import os
from pathlib import Path

import pytest
import yaml

from custom_components.meross_local_cloud.profiles.compiler import (
    ProfileCompiler,
    compile_profile,
    expand_channel_entities,
)
from custom_components.meross_local_cloud.profiles.models import ProfileMeta

FIXTURES = Path(__file__).parent / "fixtures" / "profiles"
BROKER_PROFILES = (
    Path(
        os.environ.get("MEROSS_BROKER_REPO")
        or Path(__file__).resolve().parents[2] / "meross-local-broker"
    )
    / "meross_local_broker"
    / "rootfs"
    / "opt"
    / "custom_broker"
    / "device_profiles"
)
TOGGLE_NS = "Appliance.Control.ToggleX"


def fixture_data(name):
    return yaml.safe_load((FIXTURES / f"{name}.yaml").read_text())


def meta(data, digest=None):
    profile_id = data["profile"]["id"]
    return ProfileMeta(
        id=profile_id,
        version=data["profile"].get("version"),
        source="test",
        digest=digest,
        requires_engine=None,
        data=data,
    )


def doc(entities=None, payloads=None, quirks=None, subdevices=None,
        match=None):
    data = {
        "schema_version": 2,
        "profile": {"id": "test.profile", "version": "1"},
        "match": match or {"type": ["mss310"]},
        "payloads": payloads if payloads is not None else {
            TOGGLE_NS: {
                "methods": ["GETACK", "PUSH"],
                "fields": {"channel": {"type": "integer"},
                           "onoff": {"type": "integer"}},
            },
        },
        "entities": entities if entities is not None else [],
    }
    if quirks is not None:
        data["quirks"] = quirks
    if subdevices is not None:
        data["subdevices"] = subdevices
    return data


SUBDEVICE_NS = "Appliance.Hub.Sensor.TempHum"


def subdevice(types=("ms100",), entities=None, payloads=None, name=None):
    template = {
        "match": {"type": list(types)},
        "entities": entities if entities is not None else [],
    }
    if payloads is not None:
        template["payloads"] = payloads
    if name is not None:
        template["name"] = name
    return template


def sub_entity(key="temperature", **overrides):
    item = {
        "key": key,
        "platform": "sensor",
        "state": {
            "namespace": SUBDEVICE_NS,
            "fields": {"value": "temperature"},
        },
    }
    item.update(overrides)
    return item


def subdevice_payloads():
    return {
        SUBDEVICE_NS: {"methods": ["GETACK", "PUSH"], "fields": {}},
    }


def entity(key="switch", platform="switch", **overrides):
    item = {
        "key": key,
        "platform": platform,
        "channel": 0,
        "state": {
            "namespace": TOGGLE_NS,
            "channel": "$channel",
            "fields": {"onoff": "onoff"},
        },
        "commands": {
            "turn_on": {
                "namespace": TOGGLE_NS,
                "payload": {"channel": "$channel", "onoff": 1},
            },
        },
    }
    item.update(overrides)
    return item


def test_unknown_platform_is_ignored_with_a_warning():
    compiled = compile_profile(meta(doc(
        entities=[entity(platform="toaster")])))

    assert compiled.entities == {}
    assert compiled.errors == []
    assert any("unknown platform" in warning for warning in compiled.warnings)


@pytest.mark.parametrize("platform", ["climate", "fan"])
def test_climate_and_fan_require_capabilities(platform):
    compiled = compile_profile(meta(doc(
        entities=[entity(platform=platform)])))

    assert compiled.entities == {}
    assert any("requires capabilities" in error
               for error in compiled.errors)


@pytest.mark.parametrize("platform", ["climate", "fan"])
def test_climate_and_fan_compile_with_capabilities(platform):
    capabilities = {"features": ["target_temperature"]}
    compiled = compile_profile(meta(doc(
        entities=[entity(platform=platform, capabilities=capabilities)])))

    assert compiled.errors == []
    assert compiled.entities["switch"].platform == platform
    assert compiled.entities["switch"].capabilities == capabilities


@pytest.mark.parametrize("platform", [
    "humidifier", "calendar", "media_player", "siren", "update",
])
def test_other_complex_platforms_compile(platform):
    compiled = compile_profile(meta(doc(
        entities=[entity(platform=platform)])))

    assert compiled.errors == []
    assert compiled.entities["switch"].platform == platform


def test_missing_state_namespace_is_an_entity_error():
    compiled = compile_profile(meta(doc(
        entities=[entity(state={
            "namespace": "Appliance.Unknown",
            "fields": {"onoff": "onoff"},
        })])))

    assert compiled.entities == {}
    assert any("unknown state namespace" in error
               for error in compiled.errors)


def test_missing_command_namespace_is_an_entity_error():
    bad = entity(commands={
        "turn_on": {"namespace": "Appliance.Unknown", "payload": {}}})

    compiled = compile_profile(meta(doc(entities=[bad])))

    assert compiled.entities == {}
    assert any("unknown namespace" in error for error in compiled.errors)


@pytest.mark.parametrize("fields", [None, [], "onoff", {}])
def test_invalid_state_fields_are_refused(fields):
    compiled = compile_profile(meta(doc(
        entities=[entity(state={"namespace": TOGGLE_NS, "fields": fields})])))

    assert compiled.entities == {}
    assert any("state.fields" in error for error in compiled.errors)


@pytest.mark.parametrize("path", ["", "a..b", "a[-1]", "$value"])
def test_invalid_state_path_is_refused(path):
    compiled = compile_profile(meta(doc(
        entities=[entity(state={
            "namespace": TOGGLE_NS,
            "fields": {"onoff": path},
        })])))

    assert compiled.entities == {}
    assert any("invalid state path" in error for error in compiled.errors)


@pytest.mark.parametrize("channel", [-1, 1.5, True, "one", "$channel"])
def test_invalid_entity_channel_is_refused(channel):
    compiled = compile_profile(meta(doc(
        entities=[entity(channel=channel)])))

    assert compiled.entities == {}
    assert any("channel" in error for error in compiled.errors)


@pytest.mark.parametrize("mode", ["slider", "box"])
def test_number_mode_is_compiled(mode):
    compiled = compile_profile(meta(doc(
        entities=[entity(platform="number", mode=mode)])))

    assert compiled.errors == []
    assert compiled.entities["switch"].mode == mode


@pytest.mark.parametrize("mode", ["auto", "dial", 1])
def test_invalid_number_mode_is_refused(mode):
    compiled = compile_profile(meta(doc(
        entities=[entity(platform="number", mode=mode)])))

    assert compiled.entities == {}
    assert any("invalid mode" in error for error in compiled.errors)


def test_mode_is_refused_outside_numbers():
    compiled = compile_profile(meta(doc(
        entities=[entity(platform="switch", mode="box")])))

    assert compiled.entities == {}
    assert any("only supported on numbers" in error
               for error in compiled.errors)


@pytest.mark.parametrize("token", ["$other", "$channel_x", "$"])
def test_unknown_or_partial_command_token_is_refused(token):
    bad = entity(commands={
        "turn_on": {"namespace": TOGGLE_NS, "payload": {"value": token}}})

    compiled = compile_profile(meta(doc(entities=[bad])))

    assert compiled.entities == {}
    assert any("unsupported token" in error for error in compiled.errors)


def test_brightness_token_is_accepted_on_light_commands():
    namespace = "Appliance.Control.Light"
    light = entity(
        key="light",
        platform="light",
        state={
            "namespace": namespace,
            "channel": "$channel",
            "fields": {"brightness": "light.luminance"},
        },
        commands={
            "set_color_temp": {
                "namespace": namespace,
                "payload": {
                    "channel": "$channel",
                    "light": {
                        "temperature": "$value",
                        "luminance": "$brightness",
                    },
                },
            },
        },
    )

    compiled = compile_profile(meta(doc(
        entities=[light],
        payloads={namespace: {"methods": ["SET"], "fields": {}}})))

    assert compiled.errors == []
    assert compiled.entities["light"].commands[
        "set_color_temp"].payload["light"]["luminance"] == "$brightness"


def test_brightness_token_is_refused_outside_light_entities():
    switch = entity(commands={
        "turn_on": {
            "namespace": TOGGLE_NS,
            "payload": {"brightness": "$brightness"},
        },
    })

    compiled = compile_profile(meta(doc(entities=[switch])))

    assert compiled.entities == {}
    assert any("$brightness is only valid on light" in error
               for error in compiled.errors)


def test_value_is_required_for_number_commands():
    payloads = {
        "Appliance.Control.Number": {"methods": ["SET"], "fields": {}},
    }
    missing = entity(
        key="missing", platform="number",
        state={"namespace": "Appliance.Control.Number",
               "fields": {"value": "value"}},
        commands={"set_value": {"namespace": "Appliance.Control.Number",
                                "payload": {"value": 3}}})
    provided = entity(
        key="provided", platform="number",
        state={"namespace": "Appliance.Control.Number",
               "fields": {"value": "value"}},
        commands={"set_value": {"namespace": "Appliance.Control.Number",
                                "payload": {"value": "$value"}}})

    compiled = compile_profile(meta(doc(
        entities=[missing, provided], payloads=payloads)))

    assert "missing" not in compiled.entities
    assert "provided" in compiled.entities
    assert any("$value is required" in error for error in compiled.errors)


@pytest.mark.parametrize("platform,command", [
    ("select", "set_option"),
    ("light", "set_brightness"),
    ("light", "set_rgb"),
    ("climate", "set_temperature"),
    ("fan", "set_speed"),
])
def test_value_is_required_for_value_commands(platform, command):
    capabilities = None
    if platform == "climate":
        capabilities = {"hvac_modes": ["off"]}
    elif platform == "fan":
        capabilities = {"fan_modes": ["auto"]}
    extra = {"capabilities": capabilities} if capabilities else {}

    compiled = compile_profile(meta(doc(entities=[entity(
        platform=platform,
        commands={command: {"namespace": TOGGLE_NS,
                            "payload": {"value": 3}}},
        **extra,
    )])))

    assert compiled.entities == {}
    assert any("$value is required" in error for error in compiled.errors)


def test_duplicate_entity_key_is_an_error():
    compiled = compile_profile(meta(doc(
        entities=[entity(), entity(platform="sensor")])))

    assert len(compiled.entities) == 1
    assert any("duplicate entity key" in error for error in compiled.errors)


def test_unknown_and_duplicate_quirks_are_errors():
    unknown = entity(quirks=[{"name": "nope"}])
    duplicate = entity(
        key="other",
        quirks=[{"name": "config_persist"}, {"name": "config_persist"}])

    compiled = compile_profile(meta(doc(entities=[unknown, duplicate])))

    assert compiled.entities == {}
    assert any("unknown quirk" in error for error in compiled.errors)
    assert any("duplicate quirk" in error for error in compiled.errors)


def test_unknown_root_quirk_is_a_profile_error():
    compiled = compile_profile(meta(doc(quirks=[{"name": "nope"}])))

    assert any("unknown root quirk" in error for error in compiled.errors)


def test_subdevice_entity_without_hub_template_is_an_error():
    compiled = compile_profile(meta(doc(
        entities=[entity(device="subdevice")])))

    assert compiled.entities == {}
    assert any("require a hub template" in error
               for error in compiled.errors)


def hub_doc(subdevices):
    return doc(
        match={"kind": "hub", "type": ["msh300"]},
        payloads={},
        subdevices=subdevices,
    )


def test_hub_profile_compiles_subdevice_template():
    compiled = compile_profile(meta(hub_doc([subdevice(
        entities=[sub_entity()], payloads=subdevice_payloads())])))

    assert compiled.errors == []
    assert len(compiled.subdevices) == 1
    template = compiled.subdevices[0]
    assert template.uid == "subdevice:0"
    assert template.match == {"type": ["ms100"]}
    assert set(template.entities) == {"temperature"}


def test_subdevice_entities_default_to_subdevice():
    compiled = compile_profile(meta(hub_doc([subdevice(
        entities=[sub_entity()], payloads=subdevice_payloads())])))

    entity = compiled.subdevices[0].entities["temperature"]
    assert entity.device == "subdevice"
    assert entity.uid == "sensor:temperature"


def test_template_entities_cannot_target_the_hub():
    compiled = compile_profile(meta(hub_doc([subdevice(
        entities=[sub_entity(device="hub")],
        payloads=subdevice_payloads())])))

    assert compiled.subdevices[0].entities == {}
    assert any("must use device: subdevice" in error
               for error in compiled.errors)


def test_subdevice_template_requires_a_match_type():
    compiled = compile_profile(meta(hub_doc([{"entities": []}])))

    assert compiled.subdevices == ()
    assert any("match.type" in error for error in compiled.errors)


def test_subdevice_entity_keys_may_repeat_across_templates():
    entity_one = sub_entity()
    entity_two = sub_entity(key="temperature", name="Second")
    compiled = compile_profile(meta(hub_doc([
        subdevice(types=("ms100",), entities=[entity_one],
                  payloads=subdevice_payloads()),
        subdevice(types=("ms101",), entities=[entity_two],
                  payloads=subdevice_payloads()),
    ])))

    assert compiled.errors == []
    assert len(compiled.subdevices) == 2
    assert compiled.subdevices[1].entities["temperature"].name == "Second"


def test_subdevice_namespace_must_be_declared_in_the_template():
    compiled = compile_profile(meta(hub_doc([subdevice(
        entities=[sub_entity()])])))

    assert compiled.subdevices[0].entities == {}
    assert any("unknown state namespace" in error
               for error in compiled.errors)


def test_entity_errors_are_isolated():
    good = entity()
    bad = entity(key="broken", state={"namespace": TOGGLE_NS, "fields": {}})

    compiled = compile_profile(meta(doc(entities=[bad, good])))

    assert list(compiled.entities) == ["switch"]
    assert any("broken" in error for error in compiled.errors)


def test_unknown_method_is_ignored_instead_of_failing():
    payloads = {
        TOGGLE_NS: {"methods": ["GETACK", "FUTUREMETHOD"], "fields": {}},
    }

    compiled = compile_profile(meta(doc(
        entities=[], payloads=payloads)))

    assert compiled.namespaces[TOGGLE_NS].methods == ("GETACK",)
    assert any("unknown method" in warning
               for warning in compiled.warnings)


def test_polling_defaults():
    payloads = {
        "Appliance.RollerShutter.State": {
            "methods": ["GETACK", "SETACK", "PUSH"], "fields": {}},
        "Appliance.RollerShutter.Config": {
            "methods": ["SET", "SETACK"], "fields": {}},
    }

    compiled = compile_profile(meta(doc(entities=[], payloads=payloads)))

    state = compiled.namespaces["Appliance.RollerShutter.State"].polling
    config = compiled.namespaces["Appliance.RollerShutter.Config"].polling
    assert state.strategy == "default"
    assert state.period_s == 60
    assert state.push is True
    assert config.strategy == "once"
    assert config.push is False


def test_sensor_content_enables_periodic_polling():
    payloads = {
        "Appliance.Control.Electricity": {
            "methods": ["GETACK", "PUSH"], "content": "sensor_fast",
            "fields": {},
        },
    }

    compiled = compile_profile(meta(doc(entities=[], payloads=payloads)))
    namespace = compiled.namespaces["Appliance.Control.Electricity"]

    assert namespace.content == "sensor_fast"
    assert namespace.polling.strategy == "smart"
    assert namespace.polling.period_s == 5
    assert namespace.polling.push is False


def test_control_content_keeps_push_behaviour():
    payloads = {
        TOGGLE_NS: {
            "methods": ["GETACK", "PUSH"], "content": "control",
            "fields": {},
        },
    }

    compiled = compile_profile(meta(doc(entities=[], payloads=payloads)))
    polling = compiled.namespaces[TOGGLE_NS].polling

    assert polling.strategy == "default"
    assert polling.period_s == 60
    assert polling.push is True


def test_explicit_polling_overrides_content_policy():
    payloads = {
        "Appliance.Control.Electricity": {
            "methods": ["GETACK", "PUSH"], "content": "sensor_fast",
            "polling": {"strategy": "once", "period_s": 5, "push": True},
            "fields": {},
        },
    }

    compiled = compile_profile(meta(doc(entities=[], payloads=payloads)))
    polling = compiled.namespaces["Appliance.Control.Electricity"].polling

    assert polling.strategy == "once"
    assert polling.period_s == 5
    assert polling.push is True


@pytest.mark.parametrize("content,strategy,period,push", [
    ("constant", "once", 60, False),
    ("info", "default", 600, False),
    ("config", "default", 300, False),
    ("state", "default", 60, True),
    ("sensor_slow", "smart", 300, False),
    ("history", "smart", 300, False),
])
def test_content_polling_matrix(content, strategy, period, push):
    payloads = {
        "Appliance.Test.Content": {
            "methods": ["GET", "GETACK", "PUSH"], "content": content,
            "fields": {},
        },
    }

    compiled = compile_profile(meta(doc(entities=[], payloads=payloads)))
    polling = compiled.namespaces["Appliance.Test.Content"].polling

    assert polling.strategy == strategy
    assert polling.period_s == period
    assert polling.push is push


def test_unknown_content_is_refused():
    payloads = {
        "Appliance.Control.Electricity": {
            "methods": ["GETACK"], "content": "future_sensor",
            "fields": {},
        },
    }

    compiled = compile_profile(meta(doc(entities=[], payloads=payloads)))

    assert "Appliance.Control.Electricity" not in compiled.namespaces
    assert any("unknown content" in error for error in compiled.errors)


def test_explicit_polling_is_kept():
    payloads = {
        TOGGLE_NS: {
            "methods": ["GETACK"],
            "fields": {},
            "polling": {"strategy": "smart", "period_s": 30,
                        "push": False, "response_size": 512},
        },
    }

    compiled = compile_profile(meta(doc(entities=[], payloads=payloads)))
    polling = compiled.namespaces[TOGGLE_NS].polling

    assert polling.strategy == "smart"
    assert polling.period_s == 30
    assert polling.response_size == 512


@pytest.mark.parametrize("key", ["BadKey", "with-dash", "", 5])
def test_invalid_entity_key_is_refused(key):
    compiled = compile_profile(meta(doc(entities=[entity(key=key)])))

    assert compiled.entities == {}
    assert any("invalid entity key" in error for error in compiled.errors)


def test_non_string_state_property_is_refused():
    compiled = compile_profile(meta(doc(entities=[entity(state={
        "namespace": TOGGLE_NS,
        "fields": {1: "onoff"},
    })])))

    assert compiled.entities == {}
    assert any("invalid state path" in error for error in compiled.errors)


def test_non_string_namespace_name_is_refused():
    compiled = compile_profile(meta(doc(
        payloads={5: {"methods": ["GETACK"]}})))

    assert compiled.namespaces == {}
    assert any("malformed declaration" in error
               for error in compiled.errors)


def test_non_object_payloads_is_an_error():
    compiled = compile_profile(meta(doc(payloads=[])))

    assert compiled.namespaces == {}
    assert any("payloads must be an object" in error
               for error in compiled.errors)


@pytest.mark.parametrize("methods", [None, [], "GET", [1], [None]])
def test_invalid_methods_are_errors(methods):
    compiled = compile_profile(meta(doc(
        payloads={TOGGLE_NS: {"methods": methods}})))

    assert TOGGLE_NS not in compiled.namespaces
    assert any("methods must be" in error for error in compiled.errors)


@pytest.mark.parametrize("polling,expected", [
    ("bad", "polling must be an object"),
    ({"period_s": -1}, "invalid polling period_s"),
    ({"period_s": "60"}, "invalid polling period_s"),
    ({"push": "yes"}, "push must be a boolean"),
    ({"response_size": -1}, "invalid polling response_size"),
    ({"response_size": 1.5}, "invalid polling response_size"),
])
def test_invalid_polling_is_reported_and_defaulted(polling, expected):
    compiled = compile_profile(meta(doc(
        payloads={TOGGLE_NS: {"methods": ["GETACK"], "polling": polling}})))

    assert any(expected in error for error in compiled.errors)
    assert compiled.namespaces[TOGGLE_NS].polling.period_s == 60


def test_unknown_polling_strategy_falls_back_with_a_warning():
    compiled = compile_profile(meta(doc(
        payloads={TOGGLE_NS: {
            "methods": ["GETACK"],
            "polling": {"strategy": "future_strategy"},
        }})))

    assert compiled.errors == []
    assert any("unknown polling strategy" in warning
               for warning in compiled.warnings)
    assert compiled.namespaces[TOGGLE_NS].polling.strategy == "default"


def test_namespace_fields_must_be_an_object():
    compiled = compile_profile(meta(doc(
        payloads={TOGGLE_NS: {"methods": ["GETACK"], "fields": []}})))

    assert any("fields must be an object" in error
               for error in compiled.errors)


@pytest.mark.parametrize("digest,expected", [
    (5, "digest must be a path"),
    ("a..b", "invalid digest"),
])
def test_invalid_namespace_digest_is_an_error(digest, expected):
    compiled = compile_profile(meta(doc(
        payloads={TOGGLE_NS: {"methods": ["GETACK"], "digest": digest}})))

    assert any(expected in error for error in compiled.errors)


def test_entities_must_be_a_list():
    data = doc()
    data["entities"] = "nope"

    compiled = compile_profile(meta(data))

    assert any("entities must be a list" in error
               for error in compiled.errors)


def test_malformed_entity_is_reported():
    compiled = compile_profile(meta(doc(entities=["nope"])))

    assert compiled.entities == {}
    assert any("malformed entity" in error for error in compiled.errors)


@pytest.mark.parametrize("channel", [-1, 1.5, True, "$other", "1"])
def test_invalid_state_channel_is_refused(channel):
    compiled = compile_profile(meta(doc(entities=[entity(state={
        "namespace": TOGGLE_NS,
        "channel": channel,
        "fields": {"onoff": "onoff"},
    })])))

    assert compiled.entities == {}
    assert any("state channel" in error for error in compiled.errors)


def test_state_channel_token_requires_an_entity_channel():
    compiled = compile_profile(meta(doc(entities=[entity(
        channel=None,
        state={"namespace": TOGGLE_NS, "channel": "$channel",
               "fields": {"onoff": "onoff"}},
    )])))

    assert compiled.entities == {}
    assert any("$channel used without an entity channel" in error
               for error in compiled.errors)


@pytest.mark.parametrize("digest,expected", [
    (5, "state.digest must be a path"),
    ("a..b", "invalid state digest"),
])
def test_invalid_state_digest_is_an_error(digest, expected):
    compiled = compile_profile(meta(doc(entities=[entity(state={
        "namespace": TOGGLE_NS,
        "fields": {"onoff": "onoff"},
        "digest": digest,
    })])))

    assert compiled.entities == {}
    assert any(expected in error for error in compiled.errors)


def test_per_field_scale_and_offset_are_compiled():
    compiled = compile_profile(meta(doc(entities=[entity(state={
        "namespace": TOGGLE_NS,
        "fields": {"onoff": {"path": "togglex[0].onoff",
                             "scale": 0.1, "offset": 2}},
    })])))

    field = compiled.entities["switch"].state.fields["onoff"]
    assert field.path == "togglex[0].onoff"
    assert field.scale == 0.1
    assert field.offset == 2


@pytest.mark.parametrize("key", ["scale", "offset"])
def test_invalid_per_field_scale_is_an_error(key):
    compiled = compile_profile(meta(doc(entities=[entity(state={
        "namespace": TOGGLE_NS,
        "fields": {"onoff": {"path": "togglex[0].onoff", key: "x"}},
    })])))

    assert compiled.entities == {}
    assert any(key in error for error in compiled.errors)


def test_invalid_state_scale_is_an_error():
    compiled = compile_profile(meta(doc(entities=[entity(state={
        "namespace": TOGGLE_NS,
        "fields": {"onoff": "onoff"},
        "scale": "x",
    })])))

    assert compiled.entities == {}
    assert any("state.scale must be a number" in error
               for error in compiled.errors)


@pytest.mark.parametrize("commands,expected", [
    ([], "commands must be an object"),
    ({"turn_on": "x"}, "malformed command"),
    ({"turn_on": {"namespace": TOGGLE_NS, "payload": []}},
     "payload must be an object"),
    ({"turn_on": {"namespace": TOGGLE_NS, "payload": {"onoff": 1},
                  "value_scale": "x"}}, "value_scale must be a number"),
])
def test_invalid_commands_are_errors(commands, expected):
    compiled = compile_profile(meta(doc(
        entities=[entity(commands=commands)])))

    assert compiled.entities == {}
    assert any(expected in error for error in compiled.errors)


def test_command_channel_token_requires_an_entity_channel():
    compiled = compile_profile(meta(doc(entities=[entity(
        channel=None,
        commands={"turn_on": {"namespace": TOGGLE_NS,
                              "payload": {"channel": "$channel"}}},
    )])))

    assert compiled.entities == {}
    assert any("$channel used without an entity channel" in error
               for error in compiled.errors)


@pytest.mark.parametrize("field", [
    "name", "unit", "device_class", "entity_category",
])
def test_invalid_string_attributes_are_errors(field):
    compiled = compile_profile(meta(doc(
        entities=[entity(**{field: 5})])))

    assert compiled.entities == {}
    assert any(f"{field} must be a string" in error
               for error in compiled.errors)


def test_number_range_is_compiled():
    compiled = compile_profile(meta(doc(entities=[entity(
        key="level", platform="number",
        min_value=10, max_value=120, step=1,
        commands={"set_value": {"namespace": TOGGLE_NS,
                                "payload": {"value": "$value"}}})])))

    spec = compiled.entities["level"]
    assert spec.min_value == 10
    assert spec.max_value == 120
    assert spec.step == 1


@pytest.mark.parametrize("field", ["min_value", "max_value", "step"])
def test_invalid_numeric_attributes_are_errors(field):
    compiled = compile_profile(meta(doc(entities=[entity(
        **{field: "x"})])))

    assert compiled.entities == {}
    assert any(f"{field} must be a number" in error
               for error in compiled.errors)


def test_legacy_classifiers_are_compiled():
    compiled = compile_profile(meta(doc(entities=[entity(
        legacy_classifiers=["power", "W"])])))

    assert compiled.entities["switch"].legacy_classifiers == ("power", "W")


def test_invalid_legacy_classifiers_are_errors():
    compiled = compile_profile(meta(doc(entities=[entity(
        legacy_classifiers=[1])])))

    assert compiled.entities == {}
    assert any("legacy_classifiers" in error for error in compiled.errors)


def test_capabilities_must_be_an_object():
    compiled = compile_profile(meta(doc(
        entities=[entity(capabilities=[])])))

    assert compiled.entities == {}
    assert any("capabilities must be an object" in error
               for error in compiled.errors)


def test_quirks_must_be_a_list():
    compiled = compile_profile(meta(doc(entities=[entity(quirks="bad")])))

    assert compiled.entities == {}
    assert any("quirks must be a list" in error for error in compiled.errors)


def test_quirk_params_must_be_an_object():
    compiled = compile_profile(meta(doc(entities=[entity(
        quirks=[{"name": "config_persist", "params": []}])])))

    assert compiled.entities == {}
    assert any("params must be an object" in error
               for error in compiled.errors)


def test_malformed_subdevice_template_is_reported():
    compiled = compile_profile(meta(hub_doc(["nope"])))

    assert compiled.subdevices == ()
    assert any("malformed template" in error for error in compiled.errors)


def test_subdevice_template_name_must_be_a_string():
    template = subdevice()
    template["name"] = 5

    compiled = compile_profile(meta(hub_doc([template])))

    assert compiled.subdevices[0].name is None
    assert any("name must be a string" in error
               for error in compiled.errors)


def test_subdevice_template_entities_must_be_a_list():
    template = subdevice()
    template["entities"] = "nope"

    compiled = compile_profile(meta(hub_doc([template])))

    assert any("entities must be a list" in error
               for error in compiled.errors)


def test_subdevice_template_quirks_are_validated():
    template = subdevice()
    template["quirks"] = [{"name": "nope"}]

    compiled = compile_profile(meta(hub_doc([template])))

    assert any("unknown root quirk" in error for error in compiled.errors)


def test_lazy_compilation_cache_uses_id_version_and_digest():
    data = doc(entities=[entity()])
    compiler = ProfileCompiler()

    first = compiler.compile(meta(data, digest="h1"))
    second = compiler.compile(meta(data, digest="h1"))
    compiler.compile(meta(data, digest="h2"))
    changed = dict(data, profile={"id": "test.profile", "version": "2"})
    compiler.compile(meta(changed, digest="h1"))

    assert first is second
    assert compiler.cache_size == 3


@pytest.mark.parametrize("name,expected", [
    ("mrs100", {"cover", "position", "open_duration", "close_duration",
                "start_calibration", "backlight", "backlight_level"}),
    ("mss310", {"switch", "power", "voltage", "current", "consumption",
               "energy_total", "energy_today", "energy_hour"}),
    ("msl120", {"light"}),
    ("msh300", {"online"}),
    ("mts200", {"climate"}),
    ("mts300", {"climate"}),
    ("mss305", {"switch", "power", "voltage", "current",
                "energy_total", "energy_today", "energy_hour"}),
    ("map100", {"fan", "filter"}),
    ("ms600", {"presence", "distance", "illuminance"}),
    ("em", {"power", "voltage", "current", "consumption",
            "power_factor"}),
    ("msxh0", {"spray", "spray_mode", "light"}),
    ("hp110", {"power", "light"}),
    ("mfc", {"fan"}),
    ("mss425", {"outlet"}),
    ("mss425f", {
        "outlet_1", "outlet_2", "outlet_3",
        "outlet_4", "outlet_5", "outlet_6"}),
    ("mss", {"switch"}),
    ("msl", {"light"}),
    ("mrs", {"cover"}),
    ("mss5", {"light"}),
    ("mod", {"spray", "light"}),
])
def test_canonical_profiles_compile(name, expected):
    data = fixture_data(name)

    compiled = compile_profile(meta(data, digest="hash"))

    assert compiled.errors == []
    assert set(compiled.entities) == expected
    assert compiled.schema_version == data["schema_version"]
    assert compiled.description == data["profile"].get("description")


def test_hub_pilot_templates_compile_with_id_commands():
    data = fixture_data("msh300")

    compiled = compile_profile(meta(data, digest="hash"))

    assert compiled.errors == []
    templates = {template.name: template for template in compiled.subdevices}
    assert set(templates) == {
        "ms100", "ms130", "mts100", "ms200", "ms400", "gs559", "mst"}
    assert set(templates["ms100"].entities) == {
        "temperature", "humidity", "voltage"}
    assert set(templates["ms130"].entities) == {"temperature", "humidity"}
    climate = templates["mts100"].entities["climate"]
    assert climate.platform == "climate"
    assert climate.commands["set_temperature"].payload == {
        "temperature": [{"id": "$id", "currentSet": "$value"}]}


def test_id_token_is_refused_outside_a_subdevice_template():
    compiled = compile_profile(meta(doc(entities=[entity(commands={
        "turn_on": {"namespace": TOGGLE_NS,
                    "payload": {"id": "$id", "onoff": 1}}})])))

    assert compiled.entities == {}
    assert any("$id is only valid in a subdevice template" in error
               for error in compiled.errors)


def test_canonical_profile_entities_carry_stable_ids():
    compiled = compile_profile(meta(fixture_data("mss310"), digest="hash"))

    assert compiled.entities["switch"].uid == "switch:switch:0"
    assert compiled.entities["power"].state.namespace == \
        "Appliance.Control.Electricity"


def test_mss_v4s_optional_energy_follows_electricity():
    data = fixture_data("mss_v4s")
    without = compile_profile(
        meta(data), ["Appliance.Control.ToggleX"])
    with_electricity = compile_profile(
        meta(data), ["Appliance.Control.ToggleX",
                     "Appliance.Control.Electricity"])

    assert without.errors == []
    assert set(without.entities) == {"switch"}
    assert without.energy is None
    assert with_electricity.errors == []
    assert "energy_total" in with_electricity.entities
    assert with_electricity.energy is not None


@pytest.mark.parametrize("name", [
    "mrs100", "mss310", "mss305", "msl120", "msh300", "mts200", "mts300",
    "em", "msxh0", "hp110", "map100", "ms600", "mfc",
    "mss425", "mss425f", "mss", "mss_v4s", "msl", "mrs", "mss5", "mod",
])
def test_fixtures_match_the_canonical_broker_profiles(name):
    canonical = BROKER_PROFILES / f"{name}.yaml"
    if not canonical.exists():
        pytest.skip("broker profiles are not checked out next to the repo")
    assert (FIXTURES / f"{name}.yaml").read_bytes() == canonical.read_bytes()


def channel_template_entity():
    return entity(
        key="outlet",
        channel="$channels",
        name="Outlet $channel_number",
        state={
            "namespace": TOGGLE_NS,
            "channel": "$channel",
            "select": {"path": "togglex", "key": "channel"},
            "fields": {"onoff": "onoff"},
        },
        commands={
            "turn_on": {
                "namespace": TOGGLE_NS,
                "payload": {"channel": "$channel", "onoff": 1},
            },
        },
    )


def test_channel_template_compiles_without_a_static_channel():
    compiled = compile_profile(meta(doc(
        entities=[channel_template_entity()])))

    assert compiled.errors == []
    item = compiled.entities["outlet"]
    assert item.channel is None
    assert item.channel_template is True
    assert item.state.channel is None
    assert item.state.select_path == "togglex"
    assert item.state.select_key == "channel"


def test_channel_template_expands_for_every_device_channel():
    compiled = expand_channel_entities(
        compile_profile(meta(doc(entities=[channel_template_entity()]))),
        [2, 0])

    assert set(compiled.entities) == {"outlet_0", "outlet_2"}
    first = compiled.entities["outlet_0"]
    assert first.channel == 0
    assert first.state.channel == 0
    assert first.channel_template is False
    assert first.name == "Outlet 1"
    assert first.uid == "switch:outlet_0:0"
    assert compiled.entities["outlet_2"].state.channel == 2
    assert compiled.entities["outlet_2"].name == "Outlet 3"


def test_channel_expansion_falls_back_to_channel_zero():
    compiled = expand_channel_entities(
        compile_profile(meta(doc(entities=[channel_template_entity()]))),
        [])

    assert set(compiled.entities) == {"outlet_0"}


def test_channel_expansion_leaves_static_entities_untouched():
    static = entity()
    compiled = compile_profile(meta(doc(
        entities=[static, channel_template_entity()])))

    expanded = expand_channel_entities(compiled, [1])

    assert set(expanded.entities) == {"switch", "outlet_1"}


def test_state_select_requires_an_entity_channel():
    bad = entity(state={
        "namespace": TOGGLE_NS,
        "select": {"path": "togglex", "key": "channel"},
        "fields": {"onoff": "onoff"},
    }, channel=None)

    compiled = compile_profile(meta(doc(entities=[bad])))

    assert compiled.entities == {}
    assert any("state.select requires an entity channel" in error
               for error in compiled.errors)


@pytest.mark.parametrize("select", [
    "togglex",
    {"path": "", "key": "channel"},
    {"path": "a[-1]", "key": "channel"},
    {"path": "togglex", "key": "Channel"},
    {"path": "togglex", "key": ""},
    {"path": "togglex"},
])
def test_invalid_state_select_is_refused(select):
    compiled = compile_profile(meta(doc(
        entities=[entity(state={
            "namespace": TOGGLE_NS,
            "channel": "$channel",
            "select": select,
            "fields": {"onoff": "onoff"},
        })])))

    assert compiled.entities == {}
    assert any("state.select" in error for error in compiled.errors)


def test_channel_templates_are_refused_in_subdevice_templates():
    compiled = compile_profile(meta(doc(
        match={"kind": "hub", "type": ["msh"]},
        subdevices=[subdevice(entities=[{
            "key": "temperature",
            "platform": "sensor",
            "channel": "$channels",
            "state": {"namespace": SUBDEVICE_NS,
                      "fields": {"value": "temperature"}},
        }], payloads=subdevice_payloads())])))

    assert compiled.errors
    assert any("$channels is not supported in subdevice templates" in error
               for error in compiled.errors)


def test_channel_template_requires_a_channel_relative_state():
    bad = channel_template_entity()
    bad["state"] = dict(bad["state"], channel=0)

    compiled = compile_profile(meta(doc(entities=[bad])))

    assert compiled.entities == {}
    assert any("must read state from $channel" in error
               for error in compiled.errors)


def test_on_values_mapping_compiles():
    compiled = compile_profile(meta(doc(
        entities=[entity(state={
            "namespace": TOGGLE_NS,
            "fields": {"onoff": {"path": "onoff",
                                 "on_values": [1, 2]}},
        })])))

    assert compiled.errors == []
    assert compiled.entities["switch"].state.fields["onoff"].on_values == (
        1, 2)


@pytest.mark.parametrize("on_values", [
    [], "1", [True], [{}], [None],
])
def test_invalid_on_values_are_refused(on_values):
    compiled = compile_profile(meta(doc(
        entities=[entity(state={
            "namespace": TOGGLE_NS,
            "fields": {"onoff": {"path": "onoff",
                                 "on_values": on_values}},
        })])))

    assert compiled.entities == {}
    assert any("invalid on_values" in error for error in compiled.errors)


def test_energy_block_creates_total_day_hour_sensors():
    data = doc(
        entities=[{
            "key": "power",
            "platform": "sensor",
            "channel": 0,
            "unit": "W",
            "state": {
                "namespace": "Appliance.Control.Electricity",
                "fields": {"value": "power"},
            },
        }],
        payloads={
            "Appliance.Control.Electricity": {
                "methods": ["GETACK", "PUSH"],
                "content": "sensor_fast",
                "fields": {},
            },
        },
    )
    data["energy"] = {
        "source": "power",
        "total": {"key": "energy_total", "name": "Total"},
        "today": {"key": "energy_today", "name": "Today"},
        "hour": {"key": "energy_hour", "name": "Hour"},
    }

    compiled = compile_profile(meta(data))

    assert compiled.errors == []
    assert compiled.energy is not None
    assert compiled.energy.source == "power"
    assert {
        compiled.entities[key].device_class for key in (
            "energy_total", "energy_today", "energy_hour")
    } == {"energy"}
    assert {
        compiled.entities[key].unit for key in (
            "energy_total", "energy_today", "energy_hour")
    } == {"kWh"}


def test_energy_source_must_be_a_declared_sensor():
    data = doc(entities=[entity()], payloads={
        "Appliance.Control.ToggleX": {
            "methods": ["GETACK", "PUSH"], "content": "control", "fields": {}},
    })
    data["energy"] = {
        "source": "missing",
        "total": {"key": "energy_total"},
        "today": {"key": "energy_today"},
        "hour": {"key": "energy_hour"},
    }

    compiled = compile_profile(meta(data))

    assert compiled.energy is None
    assert any("source" in error for error in compiled.errors)


def _requires(ability="Appliance.Control.Electricity"):
    return {"abilities": [ability]}


def test_requires_filters_optional_entity_and_namespace():
    data = doc(
        entities=[entity(key="optional", requires=_requires())],
        payloads={
            TOGGLE_NS: {
                "methods": ["GETACK", "PUSH"],
                "fields": {},
                "requires": _requires(),
            },
        },
    )

    without = compile_profile(meta(data))
    empty = compile_profile(meta(data), abilities=[])
    with_ability = compile_profile(
        meta(data), abilities={"Appliance.Control.Electricity"})

    assert without.entities == {}
    assert without.namespaces == {}
    assert without.errors == []
    assert empty.entities == without.entities
    assert empty.namespaces == without.namespaces
    assert empty.errors == without.errors
    assert without.abilities_unknown is True
    assert empty.abilities_unknown is False
    assert with_ability.abilities_unknown is False
    assert with_ability.entities["optional"].requires == (
        "Appliance.Control.Electricity",)
    assert TOGGLE_NS in with_ability.namespaces
    assert with_ability.namespaces[TOGGLE_NS].requires == (
        "Appliance.Control.Electricity",)


def test_requires_needs_every_declared_ability():
    data = doc(entities=[entity(key="optional", requires={
        "abilities": ["Appliance.Control.ToggleX",
                      "Appliance.Control.Electricity"]})])

    compiled = compile_profile(
        meta(data), abilities={"Appliance.Control.ToggleX"})

    assert compiled.entities == {}


def test_invalid_requires_is_a_compile_error():
    data = doc(entities=[entity(key="optional", requires={
        "abilities": "Appliance.Control.ToggleX"})])

    compiled = compile_profile(
        meta(data), abilities={"Appliance.Control.ToggleX"})

    assert compiled.entities == {}
    assert any("requires.abilities" in error for error in compiled.errors)


def test_optional_energy_is_skipped_without_its_ability():
    data = doc(
        entities=[{
            "key": "power",
            "platform": "sensor",
            "channel": 0,
            "unit": "W",
            "state": {
                "namespace": "Appliance.Control.Electricity",
                "fields": {"value": "power"},
            },
            "requires": _requires(),
        }],
        payloads={
            "Appliance.Control.Electricity": {
                "methods": ["GETACK", "PUSH"],
                "content": "sensor_fast",
                "fields": {},
                "requires": _requires(),
            },
        },
    )
    data["energy"] = {
        "requires": _requires(),
        "source": "power",
        "total": {"key": "energy_total"},
        "today": {"key": "energy_today"},
        "hour": {"key": "energy_hour"},
    }

    without = compile_profile(meta(data))
    with_ability = compile_profile(
        meta(data), abilities={"Appliance.Control.Electricity"})

    assert without.energy is None
    assert without.errors == []
    assert "power" not in without.entities
    assert with_ability.energy is not None
    assert "power" in with_ability.entities


def test_compiler_cache_is_keyed_by_abilities():
    data = doc(
        entities=[entity(key="optional", requires=_requires())],
        payloads={
            TOGGLE_NS: {
                "methods": ["GETACK", "PUSH"],
                "fields": {},
                "requires": _requires(),
            },
        },
    )
    compiler = ProfileCompiler()
    profile = meta(data)

    without = compiler.compile(profile)
    with_ability = compiler.compile(
        profile, {"Appliance.Control.Electricity"})

    assert without is not with_ability
    assert "optional" not in without.entities
    assert "optional" in with_ability.entities
    assert compiler.cache_size == 2


def test_behavior_without_registry_is_a_compile_error():
    data = doc()
    data["behavior"] = [{"name": "missing.module", "version": "1"}]

    compiled = compile_profile(meta(data))

    assert any("unknown module" in error for error in compiled.errors)


def test_state_select_last_is_compiled():
    data = doc(
        entities=[{
            "key": "consumption",
            "platform": "sensor",
            "channel": 0,
            "state": {
                "namespace": TOGGLE_NS,
                "channel": "$channel",
                "select": {"path": "consumptionx", "key": "time",
                           "last": True},
                "fields": {"value": "value"},
            },
        }],
        payloads={TOGGLE_NS: {
            "methods": ["GETACK", "PUSH"],
            "content": "sensor_fast",
            "fields": {"consumptionx": {"type": "array", "items": {
                "type": "object",
                "fields": {"time": {"type": "integer"},
                           "value": {"type": "integer"}}}}},
        }},
    )
    compiled = compile_profile(meta(data))
    assert compiled.errors == []
    assert compiled.entities["consumption"].state.select_last is True


def test_compile_profile_accepts_firmware_and_exposes_provenance():
    from custom_components.meross_local_cloud.profiles import ProfileMeta
    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile)
    data = {
        "schema_version": 3,
        "profile": {"id": "test.firmware", "version": "1"},
        "match": {"type": ["test"]},
        "entities": [],
        "payloads": {},
    }
    compiled = compile_profile(
        ProfileMeta(id="test.firmware", version="1", source="test",
                    digest=None, requires_engine=None, data=data),
        [], firmware="1.0.0")
    assert compiled.exceptions == ()


def test_lazy_compilation_cache_includes_firmware():
    data = doc(entities=[entity()])
    compiler = ProfileCompiler()

    first = compiler.compile(meta(data, digest="h1"), firmware="7.6.20")
    same = compiler.compile(meta(data, digest="h1"), firmware="7.6.20")
    other = compiler.compile(meta(data, digest="h1"), firmware="8.3.7")
    unknown = compiler.compile(meta(data, digest="h1"), firmware=None)

    assert first is same
    assert first is not other
    assert first is not unknown
    assert compiler.cache_size == 3


def test_unknown_schema_version_is_rejected():
    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile)
    from custom_components.meross_local_cloud.profiles.models import (
        ProfileMeta)
    compiled = compile_profile(ProfileMeta(
        id="test", version="1", source="test", digest=None,
        requires_engine=None, data={"schema_version": 5,
                                    "profile": {"id": "test"}}))
    assert any("unknown schema_version" in error for error in compiled.errors)


def test_schema4_requires_engine_is_mandatory():
    data = {
        "schema_version": 4,
        "profile": {"id": "test.missing", "version": "1"},
        "match": {"type": ["test"]},
        "entities": [],
        "modules": [],
    }
    compiled = compile_profile(ProfileMeta(
        id="test.missing", version="1", source="test", digest=None,
        requires_engine=None, data=data))
    assert any("requires_engine" in error for error in compiled.errors)


def test_schema3_reports_raw_and_effective_abilities():
    from custom_components.meross_local_cloud.profiles import ProfileMeta
    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile)
    data = {
        "schema_version": 3,
        "profile": {"id": "test.abilities", "version": "1"},
        "match": {"type": ["test"]},
        "entities": [],
        "payloads": {},
    }
    meta = ProfileMeta(id="test.abilities", version="1", source="test",
                       digest=None, requires_engine=None, data=data)

    known = compile_profile(meta, ["Appliance.Control.ToggleX"])
    assert known.abilities == ("Appliance.Control.ToggleX",)
    # Schéma 3 : pas d'exceptions -> brut = effectif.
    assert known.effective_abilities == known.abilities
    assert known.abilities_unknown is False

    unknown = compile_profile(meta)  # abilities=None
    assert unknown.abilities == ()
    assert unknown.effective_abilities == ()
    assert unknown.abilities_unknown is True


def test_unknown_schema_version_reports_ability_fields():
    from custom_components.meross_local_cloud.profiles import ProfileMeta
    from custom_components.meross_local_cloud.profiles.compiler import (
        compile_profile)
    data = {
        "schema_version": 99,
        "profile": {"id": "test.unknown", "version": "1"},
    }
    compiled = compile_profile(
        ProfileMeta(id="test.unknown", version="1", source="test",
                    digest=None, requires_engine=None, data=data),
        ["Appliance.Control.ToggleX"])
    assert compiled.errors  # unknown schema_version signalé
    assert compiled.abilities == ("Appliance.Control.ToggleX",)
    assert compiled.effective_abilities == ("Appliance.Control.ToggleX",)
    assert compiled.abilities_unknown is False


def test_legacy_subdevice_exceptions_key_remains_ignored():
    template = subdevice(
        entities=[sub_entity()], payloads=subdevice_payloads())
    template["exceptions"] = {"abilities": {"add": [{
        "ability": "Test.Legacy.Marker", "reason": "legacy control",
    }]}}

    compiled = compile_profile(meta(hub_doc([template])), [])

    assert compiled.errors == []
    assert len(compiled.subdevices) == 1
    assert compiled.exceptions == ()
    assert "Test.Legacy.Marker" not in compiled.effective_abilities


def test_legacy_subdevice_non_dict_mapping_remains_malformed():
    from collections import UserDict

    template = UserDict(subdevice())
    template["exceptions"] = {}

    compiled = compile_profile(meta(hub_doc([template])), [])

    assert compiled.subdevices == ()
    assert any("malformed template" in error for error in compiled.errors)
    assert not any("subdevice[0].exceptions" in error
                   for error in compiled.errors)

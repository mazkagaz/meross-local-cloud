"""Tests for integration-side clock observation diagnostics."""

from custom_components.meross_local_cloud.clock_diagnostics import (
    ClockTracker,
    parse_header_timestamp,
)

NOW = 1_700_000_000.0
DEVICE = "clock-device"


def test_valid_timestamp_and_milliseconds():
    assert parse_header_timestamp(
        {"timestamp": int(NOW), "timestampMs": 250}) == NOW + 0.25


def test_boot_relative_and_invalid_timestamps_are_ignored():
    for header in (None, {}, {"timestamp": 0}, {"timestamp": 5},
                   {"timestamp": "1700000000"}, {"timestamp": True}):
        assert parse_header_timestamp(header) is None


def test_invalid_milliseconds_fall_back_to_seconds():
    assert parse_header_timestamp(
        {"timestamp": int(NOW), "timestampMs": 1000}) == NOW


def test_tracker_reports_ok_warning_and_critical_states():
    tracker = ClockTracker(alpha=1.0)
    tracker.observe(DEVICE, {"timestamp": int(NOW)}, NOW)
    assert tracker.state(DEVICE)["state"] == "ok"

    tracker.observe(DEVICE, {"timestamp": int(NOW + 3)}, NOW)
    assert tracker.state(DEVICE)["state"] == "warning"

    tracker.observe(DEVICE, {"timestamp": int(NOW + 8)}, NOW)
    state = tracker.state(DEVICE)
    assert state["state"] == "critical"
    assert state["timestamp_usable"] is True
    assert state["sync_owner"] == "broker"
    assert state["samples"] == 3


def test_tracker_marks_an_invalid_latest_timestamp():
    tracker = ClockTracker()
    tracker.observe(DEVICE, {"timestamp": int(NOW)}, NOW)
    tracker.observe(DEVICE, {"timestamp": 5}, NOW)

    state = tracker.state(DEVICE)
    assert state["state"] == "invalid"
    assert state["timestamp_usable"] is False
    assert state["invalid_samples"] == 1


def test_tracker_uses_device_time_when_valid_and_freezes_on_invalid():
    tracker = ClockTracker()
    tracker.observe(DEVICE, {"timestamp": int(NOW)}, NOW)

    assert tracker.reference_time(DEVICE, NOW + 10) == NOW

    tracker.observe(DEVICE, {"timestamp": 5}, NOW)
    assert tracker.reference_time(DEVICE, NOW + 10) == NOW + 10


def test_unknown_device_has_no_state_and_summary_can_be_forgotten():
    tracker = ClockTracker()
    tracker.observe(DEVICE, {"timestamp": int(NOW)}, NOW)

    assert tracker.summary()[DEVICE]["state"] == "ok"
    tracker.forget(DEVICE)
    assert tracker.state(DEVICE) is None
    assert tracker.summary() == {}

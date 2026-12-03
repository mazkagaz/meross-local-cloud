"""Device timestamp tracking for integration diagnostics.

The broker owns active clock synchronization. This module only observes the
timestamps carried by device messages so diagnostics can expose drift and so
later telemetry can use a device timestamp when it is usable.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

MIN_VALID_EPOCH = 1_000_000_000.0
SMOOTHING_ALPHA = 0.25
WARN_AFTER_S = 2.0
CRITICAL_AFTER_S = 5.0
SYNC_OWNER = "broker"


def parse_header_timestamp(header: Any) -> Optional[float]:
    """Return a valid epoch timestamp in seconds, or None."""
    if not isinstance(header, dict):
        return None
    timestamp = header.get("timestamp")
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        return None
    try:
        seconds = float(timestamp)
    except (OverflowError, TypeError, ValueError):
        return None
    if not math.isfinite(seconds) or seconds < MIN_VALID_EPOCH:
        return None
    millis = header.get("timestampMs", 0)
    if (isinstance(millis, bool) or not isinstance(millis, (int, float))
            or not 0 <= float(millis) < 1000):
        millis = 0
    return seconds + float(millis) / 1000.0


@dataclass
class ClockState:
    """Latest timestamp observation for one device."""

    offset_s: Optional[float] = None
    last_device_timestamp: Optional[float] = None
    last_received_at: Optional[float] = None
    samples: int = 0
    invalid_samples: int = 0
    timestamp_valid: bool = False

    def as_dict(self) -> Dict[str, Any]:
        if not self.samples and not self.invalid_samples:
            state = "unknown"
        elif not self.timestamp_valid:
            state = "invalid"
        else:
            drift = abs(self.offset_s or 0.0)
            state = (
                "critical" if drift > CRITICAL_AFTER_S
                else "warning" if drift > WARN_AFTER_S
                else "ok"
            )
        return {
            "state": state,
            "sync_owner": SYNC_OWNER,
            "timestamp_usable": self.timestamp_valid,
            "offset_s": (round(self.offset_s, 3)
                         if self.offset_s is not None else None),
            "last_device_timestamp": self.last_device_timestamp,
            "last_received_at": self.last_received_at,
            "samples": self.samples,
            "invalid_samples": self.invalid_samples,
        }


@dataclass
class ClockTracker:
    """Track smoothed clock offsets without performing active synchronization."""

    alpha: float = SMOOTHING_ALPHA
    _states: Dict[str, ClockState] = field(default_factory=dict)

    def observe(self, device_uuid: str, header: Any,
                received_at: Optional[float] = None) -> bool:
        """Observe one device header; return True when its timestamp is valid."""
        state = self._states.setdefault(device_uuid, ClockState())
        now = float(received_at) if received_at is not None else time.time()
        state.last_received_at = now
        device_time = parse_header_timestamp(header)
        if device_time is None:
            state.invalid_samples += 1
            state.timestamp_valid = False
            return False

        if state.offset_s is None:
            state.offset_s = device_time - now
        else:
            raw = device_time - now
            state.offset_s = (state.offset_s * (1.0 - self.alpha)
                              + raw * self.alpha)
        state.last_device_timestamp = device_time
        state.samples += 1
        state.timestamp_valid = True
        return True

    def state(self, device_uuid: str) -> Optional[Dict[str, Any]]:
        state = self._states.get(device_uuid)
        return state.as_dict() if state is not None else None

    def reference_time(self, device_uuid: str,
                       fallback: float) -> float:
        """Use the last valid device timestamp, otherwise the fallback."""
        state = self._states.get(device_uuid)
        if state is None or not state.timestamp_valid:
            return fallback
        return state.last_device_timestamp or fallback

    def summary(self) -> Dict[str, Dict[str, Any]]:
        return {
            device_uuid: state.as_dict()
            for device_uuid, state in self._states.items()
        }

    def forget(self, device_uuid: str) -> None:
        self._states.pop(device_uuid, None)

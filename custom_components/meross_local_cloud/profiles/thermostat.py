"""Built-in thermostat behavior module.

The first version covers the common Thermostat.Mode climate entity. It keeps
the profile as owner of the namespace and polling; configuration and schedules
will be added only after their captures are validated.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import Any, Mapping

from .models import (
    CommandSpec,
    EntitySpec,
    FieldSpec,
    NamespaceSpec,
    StateSpec,
)
from .modules import (
    CalendarEventView,
    CommandRequest,
    CompileContext,
    ModuleDefinition,
    RuntimeContext,
)

THERMOSTAT_MODULE_NAME = "meross.thermostat"
THERMOSTAT_MODULE_VERSION = "1"
MODE_NS = "Appliance.Control.Thermostat.Mode"

THERMOSTAT_OPTIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "family": {"type": "string", "enum": ["mts200", "mts300"]},
        "channel": {"type": "integer"},
        "configuration": {"type": "boolean"},
        "diagnostics": {"type": "boolean"},
        "calendar": {"type": "boolean"},
    },
    "required": ["family"],
    "additionalProperties": False,
}

_FAMILY_SCALE = {
    "mts200": (0.1, 10),
    "mts300": (0.01, 100),
}

_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_SCHEDULE_NS = {
    "mts200": "Appliance.Control.Thermostat.Schedule",
    "mts300": "Appliance.Control.Thermostat.ScheduleB",
}


class ThermostatRuntime:
    def __init__(self, context: RuntimeContext, options: Mapping[str, Any]):
        self.context = context
        self.family = options.get("family")
        self.schedule_ns = _SCHEDULE_NS.get(self.family)
        self.scale, _ = _FAMILY_SCALE.get(self.family, (0.1, 10))
        self.schedule: dict[str, list[list[int]]] = {
            day: [] for day in _WEEKDAYS}
        self.calendar_features = 7 if self.family == "mts200" else 0

    def dispatch(self, namespace, method, payload, sample_time):
        if namespace != self.schedule_ns or method not in (
                "GETACK", "PUSH", "SETACK"):
            return 0
        if not isinstance(payload, Mapping):
            return 0
        source = payload.get("schedule", payload)
        if not isinstance(source, Mapping):
            return 0
        changed = 0
        for day in _WEEKDAYS:
            entries = source.get(day)
            if isinstance(entries, list):
                self.schedule[day] = [
                    list(entry) for entry in entries
                    if isinstance(entry, (list, tuple)) and entry
                ]
                changed += 1
        return changed

    def calendar_next(self, now: datetime):
        events = self.calendar_events(now, now + timedelta(days=8))
        return events[0] if events else None

    def calendar_events(self, start: datetime, end: datetime):
        if not isinstance(start, datetime) or not isinstance(end, datetime):
            return []
        events = []
        cursor_day = start.date()
        last_day = end.date()
        while cursor_day <= last_day:
            entries = self.schedule.get(_WEEKDAYS[cursor_day.weekday()], [])
            minutes = 0
            for index, entry in enumerate(entries):
                try:
                    duration = int(entry[0])
                    temperature = float(entry[1]) * self.scale
                except (IndexError, TypeError, ValueError):
                    continue
                if duration <= 0:
                    continue
                event_start = datetime.combine(
                    cursor_day, datetime.min.time(), tzinfo=start.tzinfo
                ) + timedelta(minutes=minutes)
                event_end = event_start + timedelta(minutes=duration)
                minutes += duration
                if event_end <= start or event_start >= end:
                    continue
                events.append(CalendarEventView(
                    start=event_start,
                    end=event_end,
                    summary=f"{temperature:g} °C",
                    uid=f"{_WEEKDAYS[cursor_day.weekday()]}#{index}",
                    rrule="FREQ=WEEKLY",
                ))
            cursor_day += timedelta(days=1)
        return sorted(events, key=lambda event: event.start)


    def _schedule_payload(self):
        return {day: [list(entry) for entry in entries]
                for day, entries in self.schedule.items()}

    @staticmethod
    def _event_minutes(event: Mapping[str, Any]):
        start = event.get("start")
        end = event.get("end")
        summary = event.get("summary", "")
        if not isinstance(start, datetime) or not isinstance(end, datetime):
            raise ValueError("calendar events require start and end datetimes")
        if start.date() != end.date():
            raise ValueError("events must not cross midnight")
        match = re.search(r"[-+]?\d+(?:\.\d+)?", str(summary))
        if match is None:
            raise ValueError("event summary must contain a temperature")
        start_minutes = start.hour * 60 + start.minute
        end_minutes = end.hour * 60 + end.minute
        if end_minutes <= start_minutes:
            raise ValueError("event end must be after its start")
        if end_minutes - start_minutes < 15:
            raise ValueError("minimum event duration is 15 minutes")
        temperature = round(float(match.group()) * 10)
        return start.weekday(), start_minutes, end_minutes, temperature

    def _edit_create(self, event: Mapping[str, Any]):
        day_index, start, end, temperature = self._event_minutes(event)
        day = _WEEKDAYS[day_index]
        entries = self.schedule.get(day, [])
        segments = []
        cursor = 0
        for entry in entries:
            duration = int(entry[0])
            value = int(entry[1])
            segments.append([cursor, cursor + duration, value])
            cursor += duration
        if cursor < 1440:
            segments.append([cursor, 1440, segments[-1][2] if segments else temperature])
        new_segments = []
        for begin, finish, value in segments:
            if finish <= start or begin >= end:
                new_segments.append([begin, finish, value])
            else:
                if begin < start:
                    new_segments.append([begin, start, value])
                if finish > end:
                    new_segments.append([end, finish, value])
        new_segments.append([start, end, temperature])
        new_segments.sort()
        merged = []
        for segment in new_segments:
            if merged and merged[-1][2] == segment[2] and merged[-1][1] == segment[0]:
                merged[-1][1] = segment[1]
            else:
                merged.append(segment)
        self.schedule[day] = [
            [finish - begin, value] for begin, finish, value in merged]
        return self._schedule_payload()

    def _edit_delete(self, uid: str):
        day_name, _, index_text = str(uid).partition("#")
        if day_name not in self.schedule or not index_text.isdecimal():
            raise ValueError("invalid schedule event uid")
        entries = self.schedule[day_name]
        index = int(index_text)
        if index >= len(entries) or len(entries) <= 1:
            raise ValueError("invalid schedule event uid")
        removed = entries.pop(index)
        if index > 0:
            entries[index - 1][0] += removed[0]
        else:
            entries[0][0] += removed[0]
        return self._schedule_payload()

    def calendar_create_event(self, event: Mapping[str, Any]):
        payload = self._edit_create(event)
        return CommandRequest(namespace=self.schedule_ns, payload=payload)

    def calendar_update_event(self, uid: str, event: Mapping[str, Any]):
        self._edit_delete(uid)
        payload = self._edit_create(event)
        return CommandRequest(namespace=self.schedule_ns, payload=payload)

    def calendar_delete_event(self, uid: str):
        payload = self._edit_delete(uid)
        return CommandRequest(namespace=self.schedule_ns, payload=payload)


def _runtime(context: RuntimeContext, options: Mapping[str, Any]):
    return ThermostatRuntime(context, options)


def _field(path: str, scale: float | None = None) -> FieldSpec:
    return FieldSpec(path=path, scale=scale)


def _field_at(path: str, scale: float | None = None,
              on_values: tuple | None = None) -> FieldSpec:
    return FieldSpec(path=path, scale=scale, on_values=on_values)


def _ensure_namespace(context: CompileContext, namespace: str,
                      fields: dict) -> None:
    if namespace not in context.compiled.namespaces:
        context.add_namespace(NamespaceSpec(
            namespace=namespace,
            methods=("GET", "SET", "GETACK", "SETACK", "PUSH"),
            content="config",
            fields=fields,
        ))


def _number(context: CompileContext, key: str, namespace: str,
            payload_key: str, path: str, scale: float, value_scale: float,
            min_value: float, max_value: float) -> None:
    context.add_entity(EntitySpec(
        uid="ignored",
        key=key,
        platform="number",
        name=key.replace("_", " ").title(),
        min_value=min_value,
        max_value=max_value,
        step=0.5,
        entity_category="config",
        state=StateSpec(namespace=namespace,
                        fields={"value": _field_at(path, scale)}),
        commands={
            "set_value": CommandSpec(
                namespace=namespace,
                payload={payload_key: [{
                    "channel": 0, "value": "$value"}]},
                value_scale=value_scale,
            ),
        },
    ))


def _compile_thermostat(context: CompileContext,
                        options: Mapping[str, Any]) -> None:
    family = options.get("family")
    if family not in _FAMILY_SCALE:
        context.error(f"unsupported thermostat family {family!r}")
        return
    if context.require_namespace(MODE_NS) is None:
        return
    channel = options.get("channel", 0)
    if not isinstance(channel, int) or isinstance(channel, bool) or channel < 0:
        context.error("thermostat channel must be a non-negative integer")
        return
    scale, value_scale = _FAMILY_SCALE[family]
    context.add_entity(EntitySpec(
        uid="ignored",
        key="climate",
        platform="climate",
        channel=channel,
        name="Thermostat",
        capabilities={
            "hvac_modes": ["off", "heat", "cool", "auto"],
            "min_temp": 5,
            "max_temp": 35,
            "temp_step": 0.5,
        },
        state=StateSpec(
            namespace=MODE_NS,
            channel=channel,
            fields={
                "current_temperature": _field(
                    "mode[0].currentTemp", scale),
                "target_temperature": _field(
                    "mode[0].targetTemp", scale),
                "mode": _field("mode[0].mode"),
                "onoff": _field("mode[0].onoff"),
                "state": _field("mode[0].state"),
                "min_temp": _field("mode[0].min", scale),
                "max_temp": _field("mode[0].max", scale),
            },
        ),
        commands={
            "turn_on": CommandSpec(
                namespace=MODE_NS,
                payload={"mode": [{"channel": channel, "onoff": 1}]},
            ),
            "turn_off": CommandSpec(
                namespace=MODE_NS,
                payload={"mode": [{"channel": channel, "onoff": 0}]},
            ),
            "set_temperature": CommandSpec(
                namespace=MODE_NS,
                payload={"mode": [{"channel": channel,
                                   "targetTemp": "$value"}]},
                value_scale=value_scale,
            ),
        },
    ))
    if options.get("configuration"):
        calibration_ns = "Appliance.Control.Thermostat.Calibration"
        _ensure_namespace(context, calibration_ns, {
            "calibration": {"type": "array", "items": {"type": "object", "fields": {
                "channel": {"type": "integer"},
                "value": {"type": "integer"},
                "min": {"type": "integer"},
                "max": {"type": "integer"},
            }}},
        })
        _number(context, "calibration", calibration_ns, "calibration",
                "calibration[0].value", scale, value_scale, -5, 5)
        deadzone_ns = "Appliance.Control.Thermostat.DeadZone"
        _ensure_namespace(context, deadzone_ns, {
            "deadZone": {"type": "array", "items": {"type": "object", "fields": {
                "channel": {"type": "integer"},
                "value": {"type": "integer"},
                "min": {"type": "integer"},
                "max": {"type": "integer"},
            }}},
        })
        _number(context, "dead_zone", deadzone_ns, "deadZone",
                "deadZone[0].value", scale, value_scale, 0.5, 5)
    if options.get("diagnostics"):
        window_ns = "Appliance.Control.Thermostat.WindowOpened"
        _ensure_namespace(context, window_ns, {
            "windowOpened": {"type": "array", "items": {"type": "object", "fields": {
                "channel": {"type": "integer"},
                "status": {"type": "integer"},
            }}},
        })
        context.add_entity(EntitySpec(
            uid="ignored",
            key="window",
            platform="binary_sensor",
            name="Window",
            device_class="window",
            entity_category="diagnostic",
            state=StateSpec(
                namespace=window_ns,
                fields={"value": _field_at(
                    "windowOpened[0].status", on_values=(1,))},
            ),
        ))
    if options.get("calendar"):
        schedule_ns = _SCHEDULE_NS[family]
        if schedule_ns not in context.compiled.namespaces:
            context.add_namespace(NamespaceSpec(
                namespace=schedule_ns,
                methods=("GET", "SET", "GETACK", "SETACK", "PUSH"),
                content="config",
                fields={"schedule": {"type": "object"}},
            ))
        context.add_entity(EntitySpec(
            uid="ignored",
            key="schedule",
            platform="calendar",
            name="Schedule",
            entity_category="config",
            capabilities={"read_only": True},
        ))


THERMOSTAT_MODULE = ModuleDefinition(
    name=THERMOSTAT_MODULE_NAME,
    version=THERMOSTAT_MODULE_VERSION,
    min_engine=">=2.8.0",
    options_schema=THERMOSTAT_OPTIONS_SCHEMA,
    compile_fn=_compile_thermostat,
    runtime_fn=_runtime,
)

"""Controlled hub subdevice discovery.

The module never creates arbitrary subdevices: it can only instantiate a
template already present in the profile.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from .modules import (
    CompileContext,
    ModuleDefinition,
    RuntimeContext,
    SubDeviceDiscovery,
)

HUB_MODULE_NAME = "meross.hub"
HUB_MODULE_VERSION = "1"
HUB_OPTIONS_SCHEMA = {
    "type": "object",
    "properties": {"discovery": {"type": "boolean"}},
    "additionalProperties": False,
}
_DISCOVERY_NAMESPACES = {
    "Appliance.Hub.Sensor.All",
    "Appliance.Hub.Bind",
    "Appliance.Hub.Sensor.TempHum",
}


def _compile_hub(context: CompileContext, options: Mapping[str, Any]) -> None:
    # Static templates stay owned by the profile; the module only adds runtime
    # discovery for types already declared there.
    return


def _matches(template, type_name: str) -> bool:
    for item in (template.match.get("type") or ()):
        if isinstance(item, str) and (
                type_name == item or type_name.startswith(item)):
            return True
    return False


class HubRuntime:
    def __init__(self, context: RuntimeContext,
                 options: Mapping[str, Any]) -> None:
        self.context = context
        self.options = options

    def dispatch(self, namespace, method, payload, sample_time):
        return 0

    def discover_subdevices(self, namespace, method,
                            payload) -> Iterable[SubDeviceDiscovery]:
        if namespace not in _DISCOVERY_NAMESPACES:
            return ()
        if not isinstance(payload, Mapping):
            return ()
        items = payload.get("all")
        if not isinstance(items, list):
            items = payload.get("bind")
        if not isinstance(items, list):
            items = [payload]
        found = []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            subdevice_id = item.get("id") or item.get("subId")
            if not isinstance(subdevice_id, str) or not subdevice_id:
                continue
            for key in item:
                if key in ("id", "subId", "online", "status"):
                    continue
                for template in self.context.compiled.subdevices:
                    if _matches(template, str(key)):
                        found.append(SubDeviceDiscovery(
                            template_name=template.uid,
                            subdevice_id=subdevice_id,
                        ))
                        break
                else:
                    continue
                break
        return found


def _runtime(context: RuntimeContext, options: Mapping[str, Any]):
    return HubRuntime(context, options)


HUB_MODULE = ModuleDefinition(
    name=HUB_MODULE_NAME,
    version=HUB_MODULE_VERSION,
    min_engine=">=2.8.0",
    options_schema=HUB_OPTIONS_SCHEMA,
    subdevice_discovery=True,
    compile_fn=_compile_hub,
    runtime_fn=_runtime,
)

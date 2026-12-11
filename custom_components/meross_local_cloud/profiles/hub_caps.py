"""Schema 4 hub capabilities."""
from __future__ import annotations

from dataclasses import replace as _replace

from .capabilities import CapabilityDefinition

HUB_ONLINE = CapabilityDefinition(
    name="meross.cap.hub.online",
    version="1.0.0",
    priority=10,
    requires_abilities=("Appliance.System.Online",),
    consumes_namespaces=("Appliance.System.Online",),
    fields={"online": {"type": "boolean"}},
    state={"namespace": "Appliance.System.Online",
           "fields": {"value": "online.status"}},
    contract_semantics="hub online state and controlled subdevice discovery",
)

HUB_CAPABILITIES = (HUB_ONLINE,)

__all__ = ["HUB_CAPABILITIES", "HUB_ONLINE"]



_ONLINE_PAYLOAD = {
    "methods": ["GETACK", "PUSH"],
    "content": "state",
    "fields": {
        "online": {
            "type": "object",
            "fields": {"status": {"type": "integer"}},
        },
    },
}

HUB_ONLINE_V2 = _replace(
    HUB_ONLINE, version="2.0.0",
    payloads={"Appliance.System.Online": _ONLINE_PAYLOAD})

HUB_CAPABILITIES = (HUB_ONLINE, HUB_ONLINE_V2)

__all__ += ["HUB_ONLINE_V2"]

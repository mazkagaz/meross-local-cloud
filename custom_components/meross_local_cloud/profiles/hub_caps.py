"""Schema 4 hub capabilities."""
from __future__ import annotations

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

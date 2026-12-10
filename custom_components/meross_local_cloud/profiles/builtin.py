"""Built-in module registry shipped with the profile engine."""
from __future__ import annotations

from .capabilities import CapabilityRegistry
from .cover import COVER_MODULE
from .energy import ENERGY_MODULE
from .energy_caps import ENERGY_CAPABILITIES
from .energy_entity import ENERGY_ENTITY_MODULE
from .entity_modules import EntityModuleRegistry
from .garage import GARAGE_MODULE
from .hub import HUB_MODULE
from .modules import ModuleRegistry
from .onoff import TOGGLEX_ONOFF
from .thermostat import THERMOSTAT_MODULE
from .toggle import TOGGLE_MODULE

DEFAULT_REGISTRY = ModuleRegistry([
    COVER_MODULE, ENERGY_MODULE, GARAGE_MODULE, HUB_MODULE,
    THERMOSTAT_MODULE])
DEFAULT_CAPABILITIES = CapabilityRegistry([TOGGLEX_ONOFF, *ENERGY_CAPABILITIES])
DEFAULT_ENTITY_MODULES = EntityModuleRegistry([TOGGLE_MODULE, ENERGY_ENTITY_MODULE])

__all__ = [
    "DEFAULT_REGISTRY",
    "DEFAULT_CAPABILITIES",
    "DEFAULT_ENTITY_MODULES",
]

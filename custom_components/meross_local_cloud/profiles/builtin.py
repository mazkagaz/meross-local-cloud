"""Built-in module registry shipped with the profile engine."""
from __future__ import annotations

from .capabilities import CapabilityRegistry
from .cover import COVER_MODULE
from .energy import ENERGY_MODULE
from .energy_caps import ENERGY_CAPABILITIES
from .light_caps import LIGHT_CAPABILITIES, LIGHT_LIGHT_V2
from .cover_caps import COVER_CAPABILITIES, COVER_ROLLERSHUTTER_V2, COVER_CONFIG_V2, COVER_BACKLIGHT_V2
from .thermostat_caps import THERMOSTAT_CAPABILITIES
from .garage_caps import GARAGE_CAPABILITIES
from .hub_caps import HUB_CAPABILITIES
from .energy_entity import ENERGY_ENTITY_MODULE, ENERGY_ENTITY_MODULE_V3
from .light_entity import LIGHT_ENTITY_MODULE, LIGHT_ENTITY_MODULE_V3
from .cover_entity import COVER_ENTITY_MODULE, COVER_ENTITY_MODULE_V3
from .thermostat_entity import THERMOSTAT_ENTITY_MODULE
from .garage_entity import GARAGE_ENTITY_MODULE
from .hub_entity import HUB_ENTITY_MODULE
from .entity_modules import EntityModuleRegistry
from .garage import GARAGE_MODULE
from .hub import HUB_MODULE
from .modules import ModuleRegistry
from .onoff import TOGGLEX_ONOFF, TOGGLEX_ONOFF_V2
from .thermostat import THERMOSTAT_MODULE
from .toggle import TOGGLE_MODULE, TOGGLE_MODULE_V3

DEFAULT_REGISTRY = ModuleRegistry([
    COVER_MODULE, ENERGY_MODULE, GARAGE_MODULE, HUB_MODULE,
    THERMOSTAT_MODULE])
DEFAULT_CAPABILITIES = CapabilityRegistry([
    TOGGLEX_ONOFF, TOGGLEX_ONOFF_V2, *ENERGY_CAPABILITIES,
    *LIGHT_CAPABILITIES, *COVER_CAPABILITIES,
    *THERMOSTAT_CAPABILITIES, *GARAGE_CAPABILITIES, *HUB_CAPABILITIES,
])
DEFAULT_ENTITY_MODULES = EntityModuleRegistry([
    TOGGLE_MODULE, TOGGLE_MODULE_V3,
    ENERGY_ENTITY_MODULE, ENERGY_ENTITY_MODULE_V3,
    LIGHT_ENTITY_MODULE,
    LIGHT_ENTITY_MODULE_V3, COVER_ENTITY_MODULE, COVER_ENTITY_MODULE_V3,
    THERMOSTAT_ENTITY_MODULE, GARAGE_ENTITY_MODULE, HUB_ENTITY_MODULE,
])

__all__ = [
    "DEFAULT_REGISTRY",
    "DEFAULT_CAPABILITIES",
    "DEFAULT_ENTITY_MODULES",
]

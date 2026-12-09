"""Built-in module registry shipped with the profile engine."""
from __future__ import annotations

from .energy import ENERGY_MODULE
from .modules import ModuleRegistry
from .thermostat import THERMOSTAT_MODULE

DEFAULT_REGISTRY = ModuleRegistry([ENERGY_MODULE, THERMOSTAT_MODULE])

__all__ = ["DEFAULT_REGISTRY"]

"""Built-in module registry shipped with the profile engine."""
from __future__ import annotations

from .energy import ENERGY_MODULE
from .modules import ModuleRegistry

DEFAULT_REGISTRY = ModuleRegistry([ENERGY_MODULE])

__all__ = ["DEFAULT_REGISTRY"]

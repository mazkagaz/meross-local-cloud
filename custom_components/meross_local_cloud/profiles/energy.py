"""Built-in energy behavior module.

The module turns an existing power entity into the generic total/day/hour
energy outputs. It deliberately consumes the profile namespace and never
changes its fields or polling.
"""
from __future__ import annotations

from typing import Any, Mapping

from .models import EnergyMeter, EnergySpec
from .modules import CompileContext, ModuleDefinition

ENERGY_MODULE_NAME = "meross.energy"
ENERGY_MODULE_VERSION = "1"

ENERGY_OPTIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "source": {"type": "string"},
    },
    "additionalProperties": False,
}


def _compile_energy(context: CompileContext, options: Mapping[str, Any]) -> None:
    source = options.get("source", "power")
    if not isinstance(source, str) or not source:
        context.error("energy source must be a non-empty string")
        return
    if source not in context.compiled.entities:
        context.error(f"energy source entity {source!r} is not declared")
        return
    context.set_energy(EnergySpec(
        source=source,
        total=EnergyMeter(key="energy_total", name="Energy total"),
        today=EnergyMeter(key="energy_today", name="Energy today"),
        hour=EnergyMeter(key="energy_hour", name="Energy hour"),
    ))


ENERGY_MODULE = ModuleDefinition(
    name=ENERGY_MODULE_NAME,
    version=ENERGY_MODULE_VERSION,
    min_engine=">=2.8.0",
    options_schema=ENERGY_OPTIONS_SCHEMA,
    compile_fn=_compile_energy,
)

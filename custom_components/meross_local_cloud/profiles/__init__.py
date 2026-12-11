"""Device profile engine (D2)."""
from .compiler import (
    ProfileCompiler,
    compile_profile,
    expand_channel_entities,
)
from .constants import ENGINE_VERSION
from .manifest import build_engine_manifest
from .match import (
    MatchContext,
    MatchResult,
    match_candidates,
    match_profile,
)
from .builtin import (
    DEFAULT_CAPABILITIES,
    DEFAULT_ENTITY_MODULES,
    DEFAULT_REGISTRY,
)
from .capabilities import (
    CapabilityContractError,
    CapabilityDefinition,
    CapabilityRegistry,
    EMPTY_CAPABILITIES,
)
from .cover import COVER_MODULE
from .entity_plan import (
    EntityPlan,
    PlanCommand,
    PlanField,
    PlanState,
    Provenance,
)
from .entity_modules import (
    CapabilityCandidate,
    CapabilityGroup,
    EMPTY_ENTITY_MODULES,
    EntityModuleContractError,
    EntityModuleDefinition,
    EntityModuleRegistry,
    EntityTemplate,
)
from .garage import GARAGE_MODULE
from .hub import HUB_MODULE
from .onoff import TOGGLEX_ONOFF
from .modules import (
    CalendarEventView,
    CommandRequest,
    CompileContext,
    EMPTY_REGISTRY,
    ModuleContractError,
    ModuleDefinition,
    ModuleRegistry,
    RuntimeContext,
    SubDeviceDiscovery,
)
from .models import (
    CommandSpec,
    CompiledProfile,
    EntitySpec,
    FieldSpec,
    NamespaceSpec,
    PollingSpec,
    ProfileMeta,
    StateSpec,
    SubDeviceTemplate,
)
from .paths import MISSING, get_path, parse_path, substitute
from .registry import ProfileRegistry
from .runtime import DeviceRuntime, EntityState, SubDeviceRuntime
from .scheduler import DeviceScheduler

__all__ = [
    "ENGINE_VERSION",
    "CapabilityContractError",
    "CapabilityDefinition",
    "CapabilityRegistry",
    "DEFAULT_CAPABILITIES",
    "DEFAULT_ENTITY_MODULES",
    "EMPTY_ENTITY_MODULES",
    "EntityModuleContractError",
    "EntityModuleDefinition",
    "EntityModuleRegistry",
    "EntityTemplate",
    "EntityPlan",
    "PlanCommand",
    "PlanField",
    "PlanState",
    "Provenance",
    "CapabilityCandidate",
    "CapabilityGroup",
    "EMPTY_CAPABILITIES",
    "TOGGLEX_ONOFF",
    "CalendarEventView",
    "CommandRequest",
    "CommandSpec",
    "CompileContext",
    "CompiledProfile",
    "DeviceRuntime",
    "DeviceScheduler",
    "EntitySpec",
    "EntityState",
    "FieldSpec",
    "MISSING",
    "COVER_MODULE",
    "GARAGE_MODULE",
    "HUB_MODULE",
    "MatchContext",
    "MatchResult",
    "DEFAULT_REGISTRY",
    "EMPTY_REGISTRY",
    "ModuleContractError",
    "ModuleDefinition",
    "ModuleRegistry",
    "NamespaceSpec",
    "PollingSpec",
    "ProfileCompiler",
    "ProfileMeta",
    "ProfileRegistry",
    "RuntimeContext",
    "StateSpec",
    "SubDeviceDiscovery",
    "SubDeviceRuntime",
    "SubDeviceTemplate",
    "build_engine_manifest",
    "compile_profile",
    "expand_channel_entities",
    "get_path",
    "match_candidates",
    "match_profile",
    "parse_path",
    "substitute",
]

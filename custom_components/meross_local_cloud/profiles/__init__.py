"""Device profile engine (D2)."""
from .compiler import (
    ProfileCompiler,
    compile_profile,
    expand_channel_entities,
)
from .constants import ENGINE_VERSION
from .match import (
    MatchContext,
    MatchResult,
    match_candidates,
    match_profile,
)
from .builtin import DEFAULT_REGISTRY
from .cover import COVER_MODULE
from .garage import GARAGE_MODULE
from .hub import HUB_MODULE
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
    "compile_profile",
    "expand_channel_entities",
    "get_path",
    "match_candidates",
    "match_profile",
    "parse_path",
    "substitute",
]

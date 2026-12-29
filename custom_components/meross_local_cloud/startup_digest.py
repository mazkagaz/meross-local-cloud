"""Startup ingestion of the System.All digest into compiled profile runtimes.

Cloud-only helper for issue #215: at startup the relay state is present in the
System.All digest but was never applied, so a switch showed ``off`` until the
next push or state change. This module locates each namespace's state inside
the digest through the vendor metadata (``Namespace.key_digest`` /
``Namespace.get_digest``) and applies it through the compiled ``StateSpec`` of
the matched profile.

It intentionally lives outside ``profiles/``: the profile engine files are
copied byte-for-byte to the broker (``tools/sync_profile_engine.py`` ``FILES``),
so the shared engine is left untouched. The helper calls the existing private
``DeviceRuntime._apply`` / ``DeviceRuntime._notify`` and reproduces only the
"main entities" loop of ``dispatch`` -- no energy, subdevices or module
runtimes are replayed at startup.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .profiles.models import StateSpec
from .profiles.paths import InvalidPath, parse_path
from .profiles.runtime import DeviceRuntime
from .vendor.merossclient.protocol.namespaces import NAMESPACES

_LOGGER = logging.getLogger(__name__)

# Scope of this fix (arbitrage Mathieu 2026-12-29, option A étendu): the real
# initial state is applied at startup for every device, for the ToggleX and
# Light namespaces. This is a *scope* decision, not a digest-key mapping: the
# lookup inside the digest always goes through the vendor metadata
# (Namespace.get_digest). Other namespaces with a vendor digest key are out of
# scope here and would require a dedicated spec and its own tests.
STARTUP_DIGEST_NAMESPACES = frozenset({
    "Appliance.Control.ToggleX",
    "Appliance.Control.Light",
})


def _document_for_spec(spec: StateSpec, value: Any) -> Optional[Dict[str, Any]]:
    """Build the root document ``spec`` expects, or None when unhandled.

    The digest value is a channel payload (``{"channel": 0, "onoff": 1}``) or a
    list of them -- never a ``{"togglex": ...}`` document. The envelope key is
    derived from the StateSpec (``select_path`` or the first ``field.path``
    segment), never from the vendor digest key: for namespaces whose digest key
    differs from the payload key (e.g. ``Appliance.GarageDoor.State``) only the
    StateSpec root is correct.
    """
    if spec.select_path:
        try:
            tokens = parse_path(spec.select_path)
        except InvalidPath:
            return None
        if not tokens or any(token.index is not None for token in tokens):
            _LOGGER.debug(
                "startup digest: unsupported select_path %r", spec.select_path)
            return None
        document: Any = value
        for token in reversed(tokens):
            document = {token.key: document}
        return document

    roots: List[Tuple[str, Optional[int], int]] = []
    for field in spec.fields.values():
        try:
            tokens = parse_path(field.path)
        except InvalidPath:
            return None
        if not tokens:
            return None
        roots.append((tokens[0].key, tokens[0].index, len(tokens)))
    if not roots:
        return None
    root_key, root_index, depth = roots[0]
    if any(key != root_key for key, _, _ in roots):
        _LOGGER.debug(
            "startup digest: divergent field roots for %s", spec.namespace)
        return None
    if depth == 1:
        # Single-segment field path: the document is the channel payload itself.
        if isinstance(value, Mapping):
            return dict(value)
        _LOGGER.debug(
            "startup digest: single-segment field with non-mapping digest "
            "for %s", spec.namespace)
        return None
    normalized = value
    if root_index is not None and isinstance(value, Mapping):
        # An indexed root path (e.g. ``togglex[0].onoff``) expects a list; a
        # single channel payload is normalized to a one-item list.
        normalized = [value]
    return {root_key: normalized}


def apply_startup_digest(runtime: DeviceRuntime, digest: Any) -> int:
    """Apply the System.All ``digest`` to one matched runtime.

    Returns the number of applied properties. Never raises: an absent or
    malformed digest leaves the runtime -- and any restored state -- untouched.
    Only namespaces present in the compiled profile, declared with a vendor
    digest key and inside ``STARTUP_DIGEST_NAMESPACES`` are considered.

    The dispatch counters (``messages``/``updates``/``ignored``) and
    ``last_touched`` are deliberately left untouched: this is an
    initialization, not a device message. Listeners are still notified so the
    state store save is scheduled and the initial values are persisted.
    """
    if not isinstance(digest, Mapping) or not digest:
        return 0
    applied = 0
    for entity in runtime.profile.entities.values():
        for spec in (entity.state, entity.movement):
            if spec is None or spec.namespace not in STARTUP_DIGEST_NAMESPACES:
                continue
            ns = NAMESPACES.get(spec.namespace)
            if ns is None or ns.key_digest is None:
                continue
            try:
                value = ns.get_digest(digest)
            except (KeyError, NotImplementedError, TypeError, AttributeError):
                continue
            if value is None or value == {} or value == []:
                continue
            document = _document_for_spec(spec, value)
            if document is None:
                continue
            changed = runtime._apply(  # noqa: SLF001 - shared engine untouched
                runtime.entities[entity.key], entity, spec, document)
            if changed:
                applied += changed
    if applied:
        runtime._notify()  # noqa: SLF001 - schedules the store save listener
    return applied

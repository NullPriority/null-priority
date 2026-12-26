"""Exact controller shuffle delegates to the canonical library intent.

Also serves as the canonical library shuffling helper owner for
``quorune.semantic_runtime``, consolidating helpers previously split across
retired helper modules (including ``_06``, ``_08``, and ``_11``) while preserving
exact deterministic RNG seeding, method-preference vs in-place fallback, and
list-identity contracts.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..library_order_model import (
    SHUFFLE_OPERATION, SHUFFLE_CAPABILITY, validate_fixed_shuffle_effect,
)
from .context import SemanticNodeError
from .intents import ShuffleLibraryIntent, IntentPlan
from .state_access import resolve_state as shared_resolve_state_87928090
from .state_access import current_turn_sequence as shared_current_turn_sequence_d6fcaa9f


@dataclass(frozen=True, slots=True)
class FixedLibraryShuffleHandler:
    operation: str = SHUFFLE_OPERATION
    handler_id: str = 'generic.shuffle-controller-library.v1'
    schema_version: int = 1
    family: str = SHUFFLE_CAPABILITY
    rule_references: tuple[str, ...] = ('401.2', '701.24a')
    capability_dependencies: tuple[str, ...] = (SHUFFLE_CAPABILITY,)

    def lower(self, effect, context):
        from ..rules.target_library_shuffle import TARGET_SHUFFLE_FIELD, validate_target_shuffle_effect
        targeted=TARGET_SHUFFLE_FIELD in effect
        try:
            player = validate_target_shuffle_effect(effect,resolved=True) if targeted else validate_fixed_shuffle_effect(effect)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if not targeted and player != context.actor:
            raise SemanticNodeError('Fixed shuffle requires its resolving controller')
        if targeted and context.query.require_known_seat(player) not in context.query.active_seats:
            return IntentPlan(self.operation, self.handler_id, (), result_shape='by_player')
        context.query.require_active_seat(player)
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(ShuffleLibraryIntent(
                actor=context.actor, player=player, reason=context.default_reason,
            ),),
        )


def _build_deterministic_rng(
    *,
    material: str | None = None,
    seed_str: str | None = None,
) -> random.Random:
    if material is not None:
        digest = hashlib.sha256(material.encode("utf-8")).digest()
        return random.Random(int.from_bytes(digest[:8], "big"))
    return random.Random(seed_str or "")


def _select_rng(sink: Any, state: Any, rng_order: str) -> Any:
    if rng_order == "sink":
        return getattr(sink, "rng", None)
    if rng_order == "state":
        return getattr(state, "rng", None)
    if rng_order == "sink_then_engine":
        rng = getattr(sink, "rng", None)
        if rng is None:
            engine = getattr(sink, "engine", None)
            rng = getattr(engine, "rng", None) if engine is not None else None
        return rng
    return getattr(sink, "rng", None) or getattr(state, "rng", None)


def _rng_has_shuffle(
    rng: Any,
    *,
    require_random_instance: bool = False,
    check_shuffle_callable: bool = False,
) -> bool:
    if require_random_instance:
        return isinstance(rng, random.Random)
    if rng is None:
        return False
    if check_shuffle_callable:
        return callable(getattr(rng, "shuffle", None))
    return hasattr(rng, "shuffle")


def deterministic_shuffle(
    items: list[str],
    *,
    material: str | None = None,
    seed_str: str | None = None,
) -> list[str]:
    """Return a deterministically shuffled copy of ``items``."""
    if len(items) <= 1:
        return list(items)
    rng = _build_deterministic_rng(material=material, seed_str=seed_str)
    out = list(items)
    rng.shuffle(out)
    return out


def deterministic_shuffle_in_place(
    items: list[str],
    *,
    material: str | None = None,
    seed_str: str | None = None,
) -> None:
    """Deterministically shuffle ``items`` in place."""
    if len(items) <= 1:
        return
    rng = _build_deterministic_rng(material=material, seed_str=seed_str)
    rng.shuffle(items)


def shuffle_player_library(sink: Any, seat: str) -> None:
    """Shuffle ``seat``'s library via ``sink.shuffle_library`` or in-place RNG fallback."""
    if hasattr(sink, "shuffle_library"):
        try:
            sink.shuffle_library(seat)
            return
        except Exception:
            pass
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    lib = zones.get("library")
    if not isinstance(lib, list) or len(lib) <= 1:
        return
    rng = _select_rng(sink, state, "sink_then_state")
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        seed = getattr(state, "seed", None)
        if seed is None:
            seed = shared_current_turn_sequence_d6fcaa9f(state)
        random.Random(seed).shuffle(lib)


def shuffle_library_with_method(
    sink: Any,
    player_id: str,
    reason: str,
    *,
    seed_fn: Callable[[Any, Any, list[Any]], Any],
    rng_source: str = "both",
    skip_if_len_le_one: bool = False,
    resolve_state: bool = True,
) -> bool:
    """Shuffle ``player_id``'s library via ``sink.shuffle_library`` or RNG fallback."""
    shuffle = getattr(sink, "shuffle_library", None)
    if callable(shuffle):
        shuffle(player_id, reason=reason)
        return True
    state = shared_resolve_state_87928090(sink) if resolve_state else sink.state
    player = state.players.get(player_id)
    if player is None:
        return False
    lib = list(player.zones.get("library", ()))
    if skip_if_len_le_one and len(lib) <= 1:
        return True
    rng = _select_rng(sink, state, rng_source)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        random.Random(seed_fn(sink, state, lib)).shuffle(lib)
    player.zones["library"] = lib
    return True


def shuffle_library_in_place(
    sink: Any,
    seat: str,
    *,
    seed_fn: Callable[[Any, list[Any]], Any],
    pstate_override: Any = None,
    skip_if_len_le_one: bool = False,
    try_engine_or_sink_method: bool = False,
    rng_order: str = "sink_then_state",
) -> bool:
    """Shuffle ``seat``'s library list in place, preserving RNG lookup order and list identity."""
    state = shared_resolve_state_87928090(sink)
    pstate = pstate_override if pstate_override is not None else (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return False
    library = zones.get("library")
    if not isinstance(library, list):
        return False
    if skip_if_len_le_one and len(library) <= 1:
        return True
    if try_engine_or_sink_method:
        engine = getattr(sink, "engine", None)
        shuffle_fn = (
            getattr(engine, "shuffle_library", None)
            if engine is not None
            else getattr(sink, "shuffle_library", None)
        )
        if callable(shuffle_fn):
            try:
                shuffle_fn(seat)
                return True
            except Exception:
                pass
    rng = _select_rng(sink, state, rng_order)
    if rng is not None and callable(getattr(rng, "shuffle", None)):
        rng.shuffle(library)
        return True
    random.Random(seed_fn(state, library)).shuffle(library)
    return True


def _shuffle_library_core(
    sink: Any,
    seat: str,
    *,
    seed_fn: Callable[[Any, Any, list[Any]], Any],
    rng_source: str = "both",
    require_random_instance: bool = False,
    check_shuffle_callable: bool = False,
    try_sink_method_first: bool = False,
    sink_method_fallback: bool = False,
    zones_mapping_check: bool = False,
    check_zones_dict: bool = False,
    ensure_zone_list_fn: Callable[[Any, str], list[Any]] | None = None,
) -> tuple[bool, int]:
    if try_sink_method_first and hasattr(sink, "shuffle_library") and callable(sink.shuffle_library):
        try:
            sink.shuffle_library(seat)
            return True, 0
        except Exception:
            pass

    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False, 0
    if ensure_zone_list_fn is not None:
        lib = ensure_zone_list_fn(pstate, "library")
    else:
        zones = getattr(pstate, "zones", None)
        if zones_mapping_check and not isinstance(zones, Mapping):
            return False, 0
        if check_zones_dict and not isinstance(zones, dict):
            return False, 0
        if not zones_mapping_check and not check_zones_dict:
            zones = zones or {}
        lib = zones.get("library")
        if not isinstance(lib, list):
            return False, 0
    if len(lib) <= 1:
        return True, len(lib)

    rng = _select_rng(sink, state, rng_source)
    has_rng = _rng_has_shuffle(
        rng,
        require_random_instance=require_random_instance,
        check_shuffle_callable=check_shuffle_callable,
    )
    if has_rng:
        rng.shuffle(lib)
    elif sink_method_fallback and hasattr(sink, "shuffle_library") and callable(getattr(sink, "shuffle_library")):
        sink.shuffle_library(seat)
    else:
        random.Random(seed_fn(sink, state, lib)).shuffle(lib)
    return True, len(lib)


def shuffle_library(
    sink: Any,
    seat: str,
    *,
    seed_fn: Callable[[Any, Any, list[Any]], Any],
    rng_source: str = "both",
    require_random_instance: bool = False,
    check_shuffle_callable: bool = False,
    try_sink_method_first: bool = False,
    sink_method_fallback: bool = False,
    zones_mapping_check: bool = False,
    check_zones_dict: bool = False,
    ensure_zone_list_fn: Callable[[Any, str], list[Any]] | None = None,
) -> bool:
    """Shuffle ``seat``'s library in place and return whether a library was present."""
    ok, _length = _shuffle_library_core(
        sink,
        seat,
        seed_fn=seed_fn,
        rng_source=rng_source,
        require_random_instance=require_random_instance,
        check_shuffle_callable=check_shuffle_callable,
        try_sink_method_first=try_sink_method_first,
        sink_method_fallback=sink_method_fallback,
        zones_mapping_check=zones_mapping_check,
        check_zones_dict=check_zones_dict,
        ensure_zone_list_fn=ensure_zone_list_fn,
    )
    return ok


def shuffle_library_count(
    sink: Any,
    seat: str,
    *,
    seed_fn: Callable[[Any, Any, list[Any]], Any],
    rng_source: str = "both",
) -> int:
    """Shuffle ``seat``'s library dict zone in place and return its length (0 if missing)."""
    ok, length = _shuffle_library_core(
        sink,
        seat,
        seed_fn=seed_fn,
        rng_source=rng_source,
        check_zones_dict=True,
    )
    return length if ok else 0


__all__ = [
    "FixedLibraryShuffleHandler",
    "deterministic_shuffle",
    "deterministic_shuffle_in_place",
    "shuffle_library",
    "shuffle_library_count",
    "shuffle_library_in_place",
    "shuffle_library_with_method",
    "shuffle_player_library",
]

from __future__ import annotations

"""Closed next-cast counter protection using the existing counter owner."""

from collections import Counter
from collections.abc import Mapping
from enum import StrEnum

from ..replacement.immutable import thaw_value
from ..resolution_mana_model import (
    MANA_COLORS, RESOLUTION_MANA_CHOICE_CAPABILITY, ResolutionManaChoiceSpec,
)


NEXT_CAST_PROTECTION_OPERATION = "next_spell_uncounterable"
NEXT_CAST_PROTECTION_CAPABILITY = "stack.counter.prohibition.next_cast"
NEXT_CAST_PROTECTION_MECHANIC = "next-cast-counter-protection"
NEXT_CAST_PROTECTION_RULES = ("101.2", "514.2", "601.2a", "608.2b", "608.2c", "611.2a", "611.2f", "701.6a")
NEXT_CAST_PROTECTION_WINDOW = "next_cast_counter_protection"
_ANNOUNCED_PROTECTION_FIELD = "announced_counter_protection"


class NextCastProtectionScope(StrEnum):
    ANY = "any"
    CREATURE = "creature"
    INSTANT_OR_SORCERY = "instant_or_sorcery"

    def matches(self, types: set[str]) -> bool:
        if self is NextCastProtectionScope.ANY:
            return True
        if self is NextCastProtectionScope.CREATURE:
            return "creature" in types
        return bool(types.intersection({"instant", "sorcery"}))


def is_versioned_next_cast_protection(value):
    return (value.get("op") == NEXT_CAST_PROTECTION_OPERATION
            and ("schema_version" in value or "scope" in value))


def next_cast_protection_effect_scope(effect, *, actor="$controller") -> NextCastProtectionScope:
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "schema_version", "player", "scope"}
            or effect["op"] != NEXT_CAST_PROTECTION_OPERATION or type(effect["schema_version"]) is not int
            or effect["schema_version"] != 1 or effect["player"] != actor
            or type(effect["scope"]) is not str):
        raise ValueError("Next-cast protection requires a closed controller result")
    return NextCastProtectionScope(effect["scope"])


def next_cast_protection_payload_dependencies(effect):
    if uses_turn_creature_cast_protection(effect):
        validate_turn_creature_cast_protection(effect)
        return (TURN_CREATURE_CAST_PROTECTION_CAPABILITY,)
    next_cast_protection_effect_scope(effect)
    return (NEXT_CAST_PROTECTION_CAPABILITY,)


def next_cast_protection_node_capabilities(*, effects, target_schema, mechanic_ids, **_unused):
    if target_schema is not None or len(effects) != 1 or NEXT_CAST_PROTECTION_MECHANIC not in mechanic_ids:
        return ()
    try:
        next_cast_protection_effect_scope(effects[0])
    except (TypeError, ValueError):
        return ()
    return (NEXT_CAST_PROTECTION_CAPABILITY,)


def is_closed_next_cast_protection_program(program):
    required = next_cast_protection_node_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage)
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _active_scopes(stats, turn_sequence) -> tuple[NextCastProtectionScope, ...]:
    if NEXT_CAST_PROTECTION_WINDOW not in stats:
        return ()
    value = stats[NEXT_CAST_PROTECTION_WINDOW]
    if (not isinstance(value, Mapping) or set(value) != {"schema_version", "turn_sequence", "scopes"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or type(value["turn_sequence"]) is not int or not 0 <= value["turn_sequence"] <= turn_sequence):
        raise ValueError("Next-cast protection window is malformed")
    scopes = value["scopes"]
    if (not isinstance(scopes, (list, tuple)) or not scopes or any(type(scope) is not str for scope in scopes)
            or tuple(scopes) != tuple(sorted(scopes))):
        raise ValueError("Next-cast protection scopes must be ordered")
    decoded = tuple(NextCastProtectionScope(scope) for scope in scopes)
    return decoded if value["turn_sequence"] == turn_sequence else ()


def _store_scopes(stats, turn_sequence, scopes):
    if scopes:
        stats[NEXT_CAST_PROTECTION_WINDOW] = {"schema_version": 1, "turn_sequence": turn_sequence,
            "scopes": sorted(scope.value for scope in scopes)}
    else:
        expire_next_cast_protection(stats)


def grant_next_cast_protection(stats, turn_sequence, scope: NextCastProtectionScope):
    _store_scopes(stats, turn_sequence, (*_active_scopes(stats, turn_sequence), scope))


def expire_next_cast_protection(stats):
    stats.pop(NEXT_CAST_PROTECTION_WINDOW, None)


def reserve_next_cast_protection(host, proposal) -> tuple[NextCastProtectionScope, ...]:
    active = _active_scopes(host.state.players[proposal.seat].stats, host.state.turn_sequence)
    if not active:
        return ()
    types, _, _ = host._type_parts(proposal.type_line)
    return tuple(scope for scope in active if scope.matches(types))


def commit_next_cast_protection(stats, turn_sequence, reserved):
    if not reserved:
        return
    active = _active_scopes(stats, turn_sequence)
    if Counter(reserved) - Counter(active):
        raise ValueError("A reserved counter protection changed before cast completion")
    remaining = list(active)
    for scope in reserved:
        remaining.remove(scope)
    _store_scopes(stats, turn_sequence, remaining)


def announced_protection_context(reserved):
    return {_ANNOUNCED_PROTECTION_FIELD: 1} if reserved else {}


def announced_cast_is_protected(item) -> bool:
    if item.kind != "spell" or _ANNOUNCED_PROTECTION_FIELD not in item.context:
        return False
    version = item.context[_ANNOUNCED_PROTECTION_FIELD]
    if type(version) is not int or version != 1:
        raise ValueError("Announced counter protection is malformed")
    return True


TURN_CREATURE_CAST_PROTECTION_CAPABILITY = "stack.counter.prohibition.turn_creature_cast"
TURN_CREATURE_CAST_PROTECTION_TEMPLATE = "loyalty-mana-turn-creature-cast-protection-v1"
TURN_CREATURE_CAST_PROTECTION_WINDOW = "turn_creature_cast_protection"
_CURRENT_TURN_CREATURE_SCOPE = "creature_cast_this_turn"


def turn_creature_cast_protection_effect(player="$controller"):
    return {
        "op": NEXT_CAST_PROTECTION_OPERATION, "schema_version": 2, "player": player, "scope": _CURRENT_TURN_CREATURE_SCOPE,
    }


def uses_turn_creature_cast_protection(effect):
    """Recognize malformed versions and fields before the legacy operation handles them."""
    return (
        isinstance(effect, Mapping)
        and effect.get("op") == NEXT_CAST_PROTECTION_OPERATION
        and (effect.get("schema_version") == 2 or effect.get("scope") == _CURRENT_TURN_CREATURE_SCOPE)
    )


def validate_turn_creature_cast_protection(effect, *, actor="$controller"):
    if (not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int
            or effect != turn_creature_cast_protection_effect(actor)):
        raise ValueError("Turn creature cast protection requires its exact controller result")


def turn_creature_cast_protection_effects(colors):
    mana = ResolutionManaChoiceSpec("one_color", 1, colors).effect()
    return mana, turn_creature_cast_protection_effect()


def turn_creature_cast_protection_result_capabilities(effects, target_schema):
    if len(effects) != 2 or target_schema is not None:
        return ()
    mana, protection = effects
    try:
        spec = ResolutionManaChoiceSpec.from_effect(mana)
        validate_turn_creature_cast_protection(protection)
    except (TypeError, ValueError):
        return ()
    if spec.colors == MANA_COLORS or thaw_value(mana) != spec.effect():
        return ()
    return TURN_CREATURE_CAST_PROTECTION_CAPABILITY, RESOLUTION_MANA_CHOICE_CAPABILITY


def grant_turn_creature_cast_protection(host, effect, *, actor):
    from ..continuous_effect_state import ResolutionEffectSource
    from .loyalty_spell_results import loyalty_spell_result_runtime_dependencies

    validate_turn_creature_cast_protection(
        {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}},
        actor=actor,
    )
    source = ResolutionEffectSource.from_effect(effect)
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    history = host.state.turn_history
    if (
        item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
        or item.controller != actor or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
        or getattr(history, "schema_version", None) != 1
        or history.turn_sequence != host.state.turn_sequence
    ):
        raise ValueError("Turn creature cast protection requires its resolving ability and current cast history")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise ValueError("Turn creature cast protection requires its registered ability")
    required = loyalty_spell_result_runtime_dependencies(program)
    if TURN_CREATURE_CAST_PROTECTION_CAPABILITY not in required or not set(required) <= set(program.capability_dependencies):
        raise ValueError("Turn creature cast protection requires the complete loyalty result")
    stats = host.state.players[actor].stats
    stats[TURN_CREATURE_CAST_PROTECTION_WINDOW] = {"schema_version": 1, "turn_sequence": host.state.turn_sequence}


def has_turn_creature_cast_protection(stats, turn_sequence):
    if TURN_CREATURE_CAST_PROTECTION_WINDOW not in stats:
        return False
    window = stats[TURN_CREATURE_CAST_PROTECTION_WINDOW]
    if (
        not isinstance(window, Mapping) or set(window) != {"schema_version", "turn_sequence"}
        or type(window["schema_version"]) is not int or window["schema_version"] != 1
        or type(window["turn_sequence"]) is not int or not 0 <= window["turn_sequence"] <= turn_sequence
    ):
        raise ValueError("Turn creature cast protection window is malformed")
    return window["turn_sequence"] == turn_sequence

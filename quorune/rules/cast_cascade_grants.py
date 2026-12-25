from __future__ import annotations

"""Turn-bound effects that attach Cascade at spell announcement."""

from collections import Counter
from collections.abc import Mapping
from enum import StrEnum

from .rdup_5_common import single_effect_node_capabilities
from .scope_store_common import decode_enum_scopes, load_turn_scopes, store_turn_scopes


CAST_CASCADE_OPERATION = "grant_cast_cascade"
CAST_CASCADE_CAPABILITY = "casting.ability.temporary_cascade_grant"
CAST_CASCADE_MECHANIC = "temporary-cast-cascade-grant"
CAST_CASCADE_RULES = ("514.2", "601.2a", "601.2i", "611.2a", "611.2f", "702.85a", "702.85c", "733")
CAST_CASCADE_WINDOW = "cast_cascade_grants"
_CAST_CASCADE_BINDING = "announced_cascade_grants"


class CastCascadeScope(StrEnum):
    CREATURE = "creature"
    NONCREATURE = "noncreature"
    INSTANT = "instant"
    SORCERY = "sorcery"
    HAND = "hand_this_turn"
    ANNOUNCED = "static_as_cast"

    def matches(self, origin: str, types: set[str]) -> bool:
        if self is CastCascadeScope.HAND:
            return origin == "hand"
        if self is CastCascadeScope.NONCREATURE:
            return "creature" not in types
        return self.value in types


_EFFECT_SCOPES = (
    (CastCascadeScope.CREATURE,),
    (CastCascadeScope.NONCREATURE,),
    (CastCascadeScope.INSTANT, CastCascadeScope.SORCERY),
    (CastCascadeScope.HAND,),
)


def _decode_scopes(raw) -> tuple[CastCascadeScope, ...]:
    scopes = decode_enum_scopes(raw, CastCascadeScope, error_message="Cast Cascade grants require closed spell scopes")
    if CastCascadeScope.ANNOUNCED in scopes:
        raise ValueError("Static Cascade cannot be stored as a player window")
    return scopes


def cast_cascade_effect_scopes(effect, *, actor="$controller") -> tuple[CastCascadeScope, ...]:
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "schema_version", "player", "scopes"}
            or effect["op"] != CAST_CASCADE_OPERATION or type(effect["schema_version"]) is not int
            or effect["schema_version"] != 1 or effect["player"] != actor):
        raise ValueError("Temporary Cascade requires a closed controller result")
    scopes = _decode_scopes(effect["scopes"])
    if scopes not in _EFFECT_SCOPES:
        raise ValueError("Unsupported temporary Cascade scope combination")
    return scopes


def cast_cascade_payload_dependencies(effect):
    cast_cascade_effect_scopes(effect)
    return (CAST_CASCADE_CAPABILITY, "trigger.keyword.cascade")


def cast_cascade_node_capabilities(*, effects, target_schema, mechanic_ids, **_unused):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=CAST_CASCADE_MECHANIC, payload_dependencies_fn=cast_cascade_payload_dependencies,
    )


def is_closed_cast_cascade_program(program):
    required = cast_cascade_node_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage)
    return bool(required) and set(required) <= set(program.capability_dependencies)


def grant_cast_cascade(stats, turn_sequence, scopes):
    active = load_turn_scopes(stats, turn_sequence, field=CAST_CASCADE_WINDOW,
                              window_error="Temporary Cascade window is malformed", decode_scopes=_decode_scopes)
    store_turn_scopes(stats, turn_sequence, (*active, *scopes), field=CAST_CASCADE_WINDOW)


def expire_cast_cascade_grants(stats):
    stats.pop(CAST_CASCADE_WINDOW, None)


def reserve_cast_cascade_grants(host, proposal) -> tuple[CastCascadeScope, ...]:
    """Read matching instances before payment, keeping the player window intact."""
    active = load_turn_scopes(host.state.players[proposal.seat].stats, host.state.turn_sequence,
                              field=CAST_CASCADE_WINDOW, window_error="Temporary Cascade window is malformed",
                              decode_scopes=_decode_scopes)
    from ..semantic_runtime.battlefield_cascade_grants import announcement_grant_count

    static = (CastCascadeScope.ANNOUNCED,) * announcement_grant_count(host, proposal)
    if not active:
        return static
    # The selected cast option can announce a different type, as with Bestow.
    types, _, _ = host._type_parts(proposal.type_line)
    return static + tuple(scope for scope in active if scope.matches(proposal.origin, types))


def commit_cast_cascade_grants(stats, turn_sequence, reserved):
    reserved = tuple(scope for scope in reserved if scope is not CastCascadeScope.ANNOUNCED)
    if not reserved:
        return
    active = load_turn_scopes(stats, turn_sequence, field=CAST_CASCADE_WINDOW,
                              window_error="Temporary Cascade window is malformed", decode_scopes=_decode_scopes)
    if Counter(reserved) - Counter(active):
        raise ValueError("A reserved Cascade grant changed before cast completion")
    remaining = list(active)
    for scope in reserved:
        if scope is not CastCascadeScope.HAND:
            remaining.remove(scope)
    store_turn_scopes(stats, turn_sequence, remaining, field=CAST_CASCADE_WINDOW)


def announced_cascade_context(reserved):
    return {_CAST_CASCADE_BINDING: {"schema_version": 1, "instances": len(reserved)}} if reserved else {}


def announced_cascade_instances(context) -> int:
    if _CAST_CASCADE_BINDING not in context:
        return 0
    value = context[_CAST_CASCADE_BINDING]
    if (not isinstance(value, Mapping) or set(value) != {"schema_version", "instances"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or type(value["instances"]) is not int or value["instances"] < 1):
        raise ValueError("Announced Cascade grant binding is malformed")
    return value["instances"]

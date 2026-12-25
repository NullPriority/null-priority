from __future__ import annotations

"""Controller-bound instant timing for temporary spell and creature-card play."""

from collections.abc import Mapping
from enum import StrEnum

from ..cast_timing import CastTimingPermission, type_line_has_card_type
from ..maximum_hand_size import collect_game_rule_effects
from ..temporary_cast_rule_model import ResolvedNextTurnSorceryTiming
from ..errors import GameRuleError
from .rdup_5_common import single_effect_node_capabilities
from .scope_store_common import decode_enum_scopes, load_turn_scopes, store_turn_scopes


TEMPORARY_CAST_TIMING_OPERATION = "grant_cast_permission"
TEMPORARY_CAST_TIMING_FIELD = "temporary_cast_timing"
TEMPORARY_CAST_TIMING_CAPABILITY = "timing.cast.temporary_controller_permission"
NEXT_CREATURE_CARD_TIMING_CAPABILITY = "timing.play.next_creature_card"
NEXT_TURN_SORCERY_TIMING_CAPABILITY = "timing.cast.sorcery_until_controller_next_turn"
NEXT_TURN_SORCERY_TIMING_VERSION = 2
TEMPORARY_CAST_TIMING_MECHANIC = "temporary-controller-cast-timing"


class TemporaryCastTimingScope(StrEnum):
    SPELLS = "spells"
    CREATURE_SPELLS = "creature_spells"
    SORCERY_SPELLS = "sorcery_spells"
    NEXT_SORCERY = "next_sorcery"
    NEXT_CREATURE_CARD = "next_creature_card"

    def matches(self, type_line: str, *, physical_card: bool = True) -> bool:
        if self is self.NEXT_CREATURE_CARD:
            return physical_card and type_line_has_card_type(type_line, "creature")
        if type_line_has_card_type(type_line, "land"):
            return False
        if self is self.SPELLS:
            return True
        card_type = "creature" if self is self.CREATURE_SPELLS else "sorcery"
        return type_line_has_card_type(type_line, card_type)


def temporary_cast_timing_effect_scope(effect, *, actor="$controller") -> TemporaryCastTimingScope:
    if (not isinstance(effect, Mapping)
            or set(effect) != {"op", "schema_version", "player", TEMPORARY_CAST_TIMING_FIELD}
            or effect["op"] != TEMPORARY_CAST_TIMING_OPERATION
            or type(effect["schema_version"]) is not int
            or effect["schema_version"] not in {1, NEXT_TURN_SORCERY_TIMING_VERSION}
            or effect["player"] != actor or type(effect[TEMPORARY_CAST_TIMING_FIELD]) is not str):
        raise ValueError("Temporary cast timing requires a closed controller result")
    scope = TemporaryCastTimingScope(effect[TEMPORARY_CAST_TIMING_FIELD])
    if effect["schema_version"] == NEXT_TURN_SORCERY_TIMING_VERSION and scope is not TemporaryCastTimingScope.SORCERY_SPELLS:
        raise ValueError("Next-turn flash timing requires the exact sorcery-only scope")
    return scope


def temporary_cast_timing_payload_dependencies(effect):
    scope = temporary_cast_timing_effect_scope(effect)
    if effect["schema_version"] == NEXT_TURN_SORCERY_TIMING_VERSION:
        from ..next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY

        return (TEMPORARY_CAST_TIMING_CAPABILITY, NEXT_TURN_EFFECT_CAPABILITY, NEXT_TURN_SORCERY_TIMING_CAPABILITY)
    if scope is TemporaryCastTimingScope.NEXT_CREATURE_CARD:
        return (TEMPORARY_CAST_TIMING_CAPABILITY, NEXT_CREATURE_CARD_TIMING_CAPABILITY)
    return (TEMPORARY_CAST_TIMING_CAPABILITY,)


def temporary_cast_timing_node_capabilities(*, effects, target_schema, mechanic_ids, **_unused):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=TEMPORARY_CAST_TIMING_MECHANIC,
        payload_dependencies_fn=temporary_cast_timing_payload_dependencies,
    )


def is_closed_temporary_cast_timing_program(program):
    required = temporary_cast_timing_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _decode_timing_scopes(raw) -> tuple[TemporaryCastTimingScope, ...]:
    return decode_enum_scopes(raw, TemporaryCastTimingScope,
                              error_message="Temporary cast timing scopes must be canonical",
                              require_sorted=True, require_unique=True)


def has_next_creature_card_timing(stats, turn_sequence) -> bool:
    return TemporaryCastTimingScope.NEXT_CREATURE_CARD in load_turn_scopes(
        stats, turn_sequence, field=TEMPORARY_CAST_TIMING_FIELD,
        window_error="Temporary cast timing window is malformed", decode_scopes=_decode_timing_scopes,
    )


def expire_temporary_cast_timing(stats):
    stats.pop(TEMPORARY_CAST_TIMING_FIELD, None)


def _grant_next_turn_sorcery_timing(host, effect, actor):
    from ..continuous_effect_state import commit_continuous_effect, resolution_effect_source

    source = resolution_effect_source(host, effect)
    timing = ResolvedNextTurnSorceryTiming(
        host._next_ref("CT"), source.object_id or source.stack_ref, host._next_zone_timestamp(), actor,
    )
    commit_continuous_effect(host.state, timing)


def apply_temporary_cast_timing(host, effect, *, actor, reason):
    if actor not in host.active_seats:
        raise GameRuleError("Temporary cast timing requires the active ability controller")
    stats = host.state.players[actor].stats
    turn_sequence = host.state.turn_sequence
    try:
        scope = temporary_cast_timing_effect_scope(
            {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}, actor=actor,
        )
        if effect["schema_version"] == NEXT_TURN_SORCERY_TIMING_VERSION:
            _grant_next_turn_sorcery_timing(host, effect, actor)
        else:
            active = load_turn_scopes(stats, turn_sequence, field=TEMPORARY_CAST_TIMING_FIELD,
                                      window_error="Temporary cast timing window is malformed",
                                      decode_scopes=_decode_timing_scopes)
            store_turn_scopes(stats, turn_sequence, (*active, scope), field=TEMPORARY_CAST_TIMING_FIELD,
                              deduplicate=True)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(actor, "permission.temporary_cast_timing", f"{actor} gains a temporary casting timing permission.",
              {"player": actor, "scope": scope.value, "reason": reason}, importance=1, changed_players=[actor])
    return True


def temporary_cast_timing_permissions(host, actor, card, *, face=None) -> tuple[CastTimingPermission, ...]:
    scopes = load_turn_scopes(host.state.players[actor].stats, host.state.turn_sequence,
                              field=TEMPORARY_CAST_TIMING_FIELD,
                              window_error="Temporary cast timing window is malformed",
                              decode_scopes=_decode_timing_scopes)
    if any(
        entry.kind == "next_turn_sorcery_timing" and entry.spec.controller == actor
        for entry in collect_game_rule_effects(getattr(host.state, "continuous_effects", None) or ())
    ):
        scopes += (TemporaryCastTimingScope.SORCERY_SPELLS,)
    if not scopes:
        return ()
    data = face if face is not None else host._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    if any(scope.matches(type_line, physical_card=card.object_kind == "card") for scope in scopes):
        return (CastTimingPermission(),)
    return ()


def consume_temporary_play_timing(stats, turn_sequence, *, type_line, object_kind):
    scopes = load_turn_scopes(stats, turn_sequence, field=TEMPORARY_CAST_TIMING_FIELD,
                              window_error="Temporary cast timing window is malformed",
                              decode_scopes=_decode_timing_scopes)
    one_shot = {TemporaryCastTimingScope.NEXT_SORCERY, TemporaryCastTimingScope.NEXT_CREATURE_CARD}
    remaining = tuple(scope for scope in scopes if not (
        scope in one_shot and scope.matches(type_line, physical_card=object_kind == "card")
    ))
    if remaining != scopes:
        store_turn_scopes(stats, turn_sequence, remaining, field=TEMPORARY_CAST_TIMING_FIELD, deduplicate=True)

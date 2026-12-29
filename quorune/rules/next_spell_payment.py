from __future__ import annotations
from .rdup_5_common import is_closed_node_capabilities_program

"""Temporary player-rule shapes and the next spell payment window."""

from dataclasses import dataclass
from typing import Any, Mapping
from ..casting_payment_keywords import PAYMENT_GRANT_SCOPE_FIELD
from .rdup_5_common import single_effect_node_capabilities
from .spell_closure_common import is_unconditional_direct_spell_program
from ..target_source import (
    TURN_SPELL_SOURCE_COLOR_PROTECTION_CAPABILITY, TURN_SPELL_SOURCE_COLOR_PROTECTION_MECHANIC,
    TURN_SPELL_SOURCE_COLOR_PROTECTION_OPERATION, TURN_SPELL_SOURCE_COLOR_PROTECTION_WINDOW,
    turn_spell_source_color_grant,
)
from ..turn_creature_target_prohibition_model import (
    TURN_CREATURE_TARGET_PROHIBITION_CAPABILITY, TURN_CREATURE_TARGET_PROHIBITION_MECHANIC,
    TURN_CREATURE_TARGET_PROHIBITION_WINDOW,
)
from ..qualified_hexproof import (
    QUALIFIED_HEXPROOF_CAPABILITY, TURN_COLOR_SPELL_PROTECTION_CAPABILITY, TURN_COLOR_SPELL_PROTECTION_MECHANIC,
    turn_color_spell_protection_colors, uses_turn_color_spell_protection,
)


NEXT_SPELL_PAYMENT_OPERATION = "grant_next_spell_payment"
NEXT_SPELL_PAYMENT_CAPABILITY = "casting.payment.next_spell_grant"
NEXT_SPELL_PAYMENT_MECHANIC = "fixed-next-spell-payment-grant"
NEXT_SPELL_PAYMENT_FIELD = "next_spell_payment"
_LEGACY_IMPROVISE_FIELD = "next_spell_improvise"
_KINDS = frozenset({"convoke", "improvise"})


def next_spell_payment_kind(effect: Mapping[str, Any], *, actor: str = "$controller") -> str:
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "schema_version", "player", "kind"}
            or effect["op"] != NEXT_SPELL_PAYMENT_OPERATION
            or type(effect["schema_version"]) is not int or effect["schema_version"] != 1
            or effect["player"] != actor or type(effect["kind"]) is not str or effect["kind"] not in _KINDS):
        raise ValueError("Next spell payment requires a closed controller result")
    return effect["kind"]


def next_spell_payment_payload_dependencies(effect: Mapping[str, Any]) -> tuple[str, ...]:
    kind = next_spell_payment_kind(effect)
    return NEXT_SPELL_PAYMENT_CAPABILITY, f"casting.payment.{kind}"


def next_spell_payment_node_capabilities(*, effects, target_schema, mechanic_ids, **_kwargs):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=NEXT_SPELL_PAYMENT_MECHANIC,
        payload_dependencies_fn=next_spell_payment_payload_dependencies,
    )


def is_closed_next_spell_payment_program(program):
    return is_closed_node_capabilities_program(next_spell_payment_node_capabilities, program)


def _turn_color_spell_protection_pair(effects, target_schema):
    from ..public_history_query_model import OPPONENT_CAST_COLOR_DRAW, SPELL_COLOR_HISTORY_FIELD

    if target_schema is not None or len(effects) != 2:
        return ()
    draw, protection = effects
    try:
        colors = turn_color_spell_protection_colors(protection, player="$controller")
    except (TypeError, ValueError):
        return ()
    if (not isinstance(draw, Mapping) or set(draw) != {"op", "player", "colors", SPELL_COLOR_HISTORY_FIELD}
            or draw.get("op") != OPPONENT_CAST_COLOR_DRAW or draw.get("player") != "$controller"
            or type(draw.get(SPELL_COLOR_HISTORY_FIELD)) is not int or draw[SPELL_COLOR_HISTORY_FIELD] != 1
            or not isinstance(draw.get("colors"), (tuple, list)) or tuple(draw["colors"]) != colors):
        return ()
    return (TURN_COLOR_SPELL_PROTECTION_CAPABILITY, QUALIFIED_HEXPROOF_CAPABILITY, "zone.draw.library_to_hand")


def turn_color_spell_protection_node_capabilities(*, effects, target_schema, mechanic_ids):
    if TURN_COLOR_SPELL_PROTECTION_MECHANIC not in mechanic_ids:
        return ()
    return _turn_color_spell_protection_pair(effects, target_schema)


def turn_color_spell_protection_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from ..public_history_query_model import uses_sealed_opponent_cast_colors

    if not any(uses_turn_color_spell_protection(effect) or uses_sealed_opponent_cast_colors(effect)
               for effect in nested_effects((program.effects, program.handlers))):
        return ()
    result = _turn_color_spell_protection_pair(program.effects, program.target_schema)
    if (not result or not is_unconditional_direct_spell_program(program, check_cost_schema=False)):
        raise ValueError("Turn-long color protection requires its ordered unconditional spell body")
    return result


def is_closed_turn_color_spell_protection_program(program):
    if TURN_COLOR_SPELL_PROTECTION_MECHANIC not in program.coverage:
        return False
    try:
        needed = turn_color_spell_protection_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(needed) and set(needed).issubset(program.capability_dependencies)


def turn_spell_source_color_protection_node_capabilities(*, effects, target_schema, mechanic_ids):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=TURN_SPELL_SOURCE_COLOR_PROTECTION_MECHANIC,
        payload_dependencies_fn=turn_spell_source_color_grant,
        capabilities=(TURN_SPELL_SOURCE_COLOR_PROTECTION_CAPABILITY,),
    )


def turn_spell_source_color_protection_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if not any(effect.get("op") == TURN_SPELL_SOURCE_COLOR_PROTECTION_OPERATION
               for effect in nested_effects((program.effects, program.handlers, program.target_schema))):
        return ()
    required = turn_spell_source_color_protection_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=(TURN_SPELL_SOURCE_COLOR_PROTECTION_MECHANIC,),
    )
    if (not required or not is_unconditional_direct_spell_program(program, check_cost_schema=False)):
        raise ValueError("Turn-long spell-source protection requires the complete non-targeted spell result")
    return required


def is_closed_turn_spell_source_color_protection_program(program):
    if TURN_SPELL_SOURCE_COLOR_PROTECTION_MECHANIC not in program.coverage:
        return False
    try:
        required = turn_spell_source_color_protection_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


_TEMP_PLAYER_RULE_RESOLVERS = None


def _load_temp_player_rule_resolvers():
    global _TEMP_PLAYER_RULE_RESOLVERS
    if _TEMP_PLAYER_RULE_RESOLVERS is not None:
        return _TEMP_PLAYER_RULE_RESOLVERS
    from .cast_cascade_grants import cast_cascade_node_capabilities
    from .next_cast_counter_protection import next_cast_protection_node_capabilities
    from .temporary_cast_restrictions import temporary_cast_node_capabilities
    from ..draw_redirect_model import temporary_draw_redirect_node_capabilities
    from .next_draw_replacement_shapes import next_draw_replacement_node_capabilities
    from .event_spell_copy import (
        next_cast_copy_node_capabilities,
        same_turn_cast_counter_node_capabilities,
        same_turn_cast_keyword_node_capabilities,
    )
    from .temporary_cast_timing import temporary_cast_timing_node_capabilities
    from .land_play_permissions import turn_land_plays_node_capabilities
    from .library_top_turn_life_play import library_top_life_play_turn_node_capabilities
    from .all_player_turn_rules import all_player_turn_rule_node_capabilities
    from .turn_creature_target_prohibition import turn_creature_target_prohibition_node_capabilities

    _TEMP_PLAYER_RULE_RESOLVERS = (
        cast_cascade_node_capabilities,
        next_cast_protection_node_capabilities,
        temporary_cast_node_capabilities,
        temporary_draw_redirect_node_capabilities,
        next_draw_replacement_node_capabilities,
        next_cast_copy_node_capabilities,
        same_turn_cast_counter_node_capabilities,
        same_turn_cast_keyword_node_capabilities,
        temporary_cast_timing_node_capabilities,
        turn_land_plays_node_capabilities,
        turn_color_spell_protection_node_capabilities,
        library_top_life_play_turn_node_capabilities,
        turn_spell_source_color_protection_node_capabilities,
        turn_creature_target_prohibition_node_capabilities,
        all_player_turn_rule_node_capabilities,
    )
    return _TEMP_PLAYER_RULE_RESOLVERS


def temporary_player_rule_node_capabilities(**shape):
    result = next_spell_payment_node_capabilities(**shape)
    if result:
        return result
    resolvers = _TEMP_PLAYER_RULE_RESOLVERS if _TEMP_PLAYER_RULE_RESOLVERS is not None else _load_temp_player_rule_resolvers()
    for resolver in resolvers:
        result = resolver(**shape)
        if result:
            return result
    return result


def temporary_player_rule_covered_mechanics(supplied):
    from .all_player_turn_rules import (
        ALL_PLAYER_TURN_RULE_CAPABILITIES, ALL_PLAYER_TURN_RULE_MECHANIC, CONTROLLER_TURN_HEXPROOF_CAPABILITY,
    )
    from ..all_player_turn_rule_model import TURN_LAND_MANA_TRIGGER_CAPABILITY
    from ..draw_redirect_model import DRAW_REDIRECT_CAPABILITY, DRAW_REDIRECT_MECHANIC
    from ..next_draw_replacement_model import NEXT_DRAW_REPLACEMENT_CAPABILITY, NEXT_DRAW_REPLACEMENT_MECHANIC
    from .cast_cascade_grants import CAST_CASCADE_CAPABILITY, CAST_CASCADE_MECHANIC
    from .next_cast_counter_protection import NEXT_CAST_PROTECTION_CAPABILITY, NEXT_CAST_PROTECTION_MECHANIC

    from ..event_spell_copy_model import (
        NEXT_CAST_COPY_CAPABILITY, NEXT_CAST_COPY_MECHANIC,
        SAME_TURN_CAST_COUNTER_CAPABILITY, SAME_TURN_CAST_COUNTER_MECHANIC,
        SAME_TURN_CAST_KEYWORD_CAPABILITY, SAME_TURN_CAST_KEYWORD_MECHANIC,
    )
    from .temporary_cast_timing import TEMPORARY_CAST_TIMING_CAPABILITY, TEMPORARY_CAST_TIMING_MECHANIC
    from .land_play_permissions import TURN_LAND_PLAY_ALLOWANCE_CAPABILITY, TURN_LAND_PLAY_ALLOWANCE_MECHANIC
    from .library_top_turn_life_play import (
        LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES, LIBRARY_TOP_LIFE_PLAY_TURN_MECHANIC,
    )

    return {mechanic for capability, mechanic in ((NEXT_SPELL_PAYMENT_CAPABILITY, NEXT_SPELL_PAYMENT_MECHANIC),
        *((capability, ALL_PLAYER_TURN_RULE_MECHANIC) for capability in ALL_PLAYER_TURN_RULE_CAPABILITIES.values()),
        (CONTROLLER_TURN_HEXPROOF_CAPABILITY, ALL_PLAYER_TURN_RULE_MECHANIC),
        (TURN_LAND_MANA_TRIGGER_CAPABILITY, ALL_PLAYER_TURN_RULE_MECHANIC),
        (CAST_CASCADE_CAPABILITY, CAST_CASCADE_MECHANIC),
        (NEXT_CAST_PROTECTION_CAPABILITY, NEXT_CAST_PROTECTION_MECHANIC),
        (NEXT_CAST_COPY_CAPABILITY, NEXT_CAST_COPY_MECHANIC),
        (SAME_TURN_CAST_COUNTER_CAPABILITY, SAME_TURN_CAST_COUNTER_MECHANIC),
        (SAME_TURN_CAST_KEYWORD_CAPABILITY, SAME_TURN_CAST_KEYWORD_MECHANIC),
        (DRAW_REDIRECT_CAPABILITY, DRAW_REDIRECT_MECHANIC),
        (NEXT_DRAW_REPLACEMENT_CAPABILITY, NEXT_DRAW_REPLACEMENT_MECHANIC),
        (TEMPORARY_CAST_TIMING_CAPABILITY, TEMPORARY_CAST_TIMING_MECHANIC),
        (TURN_LAND_PLAY_ALLOWANCE_CAPABILITY, TURN_LAND_PLAY_ALLOWANCE_MECHANIC),
        (TURN_COLOR_SPELL_PROTECTION_CAPABILITY, TURN_COLOR_SPELL_PROTECTION_MECHANIC),
        (TURN_SPELL_SOURCE_COLOR_PROTECTION_CAPABILITY, TURN_SPELL_SOURCE_COLOR_PROTECTION_MECHANIC),
        (TURN_CREATURE_TARGET_PROHIBITION_CAPABILITY, TURN_CREATURE_TARGET_PROHIBITION_MECHANIC)) if capability in supplied} | (
        {LIBRARY_TOP_LIFE_PLAY_TURN_MECHANIC} if set(LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES) <= set(supplied) else set())


def expire_temporary_cast_ability_grants(stats):
    from .cast_cascade_grants import expire_cast_cascade_grants
    from .next_cast_counter_protection import expire_next_cast_protection
    from .temporary_cast_timing import expire_temporary_cast_timing

    from .land_play_permissions import expire_turn_land_play_allowance
    from .library_top_turn_life_play import LIBRARY_TOP_LIFE_PLAY_TURN_STAT
    stats.pop(LIBRARY_TOP_LIFE_PLAY_TURN_STAT, None)
    from ..temporary_graveyard_escape import TEMPORARY_ESCAPE_STATS_FIELD
    from .target_graveyard_flashback import GRAVEYARD_FLASHBACK_STATS_FIELD

    from .resolved_graveyard_creature_cast import STATS_FIELD as GRAVEYARD_CREATURE_CAST_FIELD
    from .linked_death_cast import STATS_FIELD as LINKED_CREATURE_CAST_FIELD

    stats.pop(LINKED_CREATURE_CAST_FIELD, None)
    stats.pop(GRAVEYARD_CREATURE_CAST_FIELD, None)
    stats.pop(TEMPORARY_ESCAPE_STATS_FIELD, None)
    stats.pop(GRAVEYARD_FLASHBACK_STATS_FIELD, None)
    from .owned_graveyard_turn_play import STATS_FIELD as GRAVEYARD_TURN_PLAY_FIELD

    stats.pop(GRAVEYARD_TURN_PLAY_FIELD, None)
    from .legendary_graveyard_turn_play import FIELD as LEGENDARY_GRAVEYARD_TURN_PLAY_FIELD

    stats.pop(LEGENDARY_GRAVEYARD_TURN_PLAY_FIELD, None)
    from ..temporary_graveyard_flashback import STATS_FIELD as TEMPORARY_FLASHBACK_STATS_FIELD

    stats.pop(TEMPORARY_FLASHBACK_STATS_FIELD, None)
    from .owned_graveyard_turn_play import STATS_FIELD as GRAVEYARD_TURN_PLAY_FIELD

    stats.pop(GRAVEYARD_TURN_PLAY_FIELD, None)
    expire_temporary_cast_timing(stats)
    expire_turn_land_play_allowance(stats)
    expire_next_spell_payments(stats)
    expire_cast_cascade_grants(stats)
    from ..semantic_runtime.static_control_01_runtime import expire_bigger_on_the_inside_cascade_grants
    expire_bigger_on_the_inside_cascade_grants(stats)
    expire_next_cast_protection(stats)
    stats.pop(TURN_SPELL_SOURCE_COLOR_PROTECTION_WINDOW, None)
    stats.pop(TURN_CREATURE_TARGET_PROHIBITION_WINDOW, None)
    from .targeted_turn_target_prohibition import WINDOW

    stats.pop(WINDOW, None)


@dataclass(frozen=True, slots=True)
class NextSpellPaymentWindow:
    turn_sequence: int
    kinds: tuple[str, ...]

    def __post_init__(self) -> None:
        if (type(self.turn_sequence) is not int or self.turn_sequence < 0 or not self.kinds
                or any(type(kind) is not str or kind not in _KINDS for kind in self.kinds)
                or self.kinds != tuple(sorted(set(self.kinds)))):
            raise ValueError("Next spell payment window is malformed")

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": 1, "turn_sequence": self.turn_sequence, "kinds": list(self.kinds)}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> NextSpellPaymentWindow:
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "turn_sequence", "kinds"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1
                or not isinstance(value["kinds"], list)):
            raise ValueError("Next spell payment window fields are closed")
        return cls(value["turn_sequence"], tuple(value["kinds"]))


def _current_payment_kinds(stats, turn_sequence):
    if NEXT_SPELL_PAYMENT_FIELD not in stats:
        return ()
    window = NextSpellPaymentWindow.from_dict(stats[NEXT_SPELL_PAYMENT_FIELD])
    if window.turn_sequence > turn_sequence:
        raise ValueError("Next spell payment window belongs to a future turn")
    return window.kinds if window.turn_sequence == turn_sequence else ()


def grant_next_spell_payment(stats, turn_sequence, kind):
    current = _current_payment_kinds(stats, turn_sequence)
    stats[NEXT_SPELL_PAYMENT_FIELD] = NextSpellPaymentWindow(
        turn_sequence, tuple(sorted({*current, kind})),
    ).to_dict()


def with_next_spell_payments(stats, turn_sequence, mechanics):
    current = _current_payment_kinds(stats, turn_sequence)
    granted = set(current)
    if stats.get(_LEGACY_IMPROVISE_FIELD):
        granted.add("improvise")
    if not granted:
        return mechanics
    existing = {str(value.get("kind") or "").casefold() for value in mechanics}
    payments = [*mechanics, *({"kind": kind, "schema_version": 1} for kind in sorted(granted - existing))]
    return [{**value, PAYMENT_GRANT_SCOPE_FIELD: "next_spell"} if value.get("kind") in current else value
            for value in payments]


def capture_next_spell_payments(stats, turn_sequence, *, preparing):
    kinds = _current_payment_kinds(stats, turn_sequence)
    legacy_improvise = bool(stats.get(_LEGACY_IMPROVISE_FIELD, False))
    if not preparing:
        expire_next_spell_payments(stats)
    return legacy_improvise, kinds


def expire_next_spell_payments(stats):
    stats.pop(_LEGACY_IMPROVISE_FIELD, None)
    stats.pop(NEXT_SPELL_PAYMENT_FIELD, None)

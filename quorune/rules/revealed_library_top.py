"""Adapt the native reveal-count shape to typed followups and existing owners."""

from __future__ import annotations

from dataclasses import dataclass

from ..native_rules import native as _native

from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import (
    CommittedQuantityFollowup, fixed_followup_capabilities, quantity_followup_from_count,
)
from .fixed_resolution_characteristic_shapes import fixed_resolution_characteristic_set_node_capabilities
from .fixed_resolution_mana_shapes import fixed_resolution_mana_capabilities
from .one_revealed_card_placement import scry_revealed_land_or_draw_capabilities
from .revealed_creature_statistics import REVEALED_CREATURE_MECHANIC, scry_revealed_creature_capabilities


REVEAL_TOP_OPERATION = _native.REVEAL_TOP_OPERATION
REVEAL_TOP_MECHANIC = _native.REVEAL_TOP_MECHANIC
REVEAL_TOP_CAPABILITY = _native.REVEAL_TOP_CAPABILITY
_CREATURES = ObjectQuerySpec(zones=("battlefield",), controller="$controller", types_all=("creature",))
_ATTACKERS = ObjectQuerySpec(
    zones=("battlefield",), controller="$controller", types_all=("creature",),
    state_predicate=PermanentStatePredicateSpec(attacking=True),
)


MAX_DAMAGE_CAPABILITY = "activation.reveal_top_each_player_draw_random_opponent_max_mv_damage"
MAX_DAMAGE_FIELD = "draw_then_random_opponent_max_mana_value"


@dataclass(frozen=True, slots=True)
class RevealedMaximumDamage:
    """The statistic is committed by the reveal, not by what ends up drawn."""

    capability_dependencies = (
        MAX_DAMAGE_CAPABILITY, REVEAL_TOP_CAPABILITY, "zone.draw.library_to_hand",
        "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
        "damage.result.random_opponent_creature",
    )

    @staticmethod
    def effect():
        return {"op": REVEAL_TOP_OPERATION, "followup": {MAX_DAMAGE_FIELD: 1}}

    @staticmethod
    def committed(maximum):
        from .random_opponent_damage import RANDOM_OPPONENT_DAMAGE_FIELD

        if type(maximum) is not int or maximum < 0:
            raise ValueError("Invalid maximum library mana value")
        effects = [FrozenMap({"op": "draw_each_player", "count": 1})]
        if maximum:
            effects.append(FrozenMap({
                "op": "damage", "source": "$source", "amount": maximum,
                RANDOM_OPPONENT_DAMAGE_FIELD: 2,
            }))
        return CommittedQuantityFollowup(tuple(effects))


@dataclass(frozen=True, slots=True)
class RevealedLibraryTopSpec:
    followups: tuple[tuple[str, FrozenMap], ...]

    def __post_init__(self):
        _native.reveal_all_validate(self.followups, globals())

    @property
    def capability_dependencies(self):
        return _native.reveal_all_capabilities(self.followups, globals())

    def effect(self):
        return _native.reveal_all_effect(self.followups, globals())

    @classmethod
    def from_effect(cls, effect):
        if (effect == RevealedMaximumDamage.effect()
                and type(effect["followup"][MAX_DAMAGE_FIELD]) is int):
            return RevealedMaximumDamage()
        return _native.reveal_all_from_effect(cls, effect, globals())

    def from_revealed_counts(self, *, lands, nonlands):
        return _native.reveal_all_count_results(self.followups, lands, nonlands, globals())


def reveal_top_node_capabilities(*, effects, target_schema, mechanic_ids):
    return _native.reveal_all_node_capabilities(effects, target_schema, mechanic_ids, globals())


def is_closed_reveal_top_program(program):
    return _native.closed_reveal_all_program(program, globals())


def is_closed_public_library_top_result(program):
    from .exile_until_same_name import is_closed_exile_until_same_name_program

    return is_closed_reveal_top_program(program) or is_closed_exile_until_same_name_program(program)

"""Bind source-attack damage to the controller's live equipped creature count."""

from .rdup_3_common import (
    SOURCE_ATTACK,
    bind_defending_player_damage,
    defending_player_damage_capabilities,
    defending_player_damage_effect,
    defending_player_damage_runtime_dependencies,
)


CAPABILITY = "damage.amount.controlled_equipped_creatures"
FIELD = "defending_player_equipped_damage_version"
TEMPLATE = "source-attack-equipped-creatures-damage-v1"
_LABEL = "Equipped-creature damage"


def effect():
    return defending_player_damage_effect(FIELD)


def current_equipped_creature_count(host, controller):
    from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
    from ..object_query import object_matches_query

    if controller not in host.active_seats:
        return 0
    query = ObjectQuerySpec(
        zones=("battlefield",),
        types_all=("creature",),
        controller=controller,
        state_predicate=PermanentStatePredicateSpec(equipped=True),
    )
    return sum(
        object_matches_query(host._public_object_query_result(card), query)
        for card in host.state.cards.values()
        if card.zone == "battlefield" and card.controller == controller and not card.phased_out
    )


def damage_capabilities(value, target_schema):
    return defending_player_damage_capabilities(value, target_schema, field=FIELD, capability=CAPABILITY)


def runtime_dependencies(program):
    return defending_player_damage_runtime_dependencies(program, field=FIELD, capability=CAPABILITY, label=_LABEL)


def _equipped_count(host, item, defender):
    return current_equipped_creature_count(host, item.controller)


def bind_damage(host, item, raw):
    return bind_defending_player_damage(
        host, item, raw, field=FIELD, capability=CAPABILITY, label=_LABEL, count_for_defender=_equipped_count
    )

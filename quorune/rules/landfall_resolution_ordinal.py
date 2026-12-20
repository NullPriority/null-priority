"""Choose the exact three-branch Landfall result using the original ability's resolution history."""

from __future__ import annotations

from ..fixed_damage_set_model import (
    FixedDamageSetSpec, PermanentControllerRelation, PermanentDamageGroup,
    PlayerDamageGroup, PlayerDamageRelation,
)
from ..object_predicate import ObjectQuerySpec
from .rdup_4_common import bind_ordinal_effects, ordinal_program_dependencies


FIELD = "landfall_resolution_ordinal"
TEMPLATE = "controlled-landfall-ordered-ordinal-results-v1"
CONDITION = {"field": "controller", "op": "eq", "value": "$source.controller"}
DEPENDENCIES = (
    "condition.history.fixed_public_query", "resolution.effect.public_condition",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "life.change.effect", "mana.production.fixed_resolution",
    "damage.amount.positive", "damage.batch.fixed_set",
    "damage.result.multitype_permanent", "damage.result.player_life",
    "damage.source.stack_current_or_lki",
)
_DAMAGE_SPEC = FixedDamageSetSpec((
    PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
    PermanentDamageGroup(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("planeswalker",)),
        controller_relation=PermanentControllerRelation.OPPONENTS,
    ),
))


def instruction():
    return {"op": "choose_objects", FIELD: 1}


def branch_effects(ordinal: int) -> list[dict]:
    if ordinal == 1:
        return [{"op": "life", "player": "$controller", "delta": 4}]
    if ordinal == 2:
        return [
            {"op": "mana", "player": "$controller", "color": color, "amount": 1, "source": "$source"}
            for color in ("W", "U", "R", "G")
        ]
    if ordinal == 3:
        return [{
            "op": "damage_fixed_set", "source": "$source", "amount": 4,
            "groups": _DAMAGE_SPEC.to_dict()["groups"],
        }]
    return []


def program_dependencies(program):
    return ordinal_program_dependencies(
        program,
        field=FIELD,
        event="land.enter",
        condition=CONDITION,
        expected_instruction=instruction(),
        dependencies=DEPENDENCIES,
        error_message="Landfall ordinal results require the original untargeted controlled land entry",
    )


def bind_landfall_ordinal(host, item, effects, record_ordinal):
    return bind_ordinal_effects(
        host,
        item,
        effects,
        record_ordinal,
        field=FIELD,
        event="land.enter",
        error_message="Landfall ordinal results lost their original ability or committed event",
        program_dependencies_fn=program_dependencies,
        branch_effects_fn=branch_effects,
    )

"""Resolve controlled land entries against the original ability's resolution history."""

from __future__ import annotations

from collections.abc import Mapping

from ..fixed_damage_set_model import (
    FixedDamageSetSpec, PermanentControllerRelation, PermanentDamageGroup,
    PlayerDamageGroup, PlayerDamageRelation,
)
from ..fixed_token_production import FixedInvestigateSpec, INVESTIGATE_CAPABILITY_ID
from ..object_predicate import ObjectQuerySpec
from .rdup_4_common import bind_ordinal_effects, ordinal_program_dependencies


FIELD = "landfall_resolution_ordinal"
TEMPLATE = "controlled-landfall-ordered-ordinal-results-v1"
CONDITION = {"field": "controller", "op": "eq", "value": "$source.controller"}
_COMMON_DEPENDENCIES = (
    "condition.history.fixed_public_query", "resolution.effect.public_condition",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "life.change.effect",
)
INVESTIGATE_DEPENDENCIES = (*_COMMON_DEPENDENCIES, INVESTIGATE_CAPABILITY_ID, "token.creation.fixed_definition")
DEPENDENCIES = (
    *_COMMON_DEPENDENCIES, "mana.production.fixed_resolution",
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


def life_investigate_instruction():
    return {"op": "choose_objects", FIELD: 2}


def _life_investigate_effects(ordinal: int) -> list[dict]:
    results = [{"op": "life", "player": "$controller", "delta": 1}]
    if ordinal == 2:
        results.append(FixedInvestigateSpec(1).effect())
    return results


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


def _investigates(effects):
    return (isinstance(effects, (list, tuple)) and len(effects) == 1 and isinstance(effects[0], Mapping)
            and effects[0].get(FIELD) == 2)


def program_dependencies(program):
    investigate = _investigates(program.effects)
    return ordinal_program_dependencies(
        program,
        field=FIELD,
        event="land.enter",
        condition=CONDITION,
        expected_instruction=life_investigate_instruction() if investigate else instruction(),
        dependencies=INVESTIGATE_DEPENDENCIES if investigate else DEPENDENCIES,
        error_message="Landfall ordinal results require the original untargeted controlled land entry",
    )


def pending_landfall_ordinal(item, program):
    """Only the validated land-entry trigger that previewed a result may finish it."""
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != "land.enter" or item.context.get("to") != "battlefield"
            or item.targets):
        return False
    try:
        required = program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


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
        branch_effects_fn=_life_investigate_effects if _investigates(effects) else branch_effects,
    )

"""Choose the exact three-branch Landfall result using the original ability's resolution history."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_damage_set_model import (
    FixedDamageSetSpec, PermanentControllerRelation, PermanentDamageGroup,
    PlayerDamageGroup, PlayerDamageRelation,
)
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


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
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("land.enter", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(CONDITION)
            or not isinstance(program.ability_id, str) or not program.ability_id.startswith("trigger:")
            or program.handlers or program.trigger_limit is not None
            or program.target_schema is not None or program.cost_schema is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or tuple(program.effects) != (instruction(),) or type(program.effects[0][FIELD]) is not int):
        raise ValueError("Landfall ordinal results require the original untargeted controlled land entry")
    return DEPENDENCIES


def bind_landfall_ordinal(host, item, effects, record_ordinal):
    if not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        if (not required or not set(required).issubset(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
                or item.context.get("event") != "land.enter"
                or item.context.get("to") != "battlefield"
                or tuple(effects) != tuple(program.effects)
                or type(effects[0][FIELD]) is not int):
            raise ValueError("Landfall ordinal results lost their original ability or committed event")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    return branch_effects(record_ordinal(host, item))

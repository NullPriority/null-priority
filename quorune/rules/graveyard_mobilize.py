"""Mobilize using the controller's current count of creature cards in graveyard."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..created_token_cleanup_model import CreatedTokenCleanupSpec
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
from ..replacement.immutable import FrozenMap
from .attacking_token_results import ATTACKING_TOKEN_OPERATION, attacking_token_result_closure


MECHANIC = "graveyard-creature-count-mobilize"
TEMPLATE = "mobilize-controller-graveyard-creature-count-v1"
MOBILIZE_CAPABILITY = "trigger.keyword.mobilize.fixed"


def creature_card_count():
    return PublicQueryAmountSpec(CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), token=False),
    ))


def effect():
    amount = creature_card_count()
    return {
        "op": ATTACKING_TOKEN_OPERATION, "player": "$controller", "quantity": amount.to_dict(),
        "name": "Warrior Token", "characteristics": {"type_line": "Token Creature — Warrior",
            "literal_token_name_version": 1, "power": "1", "toughness": "1", "colors": ["R"]},
        "tapped": True, "token_entry_version": 2,
        "token_cleanup": CreatedTokenCleanupSpec("sacrifice", "next_end_step").to_dict(),
    }


def uses_graveyard_mobilize(instruction):
    return (
        isinstance(instruction, Mapping) and instruction.get("op") == ATTACKING_TOKEN_OPERATION
        and instruction.get("token_entry_version") == 2 and isinstance(instruction.get("quantity"), Mapping)
    )


def closure(instruction):
    if (not uses_graveyard_mobilize(instruction) or type(instruction["token_entry_version"]) is not int
            or instruction.get("tapped") is not True or FrozenMap(instruction) != FrozenMap(effect())):
        raise ValueError("Mobilize requires the original graveyard creature count and Warrior cleanup")
    required, mechanics = attacking_token_result_closure({**effect(), "quantity": 1})
    return (*required, MOBILIZE_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY), mechanics


def program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    marked = any(uses_graveyard_mobilize(instruction)
                 for instruction in nested_effects((program.effects, program.handlers, program.target_schema)))
    if not marked:
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield") or len(program.effects) != 1
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or "one_or_more_event_batch" in program.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})):
        raise ValueError("Graveyard Mobilize requires the original individual source attack")
    return closure(program.effects[0])[0]

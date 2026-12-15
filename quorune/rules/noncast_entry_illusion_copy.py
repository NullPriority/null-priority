"""The original uncast nontoken creature enters and supplies a persistent token exception."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from ..source_entry_cast_information import EntryCastInformation, SOURCE_ENTRY_CAST_INFORMATION_FIELD
from ..token_copy_recipes import TokenCopyExceptionSpec, TokenCopyRecipeSpec


CONDITION_FIELD = "noncast_creature_entry_copy"
CAPABILITY = "token.creation.noncast_entry_illusion_copy"
TEMPLATE = "noncast-creature-entry-illusion-copy-v1"
DEPENDENCIES = (
    CAPABILITY, "token.creation.fixed_copy", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def noncast_condition():
    return {"field": CONDITION_FIELD, "op": "eq", "value": True}


def condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
        {"field": "token", "op": "eq", "value": False},
        noncast_condition(),
    ]}


def was_not_cast(condition_wire, context):
    if (FrozenMap(condition_wire) != FrozenMap(noncast_condition()) or type(condition_wire.get("value")) is not bool):
        raise ValueError("Uncast entry requires its exact source condition")
    if context.get("token") is True:
        return False
    receipt = EntryCastInformation.from_dict(context.get(SOURCE_ENTRY_CAST_INFORMATION_FIELD))
    if receipt.source.logical_object_id != context.get("card_object_identity"):
        raise ValueError("Uncast entry requires its original committed entrant")
    return receipt.cast is None


def instruction():
    recipe = TokenCopyRecipeSpec(
        "event_object", exception=TokenCopyExceptionSpec(
            creature_subtypes=("illusion",), colors=("W",), power=0, toughness=1,
        ),
    )
    return {"op": "create_token", "controller": "$controller", "quantity": 1, "copy_spec": recipe.to_dict()}


def program_dependencies(program):
    authored = program.event_condition or {}
    marked = isinstance(authored, Mapping) and any(
        isinstance(row, Mapping) and row.get("field") == CONDITION_FIELD for row in authored.get("all", ())
    )
    if CAPABILITY not in program.capability_dependencies and not marked:
        return ()
    if ((program.event, program.active_zone) != ("creature.enter", "battlefield")
            or FrozenMap(authored) != FrozenMap(condition())
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(instruction())
            or type(program.effects[0].get("quantity")) is not int
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"} <= set(program.coverage)):
        raise ValueError("Illusion copying requires its original uncast nontoken creature entry")
    return DEPENDENCIES

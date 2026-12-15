"""Bind each complete faction branch to its original source and typed result owners."""

from collections.abc import Mapping

from ..characteristic_fragments import (
    CharacteristicQuantityScope, CharacteristicQuantitySpec, characteristic_quantity_capabilities,
)
from ..compiler.affected_player_discard_templates import (
    AffectedPlayerDiscardSubject, FixedAffectedPlayerDiscardTemplate,
)
from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_OPERATION
from .event_outcome_shapes import PLAYER_LOSS_CAPABILITY, target_player_loss_effect, target_player_loss_schema
from .faction_trigger_model import FACTION_CONDITION_FIELD


CHOICES = ("Mirran", "Phyrexian")


def event(choice):
    return "spell.cast" if choice == "Mirran" else "step.begin"


def condition(choice):
    faction = {"field": FACTION_CONDITION_FIELD, "op": "eq", "value": choice}
    if choice == "Mirran":
        return {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["artifact"]},
            faction,
        ]}
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "end_step"},
        faction,
    ]}


def target(choice):
    return {**target_player_loss_schema(), "player_relation": "opponent"} if choice == "Phyrexian" else None


def artifact_threshold():
    count = CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("graveyard",), types_all=("artifact",), token=False),
        schema_version=2,
    )
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=15, quantity=count, schema_version=2,
    ).to_dict()


def effects(choice):
    if choice == "Mirran":
        return ({
            "op": "create_token", "controller": "$controller", "name": "Myr Token", "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact Creature — Myr", "literal_token_name_version": 1,
                "colors": [], "power": "1", "toughness": "1",
            },
        },)
    discard = FixedAffectedPlayerDiscardTemplate(AffectedPlayerDiscardSubject.CONTROLLER, 1)
    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        *discard.effects,
        {"op": RESOLUTION_CONDITION_OPERATION, "player": "$controller", "condition": artifact_threshold(),
         "effects": [target_player_loss_effect()], "mechanic_ids": ["cr-104-ending-the-game"],
         "prefix_mechanic_ids": []},
    )


def dependencies(choice):
    common = (ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY,
              "trigger.effect.fixed_event", "trigger.placement.apnap")
    if choice == "Mirran":
        return (*common, "trigger.event.normalized_spell_cast", "token.creation.fixed_definition")
    return (*common, "target.revalidate_resolution", "zone.draw.library_to_hand",
            "choice.affected_player.fixed_discard", "zone.change.destination_replacement",
            RESOLUTION_CONDITION_CAPABILITY, PLAYER_LOSS_CAPABILITY,
            *characteristic_quantity_capabilities(artifact_threshold()))


def _branch_in(value):
    if isinstance(value, Mapping):
        if value.get("field") == FACTION_CONDITION_FIELD and value.get("value") in CHOICES:
            return value["value"]
        for child in value.values():
            if choice := _branch_in(child):
                return choice
    elif isinstance(value, (list, tuple)):
        for child in value:
            if choice := _branch_in(child):
                return choice
    return None


def mirran_phyrexian_runtime_dependencies(program):
    choice = _branch_in(program.event_condition)
    if choice is None:
        return ()
    if ((program.event, program.active_zone) != (event(choice), "battlefield")
            or thaw_value(program.event_condition) != condition(choice)
            or tuple(thaw_value(program.effects)) != effects(choice)
            or thaw_value(program.target_schema) != target(choice)
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Faction trigger requires the complete original event, targets, and result")
    return dependencies(choice)

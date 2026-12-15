"""Match one mandatory creature target using the triggering death's sealed mana value."""

from collections.abc import Mapping
from math import isfinite

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..replacement.immutable import thaw_value


CAPABILITY = "target.card.mana_value_less_than_death_occurrence"
MECHANIC = "death-mana-value-owned-graveyard-return"
PREDICATE = "mana_value_less_than_original_death"
TEMPLATE = "flying-death-lesser-mana-value-battlefield-return-v1"
EVENT = "permanent.graveyard"
DEPENDENCIES = (
    CAPABILITY, "zone.reanimate.fixed_target", "target.revalidate_resolution",
    "zone.change.destination_replacement", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def condition():
    return {"all": [
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"any": [
            {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
            {"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "keywords", "op": "contains_any", "value": ["flying"]},
            ]},
        ]},
    ]}


def target_schema():
    return {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you", "types_any": ["creature"],
            "count": 1, "predicate": PREDICATE}


def effect():
    return {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": False}


def runtime_dependencies(program):
    schema = program.target_schema or {}
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and schema.get("predicate") != PREDICATE):
        return ()
    if (type(schema.get("count")) is not int or len(program.effects) != 1 or program.effects[0].get("tapped") is not False
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or not native.native_closed_turn_result(
            program, ("trigger:", EVENT, "battlefield"), ((effect(),), target_schema(), condition()), (MECHANIC,), TEMPLATE,
        )):
        raise ValueError("Lesser mana value return requires the original source or controlled flying creature death")
    return DEPENDENCIES


def _public_mana_value(amount):
    return type(amount) in (int, float) and isfinite(amount) and amount >= 0


def bind_target(program, context):
    if not runtime_dependencies(program):
        return {}
    ref, amount = context.get("card"), context.get("mana_value")
    if (context.get("from") != "battlefield" or context.get("to") != "graveyard"
            or type(ref) is not str or not ref or not _public_mana_value(amount)
            or type(context.get("card_object_identity")) is not str or not context["card_object_identity"]):
        raise ValueError("Lesser mana value target lost the committed death and its public mana value")
    return {"target_schema_override": {
        **thaw_value(program.target_schema), "resolution_condition": {"occurrence_ref": ref, "death_mana_value": amount},
    }}


def target_matches(host, row, context):
    if (not isinstance(context, Mapping) or set(context) != {"occurrence_ref", "death_mana_value"}
            or type(context["occurrence_ref"]) is not str or not context["occurrence_ref"]
            or not _public_mana_value(context["death_mana_value"])):
        raise ValueError("Lesser mana value target requires the original sealed death receipt")
    card = row.get("card")
    if card is None or row.get("zone") != "graveyard" or not card.is_card_object:
        return False
    amount = host._effective_card_data(card).get("mana_value")
    return _public_mana_value(amount) and native.native_death_lesser_mana_value_matches(
        card.ref, context["occurrence_ref"], amount, context["death_mana_value"],
    )

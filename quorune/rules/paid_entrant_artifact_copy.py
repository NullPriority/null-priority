from __future__ import annotations

"""Closed optional payment and post-entry result for an actual artifact arrival."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from ..token_copy_recipes import TokenCopyRecipeSpec
from .effect_shape_walkers import nested_effects

CAPABILITY = "token.creation.paid_artifact_entrant_copy_and_animation"
VARIANT = "paid_other_nontoken_artifact_entry_copy"
TEMPLATE = "paid-other-nontoken-artifact-entry-copy-and-animation-v1"
FIELD = "animate_noncreature_entrant_copy"
DEPENDENCIES = (
    CAPABILITY,
    "effect.choice.optional_fixed_mana_payment",
    "token.creation.fixed_copy",
    "trigger.event.normalized_zone_change",
)


def entry_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
        {"field": "token", "op": "eq", "value": False},
    ]}


def copy_effect():
    return {
        "op": "create_token", "controller": "$controller", "quantity": 1,
        "copy_spec": TokenCopyRecipeSpec("event_object").to_dict(), FIELD: 1,
    }


def payment_effect():
    return {
        "op": "offer_optional_mana_payment", "player": "$controller",
        "cost": {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
        "effects": [copy_effect()],
    }


def marks_paid_entrant_artifact_copy(effects):
    return any(FIELD in effect for effect in nested_effects(effects))


def paid_entrant_artifact_copy_node_dependencies(effects, target_schema):
    if (target_schema is None and len(effects) == 1
            and FrozenMap(effects[0]) == FrozenMap(payment_effect())
            and type(effects[0]["cost"]["GENERIC"]) is int
            and type(effects[0]["effects"][0][FIELD]) is int
            and type(effects[0]["effects"][0]["quantity"]) is int):
        return DEPENDENCIES
    return ()


def paid_entrant_artifact_copy_program_dependencies(program):
    if not marks_paid_entrant_artifact_copy(program.effects):
        return ()
    required = paid_entrant_artifact_copy_node_dependencies(program.effects, program.target_schema)
    if (not required or program.event != "artifact.enter" or program.active_zone != "battlefield"
            or not isinstance(program.event_condition, Mapping)
            or FrozenMap(program.event_condition) != FrozenMap(entry_condition())
            or program.cost_schema is not None or program.trigger_limit is not None or program.handlers):
        raise ValueError("Paid artifact entry copy requires its exact occurrence, fixed payment and result")
    return required


def is_closed_paid_entrant_artifact_copy_program(program):
    try:
        required = paid_entrant_artifact_copy_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)

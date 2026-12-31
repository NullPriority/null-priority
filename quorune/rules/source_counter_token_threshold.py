"""One threshold on the original source after an independent counter placement."""

from collections.abc import Mapping

from ..fixed_token_production import (
    FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    fixed_creature_token_characteristics,
    fixed_ordinary_token_name,
)
from ..replacement.immutable import thaw_value
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from ..util import stable_json

CAPABILITY = "trigger.nontoken_artifact_etb.quest_counter_borg_tokens"
VARIANT = "controlled_nontoken_artifact_enters"
MECHANIC = "source-counter-token-threshold"
KIND = "source_counter_token_threshold"
DEPENDENCIES = (
    CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "resolution.effect_program.closed_components",
    SCALAR_AMOUNT_CAPABILITY,
    "token.creation.fixed_definition",
    "token.creation.quantity_replacement",
)


def entry_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "token", "op": "eq", "value": False},
    ]}


def quantity():
    # Keep the read inside the token instruction. Scalar discovery also sees
    # this operand when binding and pinning the source at zone departure.
    return {
        "kind": KIND, "schema_version": 1,
        "count": ScalarEffectAmountSpec(
            ScalarAmountOrigin.SOURCE, schema_version=2, counter_name="quest",
        ).to_dict(),
        "minimum": 6, "below": 1, "at_least": 2,
    }


def creation():
    return {
        "op": "create_token", "controller": "$controller",
        "name": fixed_ordinary_token_name("Borg"), "quantity": quantity(),
        "characteristics": fixed_creature_token_characteristics(
            ("Artifact", "Creature"), "Borg", [], "1", "1",
        ),
    }


def uses(value):
    return isinstance(value, Mapping) and value.get("kind") == KIND


def matches_entry(binding):
    return (binding.variant == VARIANT and binding.event.value == "artifact.enter"
            and binding.active_zone == "battlefield"
            and stable_json(thaw_value(binding.event_condition)) == stable_json(entry_condition()))


def ordered_result(effects, target_schema):
    placement = {
        "op": "place_counters", "card": "$source.zone_object", "source": "$source",
        "counter": "quest", "amount": 1,
    }
    # Compare serialized primitives to distinguish boolean values from integers.
    return target_schema is None and stable_json(thaw_value(effects)) == stable_json([placement, creation()])


def node_dependencies(effects, target_schema, mechanics):
    if not {
        MECHANIC, "closed-effect-program", "cr-122-counters", "cr-111-tokens", FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    }.issubset(mechanics) or not ordered_result(effects, target_schema):
        return ()
    from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    placement = fixed_counter_placement_node_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=("cr-122-counters",),
    )
    token = fixed_token_creation_node_capabilities(
        effects=({**thaw_value(effects[1]), "quantity": 1},), target_schema=None,
        mechanic_ids=("cr-111-tokens", FIXED_TOKEN_PRODUCTION_MECHANIC_ID),
    )
    if not placement or not token or not set((*placement, *token)).issubset(DEPENDENCIES):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    if (MECHANIC not in program.coverage and CAPABILITY not in program.capability_dependencies
            and not any(uses(effect.get("quantity")) for effect in program.effects)):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = node_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or not program.ability_id.startswith("trigger:")
            or program.event != "artifact.enter" or program.active_zone != "battlefield"
            or stable_json(thaw_value(program.event_condition)) != stable_json(entry_condition())
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)
            or program.trigger_limit is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("Source counter threshold requires one controlled nontoken artifact entry and ordered result")
    return required


def _validate_quantity(value):
    if stable_json(thaw_value(value)) != stable_json(quantity()):
        raise ValueError("Unrecognized source counter token threshold")


def payload_dependencies(value, mechanics):
    if MECHANIC not in mechanics:
        raise ValueError("Detached source counter token threshold")
    _validate_quantity(value)
    return DEPENDENCIES


def resolve(host, value, item):
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    _validate_quantity(value)
    count = resolve_scalar_effect_amount(host, value["count"], item, use_phased_source_lki=True)
    return value["at_least"] if count >= value["minimum"] else value["below"]

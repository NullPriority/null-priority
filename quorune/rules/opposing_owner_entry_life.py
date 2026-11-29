"""Life results addressed to an opposing owner of a normalized zone arrival."""

from collections.abc import Mapping

from .effect_shape_walkers import nested_effects
from ..replacement.immutable import thaw_value
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
)
from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY, SCALAR_AMOUNT_KIND, ScalarAmountOrigin, ScalarEffectAmountSpec,
)


OPPOSING_OWNER_ENTRY_LIFE_CAPABILITY = "life.loss.opposing_owner_entry_mana_value"
OPPOSING_OWNER_ENTRY_LIFE_MECHANIC = "opposing-owner-entry-mana-value-life"
OPPOSING_OWNER_ENTRY_VARIANT = "opposing_owner_nonland_entry_under_control"
OPPOSING_OWNER_ENTRY_EVENT = "permanent.enter"
_OPPOSING_OWNER = "$context.owner"
_REQUIREMENTS = (
    OPPOSING_OWNER_ENTRY_LIFE_CAPABILITY,
    SCALAR_AMOUNT_CAPABILITY,
    "life.change.effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)


def opposing_owner_entry_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "owner", "op": "ne", "value": "$source.controller"},
        {"not": {"field": "types", "op": "contains_any", "value": ["land"]}},
    ]}


def opposing_owner_entry_life_effect():
    return {
        "op": "lose_life",
        "player": _OPPOSING_OWNER,
        "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_OBJECT, characteristic="mana_value").to_dict(),
    }


def uses_opposing_owner_entry_life(effect):
    amount = effect.get("amount")
    return (
        effect.get("op") == "lose_life" and effect.get("player") == _OPPOSING_OWNER
        and isinstance(amount, Mapping) and amount.get("kind") == SCALAR_AMOUNT_KIND
    )


def _closed_effect(effects, target_schema, cost_schema):
    return (
        target_schema is None and cost_schema is None and len(effects) == 1
        and thaw_value(effects[0]) == opposing_owner_entry_life_effect()
        and ScalarEffectAmountSpec.from_dict(effects[0]["amount"])
        == ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_OBJECT, characteristic="mana_value")
    )


def opposing_owner_entry_node_capabilities(effects, target_schema, cost_schema, mechanics):
    if OPPOSING_OWNER_ENTRY_LIFE_MECHANIC not in mechanics:
        return None
    try:
        return _REQUIREMENTS if _closed_effect(effects, target_schema, cost_schema) else ()
    except (TypeError, ValueError):
        return ()


def opposing_owner_entry_runtime_dependencies(program):
    marked = OPPOSING_OWNER_ENTRY_LIFE_MECHANIC in program.coverage
    effect_used = any(uses_opposing_owner_entry_life(effect) for effect in nested_effects((*program.effects, *program.handlers)))
    if not marked and not effect_used:
        return ()
    if (
        not marked or (program.event, program.active_zone) != (OPPOSING_OWNER_ENTRY_EVENT, "battlefield")
        or thaw_value(program.event_condition) != opposing_owner_entry_condition()
        or program.handlers or program.trigger_limit is not None
        or not _closed_effect(program.effects, program.target_schema, program.cost_schema)
    ):
        raise ValueError("Opposing-owner life loss requires the exact nonland entry under the source controller")
    return _REQUIREMENTS


def bind_opposing_owner_entry_life(state, item, effect):
    """Keep the original owner and let the scalar owner read current or last known mana value."""
    owner = item.context.get("owner")
    player = state.players.get(owner) if type(owner) is str else None
    if (
        item.kind != "triggered_ability" or item.context.get("event") != OPPOSING_OWNER_ENTRY_EVENT
        or player is None or owner == item.controller or item.context.get("controller") != item.controller
    ):
        raise ValueError("Opposing-owner life loss is missing its committed entry and original owner")
    return effect if player.in_game else None


OPPOSING_GRAVEYARD_LIFE_CAPABILITY = "trigger.effect.opposing_graveyard_quest_life"
OPPOSING_GRAVEYARD_LIFE_TEMPLATE = "opposing-graveyard-quest-life-v1"
GRAVEYARD_EVENT = "card.enter_graveyard"
QUEST_SOURCE_OBSERVATION = "opposing_graveyard_quest_source"
GRAVEYARD_LIFE_CHOICE_VERSION = 10
GRAVEYARD_QUEST_MINIMUM = 3
GRAVEYARD_LIFE_CAPABILITIES = (
    OPPOSING_GRAVEYARD_LIFE_CAPABILITY, "trigger.event.normalized_anywhere_graveyard",
    "trigger.condition.fixed_public_state", "trigger.placement.apnap", "trigger.effect.fixed_event",
    "effect.choice.optional_fixed", "life.change.effect",
)


def graveyard_quest_condition():
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST, amount=GRAVEYARD_QUEST_MINIMUM, counter_name="quest",
    )


def opposing_graveyard_quest_event_condition():
    return {"all": [
        {"all": [
            {"field": "token", "op": "eq", "value": False},
            {"field": "owner", "op": "ne", "value": "$source.controller"},
        ]},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
         "condition": graveyard_quest_condition().to_dict()},
    ]}


def optional_opposing_graveyard_life(*, actor="$controller", owner=_OPPOSING_OWNER):
    return {"op": "offer_optional_effect", "schema_version": GRAVEYARD_LIFE_CHOICE_VERSION, "player": actor,
            "effects": [{"op": "lose_life", "player": owner, "amount": 2},
                        {"op": "life", "player": actor, "delta": 2}]}


def uses_opposing_graveyard_life(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "offer_optional_effect"
            and effect.get("schema_version") == GRAVEYARD_LIFE_CHOICE_VERSION)


def validate_opposing_graveyard_life(effect, *, actor=None):
    value = thaw_value(effect)
    parts = value.get("effects") if isinstance(value, Mapping) else None
    if (not uses_opposing_graveyard_life(value) or type(value["schema_version"]) is not int
            or not isinstance(parts, list) or len(parts) != 2
            or any(not isinstance(part, Mapping) for part in parts)
            or type(parts[0].get("amount")) is not int or type(parts[1].get("delta")) is not int):
        raise ValueError("Graveyard life choice requires its exact ordered life loss and gain")
    if actor is None:
        expected = optional_opposing_graveyard_life()
    else:
        owner = parts[0].get("player")
        if type(owner) is not str or not owner or owner.startswith("$"):
            raise ValueError("Graveyard life loss requires the sealed owner")
        expected = optional_opposing_graveyard_life(actor=actor, owner=owner)
    if value != expected:
        raise ValueError("Graveyard life choice changed its loss recipient, gain recipient, or chooser")
    return parts


def opposing_graveyard_life_node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    try:
        validate_opposing_graveyard_life(effects[0])
    except (TypeError, ValueError):
        return ()
    return GRAVEYARD_LIFE_CAPABILITIES


def opposing_graveyard_life_runtime_dependencies(program):
    if (OPPOSING_GRAVEYARD_LIFE_CAPABILITY not in program.capability_dependencies
            and not any(uses_opposing_graveyard_life(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = opposing_graveyard_life_node_capabilities(program.effects, program.target_schema)
    condition = thaw_value(program.event_condition)
    if (not required or (program.event, program.active_zone) != (GRAVEYARD_EVENT, "battlefield")
            or condition != opposing_graveyard_quest_event_condition()
            or condition["all"][0]["all"][0]["value"] is not False
            or condition["all"][1]["value"] is not True
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
                    CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Graveyard life loss requires the full opposing physical arrival and original quest predicate")
    return required


def graveyard_quest_source_context(source, program):
    if OPPOSING_GRAVEYARD_LIFE_CAPABILITY not in program.capability_dependencies:
        return {}
    return {QUEST_SOURCE_OBSERVATION: {"counter": "quest", "departure_count": None,
            "subject": {"reference": source.ref, "logical_object_id": source.logical_object_id}}}


def quest_source_observation(context):
    observation = context.get(QUEST_SOURCE_OBSERVATION)
    if not isinstance(observation, Mapping) or set(observation) != {"counter", "departure_count", "subject"}:
        raise ValueError("The graveyard trigger lost its original quest observation")
    subject, count = observation["subject"], observation["departure_count"]
    if (observation["counter"] != "quest" or not isinstance(subject, Mapping)
            or set(subject) != {"reference", "logical_object_id"}
            or any(type(value) is not str or not value for value in subject.values())
            or count is not None and (type(count) is not int or count < 0)):
        raise ValueError("The graveyard trigger has invalid quest counter information")
    return observation, subject


def pin_graveyard_quest_source_departures(host, cards, *, error_type=ValueError):
    from .event_counter_threshold import pin_counter_observation_departures

    pin_counter_observation_departures(host, cards, context_field=QUEST_SOURCE_OBSERVATION,
                                       read_observation=quest_source_observation, error_type=error_type)


def recheck_graveyard_quest_condition(state, context, *, source_object_id):
    from .event_counter_threshold import current_or_departed_counter_count

    observer = context.get("intervening_condition_controller")
    owner = context.get("owner")
    observation, subject = quest_source_observation(context)
    original_id = subject["logical_object_id"]
    if (context.get("event") != GRAVEYARD_EVENT or context.get("to") != "graveyard"
            or context.get("token") is not False or type(owner) is not str or owner not in state.players
            or type(observer) is not str or observer not in state.players or owner == observer
            or original_id != context.get("source_logical_object_id")
            or type(source_object_id) is not str or original_id.rpartition("@")[0] != source_object_id):
        raise ValueError("The quest predicate lost its original trigger source and opposing graveyard occurrence")
    count = current_or_departed_counter_count(state.cards, observation, subject)
    if type(count) is not int or count < 0:
        raise ValueError("Original quest counters are malformed")
    return count >= GRAVEYARD_QUEST_MINIMUM

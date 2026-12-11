"""Resolve a complete current-or-departure landmark counter threshold."""

from collections.abc import Mapping

from ..fixed_token_production import treasure_token_effect
from ..replacement.immutable import FrozenMap
from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec


FIELD = "landmark_counter_transform_result"
TEMPLATE = "scry-counter-threshold-transform-treasure-v1"
MECHANICS = (RESOLUTION_CONDITION_MECHANIC, "scry", "cr-122-counters", "cr-701-transform", "cr-111-tokens")
DEPENDENCIES = (
    "resolution.effect.public_condition", "library.scry.fixed_controller", "counter.producer.fixed_effect",
    "counter.removal.all_effect", "counter.removal.all_named_source_effect", "permanent.transform.face_change",
    "token.creation.fixed_definition", SCALAR_AMOUNT_CAPABILITY,
)
_TEXT = (
    "scry 1. put a landmark counter on this artifact. then if there are three or more landmark counters on it, "
    "remove those counters, transform this artifact, and create three treasure tokens."
)


def _children():
    return [
        {"op": "remove_all_counters", "schema_version": 2, "card": "$source.zone_object",
         "counter": "landmark", "source": "$source"},
        {"op": "transform", "card": "$source.zone_object", "expected_transform_count": "$source.transform_count"},
        treasure_token_effect(3),
    ]


def _effects():
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, schema_version=2, counter_name="landmark")
    return (
        {"op": "scry", "player": "$controller", "count": 1},
        {"op": "place_counters", "card": "$source.zone_object", "counter": "landmark", "amount": 1, "source": "$source"},
        {"op": RESOLUTION_CONDITION_OPERATION, FIELD: 1, "player": "$controller",
         "counter_count": amount.to_dict(), "effects": _children()},
    )


def compile_result(text):
    if " ".join(text.casefold().split()) == _TEXT:
        return TEMPLATE, _effects(), None, MECHANICS
    return None


def node_dependencies(effects, target_schema, cost_schema):
    from ..util import mana_cost_to_vector

    if not any(FIELD in effect for effect in effects):
        return None
    cost, _ = mana_cost_to_vector("{1}")
    if (target_schema is not None or not isinstance(cost_schema, Mapping)
            or cost_schema.get("mana") != cost or cost_schema.get("tap_source") is not True
            or any(cost_schema.get(key) for key in (
                "complex_symbols", "untap_source", "discard_source", "sacrifice_source", "exile_source",
                "life_payment", "energy_payment", "loyalty_delta", "source_counter_removal_cost", "choices",
                "uncompiled_costs",
            ))
            or tuple(FrozenMap(effect) for effect in effects) != tuple(FrozenMap(effect) for effect in _effects())
            or type(effects[0]["count"]) is not int or type(effects[1]["amount"]) is not int
            or type(effects[2][FIELD]) is not int):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    required = node_dependencies(program.effects, program.target_schema, program.cost_schema)
    if required is None:
        return ()
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or program.trigger_limit is not None):
        raise ValueError("Landmark threshold requires its original untargeted mana-and-tap activation")
    return required


def bound_results(effect, actor):
    version, count = effect.get(FIELD), effect.get("counter_count")
    children = effect.get("effects")
    if (set(effect) != set(_effects()[2]) or effect.get("op") != RESOLUTION_CONDITION_OPERATION
            or type(version) is not int or version != 1 or type(count) is not int or count < 0
            or effect.get("player") != actor or not isinstance(children, (list, tuple)) or len(children) != 3
            or any(not isinstance(child, Mapping) for child in children)):
        raise ValueError("Landmark threshold lost its measured original source count and fixed result")
    remove, transform, treasure = children
    raw_remove, raw_transform, raw_treasure = _children()
    card, source = remove.get("card"), remove.get("source")
    transform_count = transform.get("expected_transform_count")
    if (card is not None and (type(card) is not str or not card or card.startswith("$"))
            or source is not None and (type(source) is not str or not source or source.startswith("$"))
            or transform_count is not None and (type(transform_count) is not int or transform_count < 0)
            or dict(remove) != {**raw_remove, "card": card, "source": source}
            or dict(transform) != {**raw_transform, "card": card, "expected_transform_count": transform_count}
            or FrozenMap(treasure) != FrozenMap({**raw_treasure, "controller": actor})):
        raise ValueError("Landmark threshold requires the original source and its three-Treasure result")
    if count < 3:
        return ()
    return tuple(FrozenMap(child) for child in (children if card is not None else (treasure,)))

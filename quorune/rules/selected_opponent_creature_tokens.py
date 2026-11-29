"""One controller token batch counted over live, revalidated opponents."""
from collections.abc import Mapping

from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY, AnnouncedTargetCardinality
from .committed_quantity_followups import fixed_followup_capabilities
from .effect_shape_walkers import contains_aftermath_kind


CAPABILITY = "token.creation.selected_opponent_creature_count"
AMOUNT_KIND = "selected_opponent_creature_count"
_AMOUNT = FrozenMap({"kind": AMOUNT_KIND, "schema_version": 1})
_TARGET = FrozenMap({
    "zones": ["player"],
    "categories": ["player"],
    "player_relation": "opponent",
    "count_parameter": AnnouncedTargetCardinality(
        selection="up_to", parameter="any_number", schema_version=2,
    ).to_dict(),
})
_CREATURE_AMOUNT = PublicQueryAmountSpec(CharacteristicQuantitySpec(
    scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
))


def counted_opponent_creature_tokens(fixed_token):
    return {**fixed_token, "quantity": dict(_AMOUNT)}, thaw_value(_TARGET)


def uses_opponent_creature_token_count(value):
    return isinstance(value, Mapping) and value.get("kind") == AMOUNT_KIND


def _valid_amount(value):
    return (
        uses_opponent_creature_token_count(value)
        and type(value.get("schema_version")) is int
        and FrozenMap(value) == _AMOUNT
    )


def opponent_creature_token_dependencies(effects, target_schema):
    if len(effects) != 1 or not isinstance(target_schema, Mapping) or FrozenMap(target_schema) != _TARGET:
        return ()
    effect, = effects
    if (effect.get("op") != "create_token" or not _valid_amount(effect.get("quantity"))
            or not isinstance(effect.get("characteristics"), Mapping)
            or not str(effect["characteristics"].get("type_line", "")).startswith("Token Creature — ")
            or "tapped" in effect):
        return ()
    fixed = fixed_followup_capabilities({**effect, "quantity": 1})
    if not fixed:
        return ()
    return (CAPABILITY, ANY_NUMBER_TARGET_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY,
            "target.revalidate_resolution", *fixed)


def opponent_creature_token_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_aftermath_kind(program.effects, AMOUNT_KIND)):
        return ()
    required = opponent_creature_token_dependencies(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers
            or program.event_condition is not None or program.cost_schema is not None):
        raise ValueError("Counted creature tokens require the resolving spell and its original opponent target set")
    return required


def resolve_opponent_creature_token_count(host, value, item):
    from ..semantic_runtime.query_effect_amounts import resolve_public_query_amount

    if not _valid_amount(value) or item.context.get("targets_revalidated") is not True:
        raise ValueError("Counted creature tokens require the revalidated opponent slots")
    targets = tuple(target for target in item.targets if target is not None)
    active_seats = host.state.active_seats()
    if (any(type(target) is not str or target == item.controller or target not in active_seats
            for target in targets) or len(targets) != len(set(targets))):
        raise ValueError("Counted creature tokens have invalid opponent slots")
    amount = _CREATURE_AMOUNT.to_dict()
    return sum(resolve_public_query_amount(host, amount, item, query_player=target) for target in targets)

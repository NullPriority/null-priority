"""Closed result shapes for optional source transformation and its public condition."""

from collections.abc import Mapping

TRIGGERED_SOURCE_TRANSFORM_MECHANIC = "fixed-triggered-source-transform"
OPTIONAL_SOURCE_TRANSFORM_VERSION = 4
POST_SURVEIL_TRANSFORM_VERSION = 67


def uses_post_surveil_transform(effect):
    return (effect.get("op") == "apply_if_public_condition"
            and effect.get("schema_version") == POST_SURVEIL_TRANSFORM_VERSION)


def _post_surveil_graveyard_condition(condition):
    from .characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from .continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
    from .object_predicate import ObjectQuerySpec
    from .type_subtype_vocabulary import GRAVEYARD_CARD_TYPES

    quantity = condition.quantity
    query = quantity.query if quantity is not None else None
    if query is None or len(query.types_all) > 1 or set(query.types_all) - GRAVEYARD_CARD_TYPES:
        return False
    return condition == FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=condition.amount, schema_version=2,
        quantity=CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE, schema_version=2,
            query=ObjectQuerySpec(zones=("graveyard",), token=False, types_all=query.types_all),
        ),
    )


def _ordered_optional_transform():
    return {"op": "offer_optional_effect", "player": "$controller", "schema_version": OPTIONAL_SOURCE_TRANSFORM_VERSION,
            "effects": [{"op": "transform", "card": "$source.zone_object",
                         "expected_transform_count": "$source.transform_count"}]}


def post_surveil_transform_effect(condition):
    if not _post_surveil_graveyard_condition(condition):
        raise ValueError("Post-surveil transformation requires the resolving controller's exact public graveyard count")
    return {
        "op": "apply_if_public_condition", "schema_version": POST_SURVEIL_TRANSFORM_VERSION,
        "player": "$controller", "condition": condition.to_dict(), "effects": [_ordered_optional_transform()],
        "mechanic_ids": [TRIGGERED_SOURCE_TRANSFORM_MECHANIC, "fixed-optional-effect-choice"],
        "prefix_mechanic_ids": ["surveil"],
    }


def validate_post_surveil_transform(effect):
    from .continuous_conditions import FixedPublicStateConditionSpec
    from .replacement.immutable import FrozenMap

    condition = FixedPublicStateConditionSpec.from_dict(effect["condition"])
    expected = post_surveil_transform_effect(condition)
    actor = effect.get("player")
    children = effect.get("effects")
    if (type(effect.get("schema_version")) is not int or type(actor) is not str or not actor
            or not isinstance(children, (tuple, list)) or len(children) != 1 or not isinstance(children[0], Mapping)):
        raise ValueError("Post-surveil transformation requires one closed optional result for the resolving controller")
    if actor != "$controller":
        if actor.startswith("$"):
            raise ValueError("Post-surveil transformation requires the bound controller")
        optional_source_transform_child(children[0], player=actor, resolved=True)
        expected.update(player=actor, effects=children)
    if FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("Post-surveil transformation must preserve the exact ordered source instruction")
    # Run the original symbolic child again on the same resolving item. Its
    # v4 owner checks the sealed source identity and transform count before offering.
    return condition, (_ordered_optional_transform(),)


def optional_source_transform_child(wrapper, *, player, resolved=False):
    children = wrapper.get("effects")
    if (
        set(wrapper) != {"op", "player", "effects", "schema_version"}
        or wrapper["op"] != "offer_optional_effect"
        or wrapper["player"] != player
        or type(wrapper["schema_version"]) is not int
        or wrapper["schema_version"] != OPTIONAL_SOURCE_TRANSFORM_VERSION
        or not isinstance(children, (tuple, list))
        or len(children) != 1
        or not isinstance(children[0], Mapping)
    ):
        raise ValueError("Expected the versioned optional source transform")
    child = children[0]
    if set(child) != {"op", "card", "expected_transform_count"} or child["op"] != "transform":
        raise ValueError("Expected one original source transform")
    if resolved:
        ref, count = child["card"], child["expected_transform_count"]
        if (ref is not None and (type(ref) is not str or not ref)) or type(count) is not int or count < 0:
            raise ValueError("Expected the captured source and original transform count")
    elif child["card"] != "$source.zone_object" or child["expected_transform_count"] != "$source.transform_count":
        raise ValueError("Expected the original source and transform-count snapshot")
    return child

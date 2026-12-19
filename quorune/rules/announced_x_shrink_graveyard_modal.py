"""Closed choose-one profile sharing one announced X across shrink+life and 2X graveyard exile."""

from collections.abc import Mapping

from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from ..target_cardinality import (
    ANNOUNCED_TARGET_SET_CAPABILITY,
    AnnouncedTargetCardinality,
    bind_announced_target_schema,
)


SHRINK_GRAVEYARD_X_MODAL_MECHANIC = "announced-x-shrink-life-or-graveyard-exile-modal"
SHRINK_GRAVEYARD_X_MODAL_CAPABILITY = "choice.modal.announced_x_shrink_life_or_graveyard_exile"
SHRINK_MODE = "mode_1"
GRAVEYARD_EXILE_MODE = "mode_2"
DEPENDENCIES = (
    SHRINK_GRAVEYARD_X_MODAL_CAPABILITY,
    "choice.modal.fixed_one",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "life.change.effect",
    "resolution.effect_sequence.fixed_clauses",
    DECLARED_AMOUNT_CAPABILITY,
    ANNOUNCED_TARGET_SET_CAPABILITY,
    "resolution.effect.fixed_homogeneous_target_set",
    "card.exile.public_graveyard",
    "target.revalidate_resolution",
)


def shrink_graveyard_x_modal_schema() -> dict:
    return {
        "mode_count": 1,
        "modes": {
            SHRINK_MODE: {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "count": 1,
                "types_any": ["creature"],
                "effects": [
                    {
                        "op": "modify_stats_until_end_of_turn",
                        "card": "$target.0",
                        "power": CastXAmountSpec(coefficient=-1, schema_version=1).to_dict(),
                        "toughness": CastXAmountSpec(coefficient=-1, schema_version=1).to_dict(),
                    },
                    {
                        "op": "life",
                        "player": "$controller",
                        "delta": CastXAmountSpec(coefficient=1, schema_version=1).to_dict(),
                    },
                ],
                "mechanics": [
                    "declared-effect-amount",
                    "fixed-effect-clause-sequence",
                    "cr-611-continuous-effects",
                    "cr-115-targets",
                    "cr-119-life",
                ],
            },
            GRAVEYARD_EXILE_MODE: {
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "any",
                "count_parameter": AnnouncedTargetCardinality(
                    selection="up_to", parameter="x", schema_version=4, coefficient=2,
                ).to_dict(),
                "effects": [
                    {
                        "op": "exile_public_graveyard_targets",
                        "cards": "$targets",
                        "maximum_targets": CastXAmountSpec(coefficient=2, schema_version=2).to_dict(),
                        "announced_target_count": True,
                    },
                ],
                "mechanics": [
                    "exile",
                    "fixed-public-zone-move",
                    "cr-115-targets",
                    "mana-announced-target-set",
                    SHRINK_GRAVEYARD_X_MODAL_MECHANIC,
                ],
            },
        },
    }


def uses_shrink_graveyard_x_modal(schema) -> bool:
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    if not isinstance(modes, Mapping):
        return False
    return any(
        isinstance(mode, Mapping)
        and isinstance(mode.get("mechanics"), (list, tuple))
        and SHRINK_GRAVEYARD_X_MODAL_MECHANIC in mode["mechanics"]
        for mode in modes.values()
    )


def validate_shrink_graveyard_x_modal_schema(schema) -> None:
    expected = shrink_graveyard_x_modal_schema()
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    if (not isinstance(modes, Mapping)
            or tuple(modes) != (SHRINK_MODE, GRAVEYARD_EXILE_MODE)
            or type(schema.get("mode_count")) is not int
            or FrozenMap(schema) != FrozenMap(expected)):
        raise ValueError(
            "Announced-X shrink/life or 2X graveyard exile modal requires its exact closed branches"
        )
    shrink = modes[SHRINK_MODE]
    graveyard = modes[GRAVEYARD_EXILE_MODE]
    if type(shrink["count"]) is not int:
        raise ValueError("Shrink mode requires an exact integer target count")
    cardinality = AnnouncedTargetCardinality.from_dict(graveyard["count_parameter"])
    maximum = CastXAmountSpec.from_dict(graveyard["effects"][0]["maximum_targets"])
    if (cardinality.schema_version != 4 or cardinality.coefficient != 2
            or maximum.coefficient != 2 or graveyard["effects"][0]["announced_target_count"] is not True):
        raise ValueError("Graveyard exile mode requires its exact twice-X upper bound")
    for operand in (
        shrink["effects"][0]["power"],
        shrink["effects"][0]["toughness"],
        shrink["effects"][1]["delta"],
    ):
        CastXAmountSpec.from_dict(operand)


def bind_shrink_graveyard_x_modal_targets(schema, declared_x):
    validate_shrink_graveyard_x_modal_schema(schema)
    bound = thaw_value(FrozenMap(schema))
    bound["modes"][GRAVEYARD_EXILE_MODE] = bind_announced_target_schema(
        bound["modes"][GRAVEYARD_EXILE_MODE], declared_x,
    )
    return bound

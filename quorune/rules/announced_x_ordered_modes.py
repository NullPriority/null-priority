"""Closed choose-two profile sharing one announced X across four ordered modes."""

from collections.abc import Mapping

from ..fixed_token_production import fixed_token_player_target_schema, literal_token_name_version
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from ..standard_token_abilities import StandardTokenAbilityProfile
from ..target_cardinality import ANNOUNCED_TARGET_SET_CAPABILITY, AnnouncedTargetCardinality, bind_announced_target_schema
from .announced_mana_value_target import (
    ANNOUNCED_MANA_VALUE_LIMIT, ANNOUNCED_MANA_VALUE_TARGET_CAPABILITY,
    bind_announced_mana_value_limit, declare_announced_mana_value_limit,
)


ORDERED_X_MODAL_MECHANIC = "announced-x-ordered-player-and-exile-modes"
ORDERED_X_MODAL_CAPABILITY = "choice.modal.announced_x_ordered_player_and_exile"
ORDERED_X_MODAL_DEPENDENCIES = (
    ORDERED_X_MODAL_CAPABILITY, "choice.modal.fixed_nonrepeating", DECLARED_AMOUNT_CAPABILITY,
    "token.creation.fixed_definition", "mana.activated.fixed_output", "library.scry.fixed_controller",
    "zone.draw.library_to_hand", "permanent.exile.effect", ANNOUNCED_MANA_VALUE_TARGET_CAPABILITY,
    "target.permanent.characteristic_predicate", "target.revalidate_resolution", "card.exile.public_graveyard",
    "resolution.effect.fixed_homogeneous_target_set", ANNOUNCED_TARGET_SET_CAPABILITY,
)
CREATURE_EXILE_MODE = "mode_3"
GRAVEYARD_EXILE_MODE = "mode_4"
MODE_TARGET = "target"
MODE_SCALAR_REF = "$target_group.target.0"
GRAVEYARD_CARDINALITY = AnnouncedTargetCardinality(selection="up_to")


def _mode(target, effects, mechanics):
    return {
        "group_scope": "mode", "groups": [{"id": MODE_TARGET, **target}],
        "effects": list(effects), "mechanics": list(mechanics),
    }


def ordered_x_modal_schema():
    amount = CastXAmountSpec().to_dict()
    creature = declare_announced_mana_value_limit({
        "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
        "count": 1, "mana_value_max": 0,
    })
    graveyard = {
        "zones": ["graveyard"], "categories": ["card"], "owner_relation": "any",
        "count_parameter": GRAVEYARD_CARDINALITY.to_dict(),
    }
    return {"mode_count": 2, "min_modes": 2, "max_modes": 2, "modes": {
        "mode_1": _mode(fixed_token_player_target_schema("any"), ({
            "op": "create_token", "controller": MODE_SCALAR_REF, "quantity": amount, "name": "Eldrazi Spawn Token",
            "characteristics": {
                "type_line": "Token Creature — Eldrazi Spawn", "colors": [], "power": "0", "toughness": "1",
                "literal_token_name_version": 1,
                "activated_ability_profile": StandardTokenAbilityProfile.SAC_COLORLESS_MANA.value,
                "display_text": "Sacrifice this token: Add {C}.",
            },
        },), ("fixed-token-production", "declared-effect-amount", "cr-115-targets")),
        "mode_2": _mode(fixed_token_player_target_schema("any"), (
            {"op": "scry", "player": MODE_SCALAR_REF, "count": amount},
            {"op": "draw", "player": MODE_SCALAR_REF, "count": 1},
        ), ("scry", "cr-121-drawing-a-card", "declared-effect-amount", "cr-115-targets")),
        CREATURE_EXILE_MODE: _mode(creature, ({"op": "exile_permanent", "card": MODE_SCALAR_REF},),
                                  ("exile", "cr-115-targets")),
        GRAVEYARD_EXILE_MODE: _mode(graveyard, ({
            "op": "exile_public_graveyard_targets", "cards": "$target_group.target",
            "maximum_targets": amount, "announced_target_count": True,
        },), ("exile", "fixed-public-zone-move", "cr-115-targets",
              "mana-announced-target-set", ORDERED_X_MODAL_MECHANIC)),
    }}


def uses_ordered_x_modal(schema):
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    if not isinstance(modes, Mapping):
        return False
    for mode in modes.values():
        if not isinstance(mode, Mapping):
            continue
        mechanics = mode.get("mechanics", ())
        if isinstance(mechanics, (list, tuple)) and ORDERED_X_MODAL_MECHANIC in mechanics:
            return True
    return False


def validate_ordered_x_modal_schema(schema):
    expected = ordered_x_modal_schema()
    if (tuple(schema.get("modes", ())) != tuple(expected["modes"])
            or FrozenMap(schema) != FrozenMap(expected)):
        raise ValueError("Announced-X choose-two modes require their exact independent target and result bindings")
    for field in ("mode_count", "min_modes", "max_modes"):
        if type(schema[field]) is not int:
            raise ValueError("Announced-X choose-two requires exact integer mode counts")
    for mode_id, mode in schema["modes"].items():
        original = expected["modes"][mode_id]
        target, = mode["groups"]
        reference, = original["groups"]
        if "count" in reference and type(target["count"]) is not int:
            raise ValueError("Announced-X choose-two requires exact integer target counts")
        if "count_parameter" in target:
            AnnouncedTargetCardinality.from_dict(target["count_parameter"])
        if ANNOUNCED_MANA_VALUE_LIMIT in target:
            bind_announced_mana_value_limit({k: v for k, v in thaw_value(target).items() if k != "id"}, 0)
        for effect in mode["effects"]:
            for field in ("quantity", "count", "maximum_targets"):
                argument = effect.get(field)
                if isinstance(argument, Mapping):
                    CastXAmountSpec.from_dict(argument)
                elif field in effect and type(argument) is not int:
                    raise ValueError("Announced-X effects require exact integer amounts")
            if effect["op"] == "create_token":
                literal_token_name_version(effect["characteristics"])
        if mode_id == GRAVEYARD_EXILE_MODE and mode["effects"][0]["announced_target_count"] is not True:
            raise ValueError("The graveyard mode requires its exact announced upper bound")


def bind_ordered_x_modal_targets(schema, x, *, unbounded_quote=False, target_limit=0):
    validate_ordered_x_modal_schema(schema)
    x = 0 if x is None else x
    bound = thaw_value(FrozenMap(schema))
    modes = bound["modes"]
    creature = modes[CREATURE_EXILE_MODE]["groups"][0].copy()
    group_id = creature.pop("id")
    creature = bind_announced_mana_value_limit(creature, x)
    if unbounded_quote:
        creature.pop("mana_value_max")
    modes[CREATURE_EXILE_MODE]["groups"][0] = {"id": group_id, **creature}
    graveyard = modes[GRAVEYARD_EXILE_MODE]["groups"][0]
    modes[GRAVEYARD_EXILE_MODE]["groups"][0] = bind_announced_target_schema(
        graveyard, target_limit if unbounded_quote else x,
    )
    return bound

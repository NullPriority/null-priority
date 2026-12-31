"""The closed battlefield activation that redirects the next one damage."""

from collections.abc import Mapping

from ..compiler.direct_target import DirectPermanentTargetSpec
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects
from .rdup_4_common import has_fixed_mana_price, is_closed_redirection_program, matching_activation_catalog


FINITE_DAMAGE_REDIRECTION_CAPABILITY = "damage.redirection.next_point_to_controlled_creature"
PAID_DAMAGE_REDIRECTION_CAPABILITY = "damage.redirection.next_point_paid"
FINITE_DAMAGE_REDIRECTION_MECHANIC = "fixed-next-point-damage-redirection"
FINITE_DAMAGE_REDIRECTION_TEMPLATE = "fixed-next-point-damage-redirection-v1"
_ANY_TARGET_PREDICATE = "player_or_creature_or_planeswalker"


def finite_damage_redirection_instruction(
    *, subject: str = "$source", destination: str = "$target.0", maximum_damage: int = 1,
):
    if subject not in {"$source", "$attached", "$target.0"}:
        raise ValueError("One-point damage redirection requires a closed subject")
    if destination not in {"$target.0", "$source", "$controller"}:
        raise ValueError("One-point damage redirection requires a closed destination")
    if type(maximum_damage) is not int or maximum_damage != 1:
        raise ValueError("One-point damage redirection requires maximum_damage == 1")
    return {
        "op": "create_damage_redirection",
        "source": "$source",
        "subject": subject,
        "destination": destination,
        "maximum_damage": maximum_damage,
    }


def finite_damage_redirection_target():
    return DirectPermanentTargetSpec(
        types_any=("creature",), controller_relation="you",
    ).to_target_schema()


def finite_damage_redirection_any_creature_target():
    return DirectPermanentTargetSpec(types_any=("creature",)).to_target_schema()


def finite_damage_redirection_legendary_creature_you_control_target():
    return DirectPermanentTargetSpec(
        types_any=("creature",), supertypes_any=("legendary",), controller_relation="you",
    ).to_target_schema()


def finite_damage_redirection_white_creature_target():
    return DirectPermanentTargetSpec(
        types_any=("creature",), colors_any=("W",),
    ).to_target_schema()


def finite_damage_redirection_any_target():
    return {
        "zones": ["player", "battlefield"],
        "categories": ["player", "permanent"],
        "predicate": _ANY_TARGET_PREDICATE,
        "count": 1,
    }


def _allowed_finite_damage_redirection_shapes():
    return (
        (
            {"text": "{0}", "generic": 0, "white": 0},
            finite_damage_redirection_instruction(subject="$source", destination="$target.0"),
            finite_damage_redirection_target(),
        ),
        (
            {"text": "{1}{W}", "generic": 1, "white": 1},
            finite_damage_redirection_instruction(subject="$source", destination="$target.0"),
            finite_damage_redirection_any_creature_target(),
        ),
        (
            {"text": "{1}{W}", "generic": 1, "white": 1},
            finite_damage_redirection_instruction(subject="$source", destination="$target.0"),
            finite_damage_redirection_any_target(),
        ),
        (
            {"text": "{1}{W}", "generic": 1, "white": 1},
            finite_damage_redirection_instruction(subject="$attached", destination="$target.0"),
            finite_damage_redirection_any_target(),
        ),
        (
            {"text": "{1}", "generic": 1, "white": 0},
            finite_damage_redirection_instruction(subject="$target.0", destination="$controller"),
            finite_damage_redirection_legendary_creature_you_control_target(),
        ),
        (
            {"text": "{W}", "generic": 0, "white": 1},
            finite_damage_redirection_instruction(subject="$target.0", destination="$source"),
            finite_damage_redirection_white_creature_target(),
        ),
    )


def uses_finite_damage_redirection(effect):
    return (effect.get("op") == "create_damage_redirection" and "maximum_damage" in effect
            and "grantor_owned_redirect" not in effect)


def finite_damage_redirection_node_capabilities(*, effects, target_schema, mechanics, active_zone, cost):
    if (
        FINITE_DAMAGE_REDIRECTION_MECHANIC not in mechanics
        or active_zone != "battlefield"
        or len(effects) != 1
        or type(effects[0].get("maximum_damage")) is not int
        or not isinstance(target_schema, Mapping)
        or type(target_schema.get("count")) is not int
    ):
        return ()
    raw_target = thaw_value(target_schema)
    raw_effect = thaw_value(effects[0])
    for price, instruction, schema in _allowed_finite_damage_redirection_shapes():
        if (
            has_fixed_mana_price(cost, **price)
            and raw_target == schema
            and raw_effect == instruction
        ):
            authority = (PAID_DAMAGE_REDIRECTION_CAPABILITY if price["generic"] or price["white"]
                         else FINITE_DAMAGE_REDIRECTION_CAPABILITY)
            return (authority, "target.revalidate_resolution")
    return ()


def finite_damage_redirection_runtime_dependencies(program):
    if (
        FINITE_DAMAGE_REDIRECTION_MECHANIC not in program.coverage
        and not {FINITE_DAMAGE_REDIRECTION_CAPABILITY, PAID_DAMAGE_REDIRECTION_CAPABILITY}.intersection(
            program.capability_dependencies
        )
        and not any(uses_finite_damage_redirection(effect) for effect in
                    nested_effects((*program.effects, *program.handlers)))
    ):
        return ()
    required = finite_damage_redirection_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost=program.cost_schema,
    )
    if (
        not required or program.event != "activate" or not program.ability_id.startswith("ability:")
        or program.event_condition is not None or not matching_activation_catalog(program)
    ):
        raise ValueError("One-point damage redirection requires the complete battlefield activation")
    return required


def is_closed_finite_damage_redirection(program):
    return is_closed_redirection_program(program, finite_damage_redirection_runtime_dependencies)

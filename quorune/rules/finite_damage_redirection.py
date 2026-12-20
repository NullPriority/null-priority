"""The closed battlefield activation that redirects the next one damage."""

from ..compiler.direct_target import DirectPermanentTargetSpec
from .effect_shape_walkers import nested_effects
from .rdup_4_common import has_fixed_mana_price, is_closed_redirection_program, matching_activation_catalog


FINITE_DAMAGE_REDIRECTION_CAPABILITY = "damage.redirection.next_point_to_controlled_creature"
FINITE_DAMAGE_REDIRECTION_MECHANIC = "fixed-next-point-damage-redirection"
FINITE_DAMAGE_REDIRECTION_TEMPLATE = "fixed-next-point-damage-redirection-v1"


def finite_damage_redirection_instruction():
    return {
        "op": "create_damage_redirection",
        "source": "$source",
        "subject": "$source",
        "destination": "$target.0",
        "maximum_damage": 1,
    }


def finite_damage_redirection_target():
    return DirectPermanentTargetSpec(
        types_any=("creature",), controller_relation="you",
    ).to_target_schema()


def uses_finite_damage_redirection(effect):
    return (effect.get("op") == "create_damage_redirection" and "maximum_damage" in effect
            and "grantor_owned_redirect" not in effect)


def finite_damage_redirection_node_capabilities(*, effects, target_schema, mechanics, active_zone, cost):
    if (
        FINITE_DAMAGE_REDIRECTION_MECHANIC in mechanics
        and active_zone == "battlefield"
        and has_fixed_mana_price(cost, text="{0}", generic=0, white=0)
        and target_schema == finite_damage_redirection_target()
        and type(target_schema["count"]) is int
        and tuple(effects) == (finite_damage_redirection_instruction(),)
        and type(effects[0]["maximum_damage"]) is int
    ):
        return (FINITE_DAMAGE_REDIRECTION_CAPABILITY, "target.revalidate_resolution")
    return ()


def finite_damage_redirection_runtime_dependencies(program):
    if (
        FINITE_DAMAGE_REDIRECTION_MECHANIC not in program.coverage
        and FINITE_DAMAGE_REDIRECTION_CAPABILITY not in program.capability_dependencies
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

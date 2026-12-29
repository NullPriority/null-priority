"""Compile the complete fixed one-point redirection body."""

from ..rules.finite_damage_redirection import (
    FINITE_DAMAGE_REDIRECTION_CAPABILITY,
    FINITE_DAMAGE_REDIRECTION_MECHANIC,
    FINITE_DAMAGE_REDIRECTION_TEMPLATE,
    finite_damage_redirection_any_creature_target,
    finite_damage_redirection_any_target,
    finite_damage_redirection_instruction,
    finite_damage_redirection_node_capabilities,
    finite_damage_redirection_target,
    uses_finite_damage_redirection,
)
from .dependency_gate import DependencyGate, explicit_capabilities_gate


_BODY_SPECS = {
    (
        "the next 1 damage that would be dealt to this creature this turn "
        "is dealt to target creature you control instead"
    ): ("$source", finite_damage_redirection_target),
    (
        "the next 1 damage that would be dealt to this creature this turn "
        "is dealt to target creature instead"
    ): ("$source", finite_damage_redirection_any_creature_target),
    (
        "the next 1 damage that would be dealt to this creature this turn "
        "is dealt to any target instead"
    ): ("$source", finite_damage_redirection_any_target),
    (
        "the next 1 damage that would be dealt to enchanted creature this turn "
        "is dealt to any target instead"
    ): ("$attached", finite_damage_redirection_any_target),
}


def finite_damage_redirection_template(text):
    spec = _BODY_SPECS.get(text.strip().removesuffix(".").casefold())
    if spec is None:
        return None
    subject, target_factory = spec
    return (
        FINITE_DAMAGE_REDIRECTION_TEMPLATE,
        (finite_damage_redirection_instruction(subject=subject),),
        target_factory(),
        (FINITE_DAMAGE_REDIRECTION_MECHANIC,),
    )


def finite_damage_redirection_gate(*, effects, active_zone, cost_schema, target_schema, mechanics,
                                   capability_registry, capability_profile):
    if not any(uses_finite_damage_redirection(effect) for effect in effects):
        return None
    required = finite_damage_redirection_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics, active_zone=active_zone, cost=cost_schema,
    )
    if not required:
        return DependencyGate(blockers=(f"capability:{FINITE_DAMAGE_REDIRECTION_CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )

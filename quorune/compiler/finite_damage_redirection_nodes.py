"""Compile the complete fixed one-point redirection body."""

from ..rules.finite_damage_redirection import (
    FINITE_DAMAGE_REDIRECTION_CAPABILITY,
    FINITE_DAMAGE_REDIRECTION_MECHANIC,
    FINITE_DAMAGE_REDIRECTION_TEMPLATE,
    finite_damage_redirection_any_creature_target,
    finite_damage_redirection_any_target,
    finite_damage_redirection_instruction,
    finite_damage_redirection_legendary_creature_you_control_target,
    finite_damage_redirection_node_capabilities,
    finite_damage_redirection_target,
    finite_damage_redirection_white_creature_target,
    uses_finite_damage_redirection,
)
from .dependency_gate import DependencyGate, explicit_capabilities_gate


_BODY_SPECS = {
    (
        "the next 1 damage that would be dealt to this creature this turn "
        "is dealt to target creature you control instead"
    ): ("$source", "$target.0", finite_damage_redirection_target),
    (
        "the next 1 damage that would be dealt to this creature this turn "
        "is dealt to target creature instead"
    ): ("$source", "$target.0", finite_damage_redirection_any_creature_target),
    (
        "the next 1 damage that would be dealt to this creature this turn "
        "is dealt to any target instead"
    ): ("$source", "$target.0", finite_damage_redirection_any_target),
    (
        "the next 1 damage that would be dealt to enchanted creature this turn "
        "is dealt to any target instead"
    ): ("$attached", "$target.0", finite_damage_redirection_any_target),
    (
        "the next 1 damage that would be dealt to target legendary creature you control this turn "
        "is dealt to you instead"
    ): ("$target.0", "$controller", finite_damage_redirection_legendary_creature_you_control_target),
    (
        "the next 1 damage that would be dealt to target white creature this turn "
        "is dealt to this creature instead"
    ): ("$target.0", "$source", finite_damage_redirection_white_creature_target),
}


def finite_damage_redirection_template(text, *, source_name: str = ""):
    normalized = text.strip().removesuffix(".")
    if source_name:
        from ..rules.source_references import SourceReferenceSpec
        import re
        pattern = SourceReferenceSpec(source_name).regex_pattern
        normalized = re.sub(rf"\b(?:{pattern})\b", "this creature", normalized, flags=re.I)
    spec = _BODY_SPECS.get(normalized.casefold())
    if spec is None:
        return None
    subject, destination, target_factory = spec
    return (
        FINITE_DAMAGE_REDIRECTION_TEMPLATE,
        (finite_damage_redirection_instruction(subject=subject, destination=destination),),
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

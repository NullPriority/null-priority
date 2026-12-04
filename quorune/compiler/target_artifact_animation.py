"""Compile the complete temporary and indefinite target artifact instructions."""

from ..rules.target_artifact_animation import compiled_artifact_animation


_TEMPORARY = (
    "until end of turn, target noncreature artifact you control becomes an artifact creature and gains flying. "
    "if it's not a vehicle, it has base power and toughness 1/1 until end of turn."
)
_INDEFINITE = (
    "you may have target noncreature artifact you control become a 0/0 artifact creature. "
    "if you do, put four +1/+1 counters on it."
)


def reviewed_target_artifact_animation(text):
    normalized = " ".join(text.casefold().replace("’", "'").split())
    if normalized == _TEMPORARY:
        return compiled_artifact_animation()
    if normalized == _INDEFINITE:
        return compiled_artifact_animation(indefinite=True)
    return None


def target_artifact_animation_gate(*, effects, target_schema, mechanics, active_zone,
                                   capability_registry, capability_profile, **scope):
    from ..rules.target_artifact_animation import CAPABILITY, MECHANIC, node_capabilities
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    if MECHANIC not in mechanics:
        return None
    required = node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if not required or active_zone != "battlefield":
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                      capability_profile=capability_profile)

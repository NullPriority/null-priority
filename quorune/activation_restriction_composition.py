from __future__ import annotations

"""Conjunction of independently closed activation instructions."""

from .native_rules import native


TWICE_PER_TURN_RESTRICTION = "activate no more than twice each turn."


def compound_activation_restriction(text, *, source_name=None):
    from .activation_condition_model import ActivationRestrictionSpec, activation_restriction_spec

    parts = native.compound_activation_parts(text)
    if parts is None:
        return None
    parsed = native.read_compound_activation(tuple(
        activation_restriction_spec(part, source_name=source_name) for part in parts
    ))
    if parsed is None:
        return None
    sorcery_speed, limit, conditions = parsed
    return ActivationRestrictionSpec(sorcery_speed=sorcery_speed, activation_limit=limit, conditions=tuple(conditions))


def activation_restriction_from_effect(text, *, source_name=None):
    from .activation_condition_model import ActivationRestrictionSpec, activation_restriction_spec
    from .activation_usage import ActivationLimit

    matched = native.compiled_activation_restriction_suffix(" ".join(text.casefold().split()))
    if matched is None:
        return None
    kind, payload = matched
    if kind == "twice":
        return ActivationRestrictionSpec(activation_limit=ActivationLimit.TWICE_PER_TURN)
    return activation_restriction_spec(payload, source_name=source_name)

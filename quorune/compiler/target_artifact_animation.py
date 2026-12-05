"""Stable compiler admission signatures for native ordered target animation."""

from ..native_rules import native


_compiler = native.TargetAnimation


def reviewed_target_artifact_animation(text):
    return _compiler.compiler_template(text)


def target_artifact_animation_gate(*, effects, target_schema, mechanics, active_zone,
                                   capability_registry, capability_profile, **scope):
    return _compiler.compiler_gate(effects, target_schema, mechanics, active_zone,
                                   capability_registry, capability_profile)

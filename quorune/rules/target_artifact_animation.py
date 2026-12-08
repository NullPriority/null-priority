"""Stable wire vocabulary and native target animation host adapters."""

from ..native_rules import native


FIELD = "target_artifact_animation"
CAPABILITY = "continuous.resolution.target_artifact_animation"
MECHANIC = "fixed-target-artifact-animation"
TEMPORARY_TEMPLATE = "temporary-target-artifact-animation-with-vehicle-exception-v1"
INDEFINITE_TEMPLATE = "optional-indefinite-target-artifact-animation-and-counters-v1"
ENCHANTMENT_TEMPLATE = "indefinite-controlled-enchantment-mana-value-animation-v1"
ENCHANTMENT_CAPABILITY = "continuous.resolution.target_mana_value_enchantment_animation"
TEMPORARY_STAGES = ("temporary_flying", "temporary_nonvehicle_base")
INDEFINITE_STAGE = "indefinite_zero"
ENCHANTMENT_STAGE = "indefinite_enchantment_mana_value"
_runtime = native.TargetAnimation


def compiled_artifact_animation(*, indefinite=False):
    return _runtime.compiled(INDEFINITE_STAGE if indefinite else TEMPORARY_STAGES[0])


def node_capabilities(*, effects, target_schema, mechanic_ids):
    return _runtime.node_capabilities(effects, target_schema, mechanic_ids)


def program_dependencies(program):
    return _runtime.program_dependencies(program)


def apply_target_artifact_animation(host, effect, *, actor, reason):
    return _runtime.apply(host, effect, actor, reason)

from __future__ import annotations

"""Compile the closed untargeted source-power permanent search."""

from ..native_rules import native
from ..rules.source_power_legendary_search import (
    CAPABILITY, DEPENDENCIES, MECHANIC, is_source_power_search_shape, source_power_search_template,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .dependency_gate import DependencyGate, explicit_capabilities_gate


def source_power_legendary_search(ability, text, *, source_name):
    if ability.zones != ("battlefield",) or ability.mana_ability:
        return None
    subject = native.source_power_legendary_search_subject(text)
    if subject is None or not (source_self_permanent_type(subject) or SourceReferenceSpec(source_name).matches(subject)):
        return None
    return source_power_search_template()


def source_power_legendary_search_gate(**scope):
    if MECHANIC not in scope["mechanics"]:
        return None
    if not is_source_power_search_shape(scope["effects"], scope["target_schema"], scope["active_zone"]):
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(DEPENDENCIES, capability_registry=scope["capability_registry"],
                                     capability_profile=scope["capability_profile"])

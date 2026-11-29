"""Pair a supported Class level trigger with its recipient-only ability."""

from dataclasses import replace

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from ..rules.granted_land_animation import (
    GRANT_DEPENDENCIES, GRANT_TEMPLATE, LAND_COUNT_TEXT, LEVEL_CONDITION, LEVEL_EVENT, MECHANIC,
    PARENT_DEPENDENCIES, PARENT_TEMPLATE,
    GrantedLandAnimation, animation_target_schema, land_count_descriptor,
)
from ..static_component_scope import GRANTED_STATIC_CHARACTERISTIC_EVENT
from .attached_granted_ability_nodes import GRANTED_STATIC_ABILITY_KIND, attached_granted_program_ability_id
from .dependency_gate import explicit_capabilities_gate
from .fixed_public_event_trigger_bindings import _class_level_spec
from .ir_model import OracleNode, SourceSpan


_BODY = f'target land you control becomes a creature with haste and "{LAND_COUNT_TEXT}" It\'s still a land.'


def lower_class_land_animation(node, *, oracle_id, face_id, registry, profile, residuals):
    binding = _class_level_spec(node.text.replace("’", "'"))
    if (binding is None or binding.body.casefold() != _BODY.casefold()
            or FrozenMap(binding.condition or {}) != LEVEL_CONDITION or not node.residual_ids):
        return None
    parent = explicit_capabilities_gate(PARENT_DEPENDENCIES, capability_registry=registry, capability_profile=profile)
    grant = explicit_capabilities_gate(GRANT_DEPENDENCIES, capability_registry=registry, capability_profile=profile)
    if any(gate.blockers or gate.closure is None for gate in (parent, grant)):
        return None
    child_id = f"{node.node_id}:quoted-ability:1"
    ability_id = attached_granted_program_ability_id(
        kind=GRANTED_STATIC_ABILITY_KIND, face_id=face_id, line=node.span.line, node_id=child_id,
    )
    form = GrantedLandAnimation(f"{oracle_id}:{ability_id}")
    start = node.span.start + node.text.index('"') + 1
    child = OracleNode(
        node_id=child_id, kind=GRANTED_STATIC_ABILITY_KIND, text=node.text.split('"')[1],
        span=SourceSpan(start, start + len(LAND_COUNT_TEXT), node.span.line),
        active_zone="battlefield", event=GRANTED_STATIC_CHARACTERISTIC_EVENT,
        handlers=(land_count_descriptor(),), lowerable=True, exact=True, template_id=GRANT_TEMPLATE,
        capability_dependencies=grant.capabilities, capability_closure=grant.closure.reachable,
        capability_profile=grant.closure.profile, capability_fingerprint=grant.closure.fingerprint,
    )
    residuals[:] = [residual for residual in residuals if residual.residual_id not in node.residual_ids]
    return (
        replace(node,
            kind="triggered_ability", event=LEVEL_EVENT, active_zone="battlefield",
            event_condition=dict(LEVEL_CONDITION), target_schema=animation_target_schema(),
            lowerable=True, exact=True, template_id=PARENT_TEMPLATE, residual_ids=(),
            effects=(form.effect(),), runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=(MECHANIC, "cr-611-continuous-effects", "cr-115-targets", "haste"),
            capability_dependencies=parent.capabilities, capability_closure=parent.closure.reachable,
            capability_profile=parent.closure.profile, capability_fingerprint=parent.closure.fingerprint,
        ),
        child,
    )

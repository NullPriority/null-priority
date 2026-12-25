"""Compile the exact printed source-entry-or-attack Assimilate ability."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
native_borg_assimilation_line = native.native_borg_assimilation_line
from ..rules.borg_assimilation import DEPENDENCIES, TEMPLATE, pair, condition, effect, target_schema
from .gated_node import build_gated_triggered_node

def node(*,node_id,line,material_line,span,oracle_id,face_id,capability_registry,capability_profile,residuals):
    if not native_borg_assimilation_line(' '.join(material_line.split())):return None
    binding=pair(oracle_id,face_id,span.line)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event='permanent.enter',
        reason='Assimilation needs its exact linked exile and entry form',
        template_id=TEMPLATE, effects=(effect(binding),),
        event_condition=condition(), target_schema=target_schema(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-115-targets'),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'fixed_multi_event_subscription'),
    )

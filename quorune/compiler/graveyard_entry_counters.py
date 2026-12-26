"""Compile the exact source-bound grouped graveyard-origin entry result."""
from ..native_rules import native
native_graveyard_creature_entry_counter = native.native_graveyard_creature_entry_counter
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.source_references import SourceReferenceSpec
from ..rules.graveyard_entry_counters import DEPENDENCIES,TEMPLATE,condition,effect
from .gated_node import build_gated_triggered_node


def graveyard_entry_counter_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    source=native_graveyard_creature_entry_counter(' '.join(material_line.split()))
    if source is None or not SourceReferenceSpec(card_name).matches(source):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='permanent.enter',
        reason='Graveyard creature entries require their committed group and original source counters',
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-122-counters'),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'one_or_more_event_batch'),
    )

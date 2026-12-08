"""Compile the exact source-bound grouped graveyard-origin entry result."""
from _quorune_rules_native import native_graveyard_creature_entry_counter
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.source_references import SourceReferenceSpec
from ..rules.graveyard_entry_counters import DEPENDENCIES,TEMPLATE,condition,effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def graveyard_entry_counter_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    source=native_graveyard_creature_entry_counter(' '.join(material_line.split()))
    if source is None or not SourceReferenceSpec(card_name).matches(source):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Graveyard creature entries require their committed group and original source counters',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='permanent.enter',event_condition=condition(),effects=(effect(),),lowerable=True,exact=not blocked,
        template_id=TEMPLATE,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,'one_or_more_event_batch'),
        mechanics=('cr-603-handling-triggered-abilities','cr-122-counters'),residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)

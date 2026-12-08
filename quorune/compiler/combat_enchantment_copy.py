"""Exact combat-damage optional copy with result-use limit."""
from _quorune_rules_native import native_combat_enchantment_copy_trigger
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.source_references import SourceReferenceSpec
from ..rules.combat_enchantment_copy import DEPENDENCIES, EVENT, LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND, TEMPLATE, condition, effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def combat_enchantment_copy_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    source=native_combat_enchantment_copy_trigger(' '.join(material_line.split()))
    if source is None or not SourceReferenceSpec(card_name).matches(source):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Combat copy requires its actual enchanted dealer, once-only result and untargeted token owner',
        blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event=EVENT,event_condition=condition(),effects=(effect(),),lowerable=True,exact=not blocked,
        template_id=TEMPLATE,trigger_limit={"schema_version": LIMIT_VERSION, "kind": OPTIONAL_RESULT_LIMIT_KIND},
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,'fixed_typed_event_effect_trigger'),
        mechanics=('cr-603-handling-triggered-abilities','cr-111-tokens','cr-707-copying-objects'),
        residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)

"""Compile the exact postcombat life-loss private selection."""
from _quorune_rules_native import native_florian_look_trigger
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.florian_top_selection import DEPENDENCIES,TEMPLATE,condition,effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def florian_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_florian_look_trigger(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='The life-loss window needs public history, private selection and the original exile permission',
        blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='step.begin',event_condition=condition(),effects=(effect(),),lowerable=True,exact=not blocked,
        template_id=TEMPLATE,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=('cr-603-handling-triggered-abilities','fixed-library-selection'),
        residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)

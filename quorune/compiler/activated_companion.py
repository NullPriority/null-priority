"""Exact companion requirement lowered as non-executable setup authority."""
from ..rules.activated_companion import CAPABILITY, EVENT, TEMPLATE, companion_template
from .dependency_gate import explicit_capability_gate
from .ir_model import OracleNode, append_residual


def activated_companion_node(*,record,node_id,line,material_line,span,capability_registry,capability_profile,residuals,**_unused):
    if companion_template(material_line) != TEMPLATE:return None
    if capability_profile not in {'commander_duel','commander_review'}:
        residual=append_residual(residuals,kind='dependency_contract',text=line,span=span,
            reason='This companion setup role is represented only in Commander profiles.',blockers=('Commander companion profile',))
        return OracleNode(node_id=node_id,kind='keyword_ability',text=line,span=span,active_zone='all',event=EVENT,
            lowerable=False,exact=False,template_id=TEMPLATE,mechanics=('companion',),residual_ids=(residual,))
    gate=explicit_capability_gate(CAPABILITY,capability_registry=capability_registry,capability_profile=capability_profile)
    residual_ids=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Companion requires its starting-deck qualification and special-action owners.',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='keyword_ability',text=line,span=span,active_zone='all',event=EVENT,
        lowerable=True,exact=not residual_ids,template_id=TEMPLATE,mechanics=('companion',),residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,capability_fingerprint=closure.fingerprint if closure else None)

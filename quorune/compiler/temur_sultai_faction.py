"""Lower faction branches only with their complete original source choice."""
from _quorune_rules_native import native_temur_sultai_faction_family
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.temur_sultai_faction import ENTRY_DEPS,MILL_DEPS,LAND_DEPS,entry,condition,mill,target,land
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual
from .static_runtime_nodes import runtime_handler_node

ENTRY='as this enchantment enters, choose temur or sultai.'
TEMUR='• temur — whenever you cast an instant or sorcery spell, target player mills four cards.'
SULTAI='• sultai — you may play lands from your graveyard.'


def face_compiler(fallback,source):
    if len(source)!=3 or not native_temur_sultai_faction_family(*source):return fallback
    def compile_ability(**fields):
        line=' '.join(fields['line'].casefold().split())
        if line not in (TEMUR,SULTAI):return fallback(**fields)
        names=('node_id','line','span','capability_registry','capability_profile','residuals')
        args={key:fields[key] for key in names}
        if line==SULTAI:
            return runtime_handler_node(**args,compiled=('faction-sultai-graveyard-land-v1',land(),LAND_DEPS),
                kind='static_ability',event=land()['event'],dependency_reason='Land play requires its current Sultai choice')
        gate=explicit_capabilities_gate(MILL_DEPS,capability_registry=args['capability_registry'],capability_profile=args['capability_profile'])
        residual=(append_residual(args['residuals'],kind='dependency_contract',text=args['line'],span=args['span'],
            reason='The Temur branch requires its entry choice and targeted mill',blockers=gate.blockers),) if gate.blockers else ()
        closure=gate.closure
        return OracleNode(node_id=args['node_id'],kind='triggered_ability',text=args['line'],span=args['span'],
            active_zone='battlefield',event='spell.cast',event_condition=condition(),effects=(mill(),),target_schema=target(),
            lowerable=True,exact=not residual,template_id='faction-temur-cast-target-mill-v1',
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),mechanics=('cr-603-handling-triggered-abilities','cr-115-targets'),
            residual_ids=residual,capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None)
    return compile_ability

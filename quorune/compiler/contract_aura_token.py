"""Build the attached Contract token and its independently admitted child trigger."""
from dataclasses import replace
from functools import partial
from ..native_rules import native
native_contract_token_trigger_source = native.native_contract_token_trigger_source
from ..rules.source_references import SourceReferenceSpec
from ..rules.contract_aura_token import ATTACK_DEPS, TOKEN_CAP, TOKEN_DEPS, attack_template, token, target
from .attached_granted_ability_nodes import attached_granted_ability_plan
from .fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from .ir_model import OracleNode
from .typed_token_ability_nodes import _outer_nodes

_CREATION='create a white aura enchantment token named contract attached to target creature an opponent controls.'
_QUOTED=("Whenever enchanted creature attacks, it gets +2/+0 until end of turn if it's attacking one of your opponents. "
         'Otherwise, its controller loses 2 life.')


def contract_token_nodes(*,record,face_id,node_id,line,material_line,span,source_name,effect_template,keywords,
        printed_card_types,source_attachment_relation,trusted_mechanics,capability_registry,capability_profile,
        compile_inner,trigger_node,grant_effect_templates):
    subject=native_contract_token_trigger_source(' '.join(material_line.split()))
    if subject is None or not SourceReferenceSpec(source_name).matches(subject) or capability_registry is None:return None
    child_id=f'{node_id}:token-ability:1'
    underlying=trigger_node.func if isinstance(trigger_node,partial) else trigger_node
    bound=dict(trigger_node.keywords or {}) if isinstance(trigger_node,partial) else {}
    attack = fixed_counter_trigger_binding(_QUOTED, card_name="Contract")
    if attack is None or attack.variant != "enchanted_creature_attacks":
        return None
    compiled = attack_template(attack.body)
    deps = tuple(sorted({*ATTACK_DEPS, *attack.public_capabilities}))
    closure = capability_registry.closure(deps, profile=capability_profile)
    if compiled is None or not closure.trusted:
        return None
    template_id, effects, targets, mechanics = compiled
    child = OracleNode(
        node_id=child_id, kind="triggered_ability", text=_QUOTED, span=span,
        active_zone="battlefield", event=attack.event.value, event_condition=attack.event_condition,
        effects=effects, target_schema=targets, lowerable=True, exact=True, template_id=template_id,
        mechanics=mechanics, capability_dependencies=deps, capability_closure=closure.reachable,
        capability_profile=closure.profile, capability_fingerprint=closure.fingerprint,
    )
    plan=attached_granted_ability_plan(node=child,quoted_text=_QUOTED,oracle_id=record.oracle_id,
        face_id=face_id,source_line=span.line,card_name='Contract',keywords=(),node_id=child_id)
    if plan is None:return None
    child=replace(child,node_id=child_id,kind=plan.node_kind,text=line,span=span)
    definition=token(plan.fragment)
    def outer_effect(text,**fields):
        if ' '.join(text.casefold().split())==_CREATION:
            return 'attached-contract-aura-token-v1',(definition,),target(),('cr-111-tokens','cr-115-targets')
        return effect_template(text,**fields)
    def outer_grants(*scope):
        ordinary,triggered=grant_effect_templates(*scope)
        def wrap(fallback):
            def apply(text,**fields):
                if ' '.join(text.casefold().split())==_CREATION:return outer_effect(text,**fields)
                return fallback(text,**fields)
            return apply
        return wrap(ordinary),wrap(triggered)
    shell=material_line.split(' The token has enchant creature and ',1)[0]
    def outer_trigger(**fields):
        kwargs={**bound,**fields}
        kwargs['effect_template']=outer_grants(True,printed_card_types,source_attachment_relation)[1]
        return underlying(**kwargs)
    outer=_outer_nodes(node_id=node_id,line=line,shell=shell,span=span,source_name=source_name,
        printed_card_types=printed_card_types,keywords=keywords,source_attachment_relation=source_attachment_relation,
        effect_template=outer_effect,compile_inner=compile_inner,trigger_node=outer_trigger,grant_effect_templates=outer_grants,
        trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,capability_profile=capability_profile)
    if outer is None:return None
    dependencies={TOKEN_CAP,*TOKEN_DEPS,*child.capability_dependencies,*plan.capability_dependencies}
    result=[]
    for node in outer:
        deps=tuple(sorted(dependencies|set(node.capability_dependencies)))
        closure=capability_registry.closure(deps,profile=capability_profile)
        if not closure.trusted:return None
        result.append(replace(node,capability_dependencies=deps,capability_closure=closure.reachable,
            capability_profile=closure.profile,capability_fingerprint=closure.fingerprint))
    return (*result,child)

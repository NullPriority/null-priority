"""Bind revalidated fixed shares to the canonical allocated damage batch."""
from collections.abc import Mapping

from ..fixed_damage_role_model import (FIXED_DAMAGE_ROLE_FIELD,FIXED_DAMAGE_ROLE_MECHANIC,
    FIXED_DAMAGE_ROLE_CAPABILITY,fixed_damage_role_spec)
from .rdup_5_common import is_closed_node_capabilities_program, is_closed_typed_program


DAMAGE_BLOCK_TEMPLATE = "damage-fixed-creature-group-cant-block-v1"
_BLOCK_INSTRUCTION = {
    "op": "grant_declaration_restriction_until_end_of_turn", "cards": "$targets", "restriction": "cant_block",
}


def _damage_block_capabilities(effects, schema, mechanics):
    """Both owners consume exactly the original bounded creature slots, never the damage results."""
    if (len(effects) != 2 or effects[1] != _BLOCK_INSTRUCTION
            or "cr-120-damage" not in mechanics or not isinstance(schema, Mapping)):
        return ()
    try:
        spec = fixed_damage_role_spec(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    if spec.amounts != (1,) or spec.minimums != (0,) or spec.maximums not in ((2,), (3,)):
        return ()
    maximum, = spec.maximums
    creature = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"]}
    expected = {**creature, "id": "damage_role_0", "min": 0, "max": maximum}
    if schema != {"groups": [expected]}:
        return ()
    group, = schema["groups"]
    if type(group["min"]) is not int or type(group["max"]) is not int:
        return ()
    from .node_capability_shapes import temporary_declaration_restriction_node_capabilities

    damage = fixed_damage_role_node_capabilities(
        effects=effects[:1], target_schema=schema, mechanic_ids=mechanics,
    )
    # The declaration owner encodes the very same 0..N group with count and up_to.
    restriction = temporary_declaration_restriction_node_capabilities(
        effects=effects[1:], target_schema={**creature, "count": maximum, "up_to": maximum},
        mechanic_ids=mechanics,
    )
    return tuple(sorted({*damage, *restriction})) if damage and restriction else ()


def fixed_damage_role_node_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects) == 2:
        return _damage_block_capabilities(effects, target_schema, mechanic_ids)
    if len(effects)!=1 or FIXED_DAMAGE_ROLE_MECHANIC not in mechanic_ids:return ()
    try:spec=fixed_damage_role_spec(effects[0])
    except (TypeError,ValueError,KeyError):return ()
    if not isinstance(target_schema,Mapping) or set(target_schema)!={'groups'}:return ()
    raw=target_schema['groups']
    if not isinstance(raw,(list,tuple)) or len(raw)!=len(spec.amounts):return ()
    from ..targets import target_plan
    from .damage_capability_shapes import fixed_damage_node_capabilities
    try:
        plan=target_plan(target_schema)
        if len(plan.groups)!=len(raw) or any((g.min_targets,g.max_targets)!=(low,high)
                for g,low,high in zip(plan.groups,spec.minimums,spec.maximums,strict=True)):return ()
        required={FIXED_DAMAGE_ROLE_CAPABILITY,'damage.batch.fixed_set','target.revalidate_resolution'}
        previous=[]
        for index,(group,amount) in enumerate(zip(raw,spec.amounts,strict=True)):
            if not isinstance(group,Mapping) or group.get('id')!='damage_role_'+str(index):return ()
            different=group.get('different_from_groups',[])
            if different not in ([],previous):return ()
            schema={k:v for k,v in group.items() if k not in {'id','different_from_groups'}}
            if spec.minimums[index]==0:
                if (schema.pop('min',None),schema.pop('max',None))!=(spec.minimums[index],spec.maximums[index]):return ()
                schema['count']=1
            owned=fixed_damage_node_capabilities(effects=({'op':'damage','source':'$source','target':'$target.0','amount':amount},),
                target_schema=schema,mechanic_ids={'cr-120-damage','cr-115-targets'})
            if not owned:return ()
            required.update(owned);previous=[*previous,group['id']]
    except (ValueError,TypeError,KeyError):return ()
    return tuple(sorted(required))


def _uses_damage_block(program):
    if (getattr(program, "provenance", None) or {}).get("template_id") == DAMAGE_BLOCK_TEMPLATE:
        return True
    return (len(program.effects) >= 2
            and any(isinstance(e, Mapping) and FIXED_DAMAGE_ROLE_FIELD in e for e in program.effects)
            and any(isinstance(e, Mapping) and e.get("op") == _BLOCK_INSTRUCTION["op"] for e in program.effects))


def fixed_damage_role_runtime_dependencies(program):
    if _uses_damage_block(program):
        from .spell_closure_common import is_unconditional_direct_spell_program

        required = _damage_block_capabilities(program.effects, program.target_schema, program.coverage)
        if (not required or (getattr(program, "provenance", None) or {}).get("template_id") != DAMAGE_BLOCK_TEMPLATE
                or not is_unconditional_direct_spell_program(program)):
            raise ValueError("Damage and blocking require one original bounded creature group and both instructions")
        return required
    required=set()
    def visit(value):
        if isinstance(value,Mapping):
            if FIXED_DAMAGE_ROLE_FIELD in value:
                owned=fixed_damage_role_node_capabilities(effects=(value,),target_schema=program.target_schema,
                    mechanic_ids=(FIXED_DAMAGE_ROLE_MECHANIC,))
                if not owned:raise ValueError('Fixed damage roles require closed target schemas and printed shares')
                required.update(owned);return
            for child in value.values():visit(child)
        elif isinstance(value,(list,tuple)):
            for child in value:visit(child)
    visit(program.effects)
    return tuple(sorted(required))


def is_closed_fixed_damage_role_program(program):
    if _uses_damage_block(program):
        return is_closed_typed_program(fixed_damage_role_runtime_dependencies, program)
    return is_closed_node_capabilities_program(fixed_damage_role_node_capabilities, program)


def bind_fixed_damage_roles(host,effect,item):
    from ..announced_damage import ANNOUNCED_DAMAGE_EFFECT_FIELD,AllocatedDamageRecipient
    from .damage_snapshots import recipient_snapshot
    spec=fixed_damage_role_spec(effect)
    groups=item.context.get('target_groups')
    if item.context.get('targets_revalidated') is not True or not isinstance(groups,Mapping) or set(groups)!={'damage_role_'+str(i) for i in range(len(spec.amounts))}:
        raise ValueError('Fixed damage shares require their revalidated target slots')
    shares=[];original=[]
    for index,(amount,low,high) in enumerate(zip(spec.amounts,spec.minimums,spec.maximums,strict=True)):
        refs=groups['damage_role_'+str(index)]
        if (not isinstance(refs,(list,tuple)) or not low<=len(refs)<=high
                or any(type(r) is not str or not r for r in refs) or len(set(refs))!=len(refs)):
            raise ValueError('Fixed damage roles lost their announced cardinality')
        shares.extend([amount]*len(refs));original.extend(refs)
    if len(item.targets)!=len(shares) or any(ref is not None and ref!=old for ref,old in zip(item.targets,original,strict=True)):
        raise ValueError('Fixed damage roles differ from their announced targets')
    recipients={}
    for ref,amount in zip(item.targets,shares,strict=True):
        if ref is None:continue
        current=recipient_snapshot(host,ref,actor=item.controller)
        previous=recipients.get(ref)
        if previous is not None and previous.logical_object_id!=current.logical_object_id:
            raise ValueError('Repeated damage roles disagree about the current incarnation')
        recipients[ref]=AllocatedDamageRecipient(ref,current.logical_object_id,amount+(previous.amount if previous else 0))
    return {'op':'damage_fixed_set','source':'$source','amount':spec.total,
        ANNOUNCED_DAMAGE_EFFECT_FIELD:[r.to_dict() for r in recipients.values()]}

"""Bind one revalidated target and controller to the existing damage batch."""
from collections.abc import Mapping

from ..announced_damage import AllocatedDamageRecipient
from ..fixed_dual_damage_model import (FixedTargetControllerDamageSpec,FIXED_DUAL_DAMAGE_FIELD,
    FIXED_DUAL_DAMAGE_CAPABILITY,FIXED_DUAL_DAMAGE_MECHANIC)


def fixed_dual_damage_spec(effect):
    if (not isinstance(effect,Mapping) or set(effect)!={'op','source','amount',FIXED_DUAL_DAMAGE_FIELD}
            or effect['op']!='damage_fixed_set' or effect['source']!='$source'):
        raise ValueError('Fixed target/controller damage requires one complete source instruction')
    spec = FixedTargetControllerDamageSpec.from_dict(effect[FIXED_DUAL_DAMAGE_FIELD])
    if type(effect['amount']) is not int or effect['amount']!=spec.total:
        raise ValueError('Fixed target/controller damage total changed')
    return spec


def fixed_dual_damage_node_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects)!=1 or FIXED_DUAL_DAMAGE_MECHANIC not in mechanic_ids:return ()
    try:spec = fixed_dual_damage_spec(effects[0])
    except (TypeError,ValueError,KeyError):return ()
    if spec.damaged_creature_controller:
        if target_schema is not None or 'cr-120-damage' not in mechanic_ids:
            return ()
        from ..damage_recipient_model import DAMAGE_PERMANENT_CAPABILITY
        return tuple(sorted({
            FIXED_DUAL_DAMAGE_CAPABILITY,
            DAMAGE_PERMANENT_CAPABILITY,
            'damage.batch.fixed_set',
            'damage.amount.positive',
            'damage.source.stack_current_or_lki',
            'damage.result.player_life',
        }))
    if target_schema is None:return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities
    required = fixed_damage_node_capabilities(effects=({'op':'damage','source':'$source',
        'target':'$target.0','amount':spec.target_amount},),target_schema=target_schema,
        mechanic_ids=set(mechanic_ids)-{FIXED_DUAL_DAMAGE_MECHANIC})
    if not required:return ()
    return tuple(sorted({*required,FIXED_DUAL_DAMAGE_CAPABILITY,'damage.batch.fixed_set','damage.result.player_life'}))


def fixed_dual_damage_payload_dependencies(effect,*,mechanics):
    if FIXED_DUAL_DAMAGE_FIELD not in effect:return ()
    spec = fixed_dual_damage_spec(effect)
    if FIXED_DUAL_DAMAGE_MECHANIC not in mechanics:
        raise ValueError('Fixed target/controller damage lacks its compiler owner')
    extra = ()
    if spec.damaged_creature_controller:
        from ..damage_recipient_model import DAMAGE_PERMANENT_CAPABILITY
        extra = (DAMAGE_PERMANENT_CAPABILITY,)
    return (FIXED_DUAL_DAMAGE_CAPABILITY,'damage.batch.fixed_set','damage.amount.positive',
        'damage.source.stack_current_or_lki','damage.result.player_life',*extra)


def fixed_dual_damage_runtime_dependencies(program):
    from .fixed_damage_roles import fixed_damage_role_runtime_dependencies
    required=set(fixed_damage_role_runtime_dependencies(program))
    from .per_player_query_damage import per_player_query_damage_program_dependencies
    from .redraw_history_damage import redraw_damage_program_dependencies

    from . import controlled_creature_damage

    required.update(controlled_creature_damage.program_dependencies(program))
    required.update(redraw_damage_program_dependencies(program))
    required.update(per_player_query_damage_program_dependencies(program))
    from .per_player_life_damage import per_player_life_damage_program_dependencies
    required.update(per_player_life_damage_program_dependencies(program))
    required.update(other_permanent_mana_value_damage_dependencies(program))
    effects = tuple(effect for effect in program.effects if FIXED_DUAL_DAMAGE_FIELD in effect)
    if not effects and FIXED_DUAL_DAMAGE_MECHANIC not in program.coverage:return tuple(sorted(required))
    if not effects:raise ValueError('Fixed target/controller damage lost its represented instruction')
    for effect in effects:
        owned = fixed_dual_damage_node_capabilities(effects=(effect,),
            target_schema=program.target_schema,mechanic_ids=program.coverage)
        if not owned:raise ValueError('Fixed target/controller damage requires its complete target and result scope')
        required.update(owned)
    return tuple(sorted(required))


def other_permanent_mana_value_damage_effect():
    from ..object_predicate import ObjectQuerySpec
    from ..public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    aggregate = PublicCharacteristicAggregateSpec(
        "mana_value", "sum", "source_controller", ObjectQuerySpec(zones=("battlefield",)), schema_version=3,
    )
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE, aggregate=aggregate, schema_version=3)
    return {"op":"damage_each_opponent", "source":"$source", "amount":amount.to_dict()}


def other_permanent_mana_value_damage_dependencies(program):
    from ..public_characteristic_aggregate_model import OTHER_PERMANENT_MANA_VALUE_SUM_CAPABILITY
    from ..replacement.immutable import FrozenMap
    from ..scalar_effect_amount_model import scalar_amount_specs

    selected = any(spec.aggregate is not None and spec.aggregate.schema_version == 3
                   for spec in scalar_amount_specs((*program.effects, *program.handlers)))
    if not selected and OTHER_PERMANENT_MANA_VALUE_SUM_CAPABILITY not in program.capability_dependencies:
        return ()
    if ((program.event, program.active_zone) != ("saga.chapter.4", "battlefield")
            or "saga_chapter_dispatch" not in program.coverage or program.handlers
            or program.cost_schema is not None or program.target_schema is not None
            or program.event_condition is not None or "cr-120-damage" not in program.coverage
            or tuple(FrozenMap(effect) for effect in program.effects) !=
               (FrozenMap(other_permanent_mana_value_damage_effect()),)):
        raise ValueError("Other permanent mana value requires the original chapter and complete opponent damage")
    return (OTHER_PERMANENT_MANA_VALUE_SUM_CAPABILITY, "damage.batch.fixed_set",
            "damage.source.stack_current_or_lki", "damage.result.player_life")


def bound_fixed_dual_damage_recipients(value,*,actor,amount):
    spec = FixedTargetControllerDamageSpec.from_dict(value,bound=True)
    if type(amount) is not int or amount!=spec.total:raise ValueError('Fixed target/controller damage total changed')
    values = value['recipients']
    if not isinstance(values,(list,tuple)) or len(values) not in (1,2):
        raise ValueError('Fixed target/controller damage requires one or two bound recipients')
    recipients = tuple(AllocatedDamageRecipient.from_dict(row) for row in values)
    controller = recipients[-1]
    if spec.damaged_creature_controller:
        if (controller.ref!=actor or controller.logical_object_id is not None
                or controller.amount!=(spec.total if len(recipients)==1 else spec.controller_amount)
                or len(recipients)==2 and (recipients[0].ref==actor
                                           or recipients[0].logical_object_id is not None
                                           or recipients[0].amount!=spec.target_amount)):
            raise ValueError('Fixed damaged-creature-controller damage lost its controller or combined share')
        return recipients
    if spec.target_controller:
        if (len(recipients)!=2 or recipients[0].logical_object_id is None
                or recipients[0].amount!=spec.target_amount
                or controller.logical_object_id is not None
                or controller.amount!=spec.controller_amount):
            raise ValueError('Fixed target-controller damage requires one creature and its controller')
        return recipients
    if (controller.ref!=actor or controller.logical_object_id is not None
            or controller.amount!=(spec.total if len(recipients)==1 else spec.controller_amount)
            or len(recipients)==2 and (recipients[0].ref==actor or recipients[0].amount!=spec.target_amount)):
        raise ValueError('Fixed target/controller damage lost its controller or combined target share')
    return recipients


def bind_fixed_dual_damage(host,effect,item):
    value = effect.get(FIXED_DUAL_DAMAGE_FIELD)
    if isinstance(value,Mapping) and value.get('schema_version') == 3:
        if 'recipients' in value:
            bound_fixed_dual_damage_recipients(value,actor=item.controller,amount=effect.get('amount'))
            return dict(value)
        spec = fixed_dual_damage_spec(effect)
        from ..damage_recipient_model import DAMAGE_PERMANENT_CONTEXT
        captured = item.context.get(DAMAGE_PERMANENT_CONTEXT)
        if (not isinstance(captured,Mapping)
                or type(captured.get('reference')) is not str or not captured['reference']
                or type(captured.get('logical_object_id')) is not str or not captured['logical_object_id']):
            raise ValueError('Fixed damaged-creature-controller damage requires a captured damaged creature')
        ref = captured['reference'];logical_id = captured['logical_object_id']
        card = next((c for c in host.state.cards.values()
                     if c.ref == ref and c.logical_object_id == logical_id), None)
        if card is not None and card.zone == 'battlefield':
            damaged_ctrl = host._effective_card_data(card).get('controller', card.controller)
        elif type(item.context.get('target_controller')) is str and item.context['target_controller']:
            damaged_ctrl = item.context['target_controller']
        elif card is not None:
            damaged_ctrl = card.controller
        else:
            obj_id = logical_id.rpartition('@')[0]
            moved = host.state.cards.get(obj_id) if obj_id else None
            if moved is not None and moved.ref == ref:
                damaged_ctrl = moved.controller
            else:
                raise ValueError('Fixed damaged-creature-controller damage lost the damaged creature identity')
        if damaged_ctrl not in host.state.players:
            raise ValueError('Fixed damaged-creature-controller damage resolved to an unknown player')
        if damaged_ctrl == item.controller:
            recipients = (AllocatedDamageRecipient(item.controller,None,spec.total),)
        else:
            recipients = (
                AllocatedDamageRecipient(damaged_ctrl,None,spec.target_amount),
                AllocatedDamageRecipient(item.controller,None,spec.controller_amount),
            )
        return {**spec.to_dict(),'recipients':[recipient.to_dict() for recipient in recipients]}
    if item.context.get('targets_revalidated') is not True or len(item.targets)!=1 or item.targets[0] is None:
        raise ValueError('Fixed target/controller damage requires its one revalidated target')
    if isinstance(value,Mapping) and 'recipients' in value:
        recipients = bound_fixed_dual_damage_recipients(value,actor=item.controller,amount=effect.get('amount'))
        if recipients[0].ref!=item.targets[0]:
            raise ValueError('Retained fixed damage recipients differ from the original target')
        return dict(value)
    spec = fixed_dual_damage_spec(effect)
    from .damage_snapshots import recipient_snapshot
    target = recipient_snapshot(host,item.targets[0],actor=item.controller)
    if spec.target_controller:
        card = next((c for c in host.state.cards.values()
                     if c.ref == target.ref and c.zone == 'battlefield'
                     and c.logical_object_id == target.logical_object_id), None)
        if card is None:
            raise ValueError('Fixed target-controller damage requires the revalidated creature on the battlefield')
        target_ctrl = host._effective_card_data(card).get('controller', card.controller)
        recipients = (
            AllocatedDamageRecipient(target.ref,target.logical_object_id,spec.target_amount),
            AllocatedDamageRecipient(target_ctrl,None,spec.controller_amount),
        )
    elif target.ref==item.controller:
        recipients = (AllocatedDamageRecipient(item.controller,None,spec.total),)
    else:
        recipients = (AllocatedDamageRecipient(target.ref,target.logical_object_id,spec.target_amount),
            AllocatedDamageRecipient(item.controller,None,spec.controller_amount))
    return {**spec.to_dict(),'recipients':[recipient.to_dict() for recipient in recipients]}

"""Independent quantity, recipient and simultaneous-damage shape authority."""
from collections.abc import Mapping
from ..characteristic_fragments import (
    CharacteristicQuantityScope, CharacteristicQuantitySpec, characteristic_quantity_capabilities,
)
from ..fixed_damage_set_model import FixedDamageSetSpec, PlayerDamageGroup, PlayerDamageRelation
from ..object_predicate import ObjectQuerySpec
from ..per_player_query_damage_model import (
    PerPlayerQueryDamageSpec,BoundPerPlayerQueryDamage,
    PER_PLAYER_QUERY_DAMAGE_KIND as KIND,BOUND_PER_PLAYER_QUERY_DAMAGE_KIND as BOUND_KIND,
    PER_PLAYER_QUERY_DAMAGE_CAPABILITY as CAP,
)
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
from ..replacement.immutable import FrozenMap
from .rdup_5_common import is_closed_typed_program


ENTRY_NONBASIC_DAMAGE_DEPENDENCIES = (
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)


def entry_nonbasic_damage_effect():
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("land",), excluded_supertypes=("basic",),
                            _serialization_version=9)
    quantity = CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
    amount = PerPlayerQueryDamageSpec(PublicQueryAmountSpec(quantity), PlayerDamageRelation.ALL)
    return {"op": "damage_fixed_set", "source": "$source", "amount": amount.to_dict(),
            "groups": [{"kind": "players", "relation": "all"}]}


def per_player_query_damage_value_dependencies(value):
    if not isinstance(value,Mapping):return ()
    if value.get('kind')==BOUND_KIND:
        BoundPerPlayerQueryDamage.from_dict(value)
        return (CAP,PUBLIC_QUERY_AMOUNT_CAPABILITY,'damage.batch.fixed_set')
    if value.get('kind')!=KIND:return ()
    spec=PerPlayerQueryDamageSpec.from_dict(value)
    # The nested descriptor carries the producer authority for live counts.
    required = characteristic_quantity_capabilities(spec.amount.quantity.to_dict())
    return tuple(sorted({CAP, PUBLIC_QUERY_AMOUNT_CAPABILITY, *required}))


def per_player_query_damage_spec(effect):
    if (not isinstance(effect,Mapping) or set(effect)!={'op','source','amount','groups'}
            or effect.get('op')!='damage_fixed_set' or effect.get('source')!='$source'):
        raise ValueError('Per-player public damage requires one complete ordinary source instruction')
    spec=PerPlayerQueryDamageSpec.from_dict(effect['amount'])
    groups=FixedDamageSetSpec.from_dict({'groups':effect['groups']})
    if groups.groups!=(PlayerDamageGroup(spec.relation),):
        raise ValueError('Per-player damage quantity and affected-player relation differ')
    return spec


def per_player_query_damage_node_capabilities(*,effects,target_schema,mechanic_ids=(),cost_schema=None,**kwargs):
    if len(effects)!=1 or target_schema is not None or cost_schema is not None:return ()
    try:per_player_query_damage_spec(effects[0])
    except (TypeError,ValueError,KeyError):return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities
    projected={**effects[0],'amount':1}
    base=fixed_damage_node_capabilities(effects=(projected,),target_schema=None,
        mechanic_ids=('cr-120-damage','fixed-simultaneous-damage'))
    if not base:return ()
    return tuple(sorted({*base,*per_player_query_damage_value_dependencies(effects[0]['amount'])}))


def per_player_query_damage_program_dependencies(program):
    found=[e for e in program.effects if isinstance(e,Mapping) and isinstance(e.get('amount'),Mapping)
        and e['amount'].get('kind') in {KIND,BOUND_KIND}]
    if not found:return ()
    entry = (program.event, program.active_zone) == ("permanent.enter.self", "battlefield")
    if entry:
        if (len(found) != 1 or FrozenMap(found[0]) != FrozenMap(entry_nonbasic_damage_effect())
                or program.event_condition is not None or program.handlers or program.trigger_limit is not None):
            raise ValueError("Entry damage requires its original unrestricted self-entry and nonbasic land count")
    elif ((program.event, program.active_zone) != ("resolve", "stack")
            or not str(program.ability_id).startswith("spell:")):
        raise ValueError("Per-player query damage requires its original spell or source-entry frame")
    required=per_player_query_damage_node_capabilities(effects=program.effects,
        target_schema=program.target_schema,mechanic_ids=program.coverage,cost_schema=getattr(program,'cost_schema',None))
    if not required:raise ValueError('Per-player query damage requires its complete independent quantity and player batch')
    return (*required, *ENTRY_NONBASIC_DAMAGE_DEPENDENCIES) if entry else required


def is_closed_per_player_query_damage_program(program):
    return is_closed_typed_program(per_player_query_damage_program_dependencies, program)


def bound_per_player_query_damage_recipients(effect,*,context):
    bound=BoundPerPlayerQueryDamage.from_dict(effect['amount'])
    if bound.controller!=context.actor:
        raise ValueError('Per-player damage lost its original effect controller')
    groups=FixedDamageSetSpec.from_dict({'groups':effect.get('groups')})
    if groups.groups!=(PlayerDamageGroup(bound.relation),):
        raise ValueError('Bound per-player damage lost its affected-player relation')
    context.query.require_active_seat(bound.controller)
    for recipient in bound.recipients:context.query.require_active_seat(recipient.ref)
    return bound.total,bound.recipients

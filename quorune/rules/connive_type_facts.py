"""Versioned committed Connive creature facts with departure last-known values."""
from collections.abc import Mapping
from ..native_rules import native
native_connive_creature_occurrence = native.native_connive_creature_occurrence
native_connive_facts_valid = native.native_connive_facts_valid

ACTIVE='connive_active_type_snapshot_v1'
SOURCE_LKI='connive_source_type_lki_v1'
PAID_CONVOKER_LKI = "connive_paid_convoker_type_lki_v1"


def _enabled(host):return getattr(host.state.config,'connive_occurrence_type_version',None)==1


def snapshot(host, card, *, characteristics=None):
    if characteristics is None:
        characteristics = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(characteristics.get("type_line") or ""))
    return {'schema_version':1,'object_id':card.object_id,'logical_object_id':card.logical_object_id,
            'ref':card.ref,'controller':card.controller,'types':sorted(types)}


def validate(value):
    fields={'schema_version','object_id','logical_object_id','ref','controller','types'}
    if (not isinstance(value,Mapping) or set(value)!=fields or type(value['schema_version']) is not int
            or value['schema_version']!=1 or any(type(value[k]) is not str for k in ('object_id','logical_object_id','ref','controller'))
            or not isinstance(value['types'],(tuple,list)) or any(type(t) is not str or t!=t.casefold() for t in value['types'])
            or not native_connive_facts_valid(value['object_id'],value['logical_object_id'],value['ref'],value['controller'],list(value['types']))):
        raise ValueError('Connive occurrence requires exact original identity, controller and type facts')
    return dict(value)


def begin(host, item, retained, card, *, last_known=None):
    if not _enabled(host):return
    if card is not None and card.zone=='battlefield' and not card.phased_out and card.logical_object_id==retained.logical_object_id:
        value=snapshot(host,card)
    else:
        value = validate(last_known if last_known is not None else item.context.get(SOURCE_LKI))
    if (value['object_id'],value['logical_object_id'],value['ref'])!=(retained.object_id,retained.logical_object_id,retained.ref):
        raise ValueError('Connive type fact names another occurrence')
    item.context[ACTIVE]=value


def departure_facts(host, card, *, characteristics=None):
    if not _enabled(host):
        return {}
    return {SOURCE_LKI: snapshot(host, card, characteristics=characteristics)}


def paid_convoker_facts(host, cards):
    if not cards or not _enabled(host):
        return {}
    return {PAID_CONVOKER_LKI: {card.logical_object_id: snapshot(host, card) for card in cards}}


def capture_departure(host,card):
    if not _enabled(host):return
    identity = card.logical_object_id
    for item in host.state.stack:
        active=item.context.get(ACTIVE)
        paid = item.context.get(PAID_CONVOKER_LKI, {})
        active_conniver = isinstance(active, Mapping) and active.get("logical_object_id") == identity
        if not active_conniver and identity not in paid:
            continue
        facts = snapshot(host, card)
        if active_conniver:
            item.context[ACTIVE] = facts
        if identity in paid:
            item.context[PAID_CONVOKER_LKI] = {**paid, identity: facts}


def committed(host,retained):
    if not _enabled(host):return None
    candidates=[item for item in host.state.stack if isinstance(item.context.get(ACTIVE),Mapping)
                and item.context[ACTIVE].get('logical_object_id')==retained.logical_object_id]
    if not candidates:raise ValueError('Committed Connive lost its type snapshot')
    item=candidates[-1];value=validate(item.context[ACTIVE]);card=host.state.cards.get(retained.object_id)
    if card is not None and card.zone=='battlefield' and not card.phased_out and card.logical_object_id==retained.logical_object_id:
        value=snapshot(host,card)
    item.context.pop(ACTIVE,None)
    return {'controller':value['controller'],'conniver_types':value['types'],
            'conniver_is_creature':native_connive_creature_occurrence(True,value['types'])}

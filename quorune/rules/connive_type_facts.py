"""Versioned committed Connive creature facts with departure last-known values."""
from collections.abc import Mapping
from _quorune_rules_native import native_connive_creature_occurrence,native_connive_facts_valid

ACTIVE='connive_active_type_snapshot_v1'
SOURCE_LKI='connive_source_type_lki_v1'


def _enabled(host):return getattr(host.state.config,'connive_occurrence_type_version',None)==1


def snapshot(host,card):
    types,_,_=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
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


def begin(host,item,retained,card):
    if not _enabled(host):return
    if card is not None and card.zone=='battlefield' and not card.phased_out and card.logical_object_id==retained.logical_object_id:
        value=snapshot(host,card)
    else:
        value=validate(item.context.get(SOURCE_LKI))
    if (value['object_id'],value['logical_object_id'],value['ref'])!=(retained.object_id,retained.logical_object_id,retained.ref):
        raise ValueError('Connive type fact names another occurrence')
    item.context[ACTIVE]=value


def capture_departure(host,card):
    if not _enabled(host):return
    for item in host.state.stack:
        active=item.context.get(ACTIVE)
        if isinstance(active,Mapping) and active.get('logical_object_id')==card.logical_object_id:
            item.context[ACTIVE]=snapshot(host,card)
        if item.source_object_id==card.object_id and item.context.get('source_logical_object_id')==card.logical_object_id:
            program=host.semantics.get(item.semantic_key) if item.semantic_key else None
            from ..connive import source_connive_instructions
            if program is not None and source_connive_instructions(program.effects):item.context[SOURCE_LKI]=snapshot(host,card)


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

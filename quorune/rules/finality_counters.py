"""CR122.1h: a counter-derived ordinary destination replacement."""
from collections.abc import Mapping
from ..replacement_effects import ReplacementClass,ReplacementEffect,SetField

FINALITY_COUNTER_CAPABILITY='counter.rule.finality'


def _has_finality_counter(value) -> bool:
    value_type = type(value)
    if value_type is dict:
        counter = value.get('counter')
        if type(counter) is str and counter.strip().casefold() == 'finality':
            return True
        counter_name = value.get('counter_name')
        if type(counter_name) is str and counter_name.strip().casefold() == 'finality':
            return True
        counters = value.get('counters')
        if counters is not None and (type(counters) is dict or isinstance(counters, Mapping)):
            for key in counters:
                if type(key) is str and key.strip().casefold() == 'finality':
                    return True
        for child in value.values():
            if _has_finality_counter(child):
                return True
        return False
    if value_type is tuple or value_type is list:
        for child in value:
            if _has_finality_counter(child):
                return True
        return False
    if value is None or value_type is str or value_type is int or value_type is bool or value_type is float:
        return False
    if isinstance(value, Mapping):
        for key in ('counter', 'counter_name'):
            candidate = value.get(key)
            if type(candidate) is str and candidate.strip().casefold() == 'finality':
                return True
        counters = value.get('counters')
        if isinstance(counters, Mapping):
            for key in counters:
                if type(key) is str and key.strip().casefold() == 'finality':
                    return True
        for child in value.values():
            if _has_finality_counter(child):
                return True
    return False


def finality_counter_dependencies(value):
    return (FINALITY_COUNTER_CAPABILITY,) if _has_finality_counter(value) else ()


def finality_counter_runtime_dependencies(program):
    return finality_counter_dependencies((program.effects,program.handlers))


def finality_counter_replacement(source):
    count=source.counters.get('finality',0)
    if type(count)is not int or count<0:
        raise ValueError('Finality counter quantity must be a nonnegative integer')
    if not count or source.zone!='battlefield' or source.phased_out:return None
    return ReplacementEffect(effect_id='rule:finality:'+source.logical_object_id,
        source_id=source.ref,event_kind='zone.change',replacement_class=ReplacementClass.OTHER,
        conditions={'origin':{'eq':'battlefield'},'destination':{'eq':'graveyard'},
            'object_ref':{'eq':source.ref},'logical_object_id':{'eq':source.logical_object_id}},
        operations=(SetField('destination','exile'),),label=source.ref+': finality exiles this permanent instead')

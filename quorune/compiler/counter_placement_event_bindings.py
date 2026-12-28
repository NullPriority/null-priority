from __future__ import annotations

"""Bounded subscriptions to committed battlefield counter placements."""

from . import regex_working_set as re
from ..counter_names import normalized_counter_name
from ..counter_placement_event_model import COUNTER_EVENT_CAPABILITY,COUNTER_EVENT_MECHANIC
from ..rules.source_references import SourceReferenceSpec
from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
from .qualified_zone_event_bindings import _subject_query,_subject_condition

from ..recipient_counter_occurrences import RECIPIENT_COUNTER_EVENT
from ..rules.recipient_counter_damage import RECIPIENT_COUNTER_VARIANT, recipient_counter_damage_condition

COUNTER_EVENT_VARIANTS=frozenset({'counter_placement_one_or_more','counter_placement_each_counter',RECIPIENT_COUNTER_VARIANT})


def _recipient_counter_binding(material_line):
    match = re.fullmatch(
        r"Whenever you put one or more counters on a permanent or player, (?P<body>.+)", material_line, re.I,
    )
    if match is None:
        return None
    return FixedPublicEventBindingSpec(
        event=RECIPIENT_COUNTER_EVENT, variant=RECIPIENT_COUNTER_VARIANT, body=match["body"],
        template_id="fixed-recipient-counter-occurrence-v1", mechanic=COUNTER_EVENT_MECHANIC,
        condition=recipient_counter_damage_condition(), capabilities=(COUNTER_EVENT_CAPABILITY,),
    )


def placement_copy_binding(material_line, card_name):
    from ..counter_placement_event_model import (
        PLACEMENT_COPY_DEPENDENCIES, PLACEMENT_COPY_TEMPLATE, placement_copy_condition,
    )

    match = re.fullmatch(
        r"Whenever you put one or more counters on another creature, if it's not a (?P<subtype>Kree), "
        r"(?P<body>you may put the same number and kind of counters on (?P<source>.+?)\.)",
        material_line, re.I,
    )
    if not match or not (match["source"].casefold() == "this creature"
                         or card_name and SourceReferenceSpec(card_name).matches(match["source"])):
        return None
    return FixedPublicEventBindingSpec(
        event="counter.put", variant="counter_placement_one_or_more", body=match["body"],
        template_id=PLACEMENT_COPY_TEMPLATE, mechanic=COUNTER_EVENT_MECHANIC,
        condition=placement_copy_condition(match["subtype"].casefold()), capabilities=PLACEMENT_COPY_DEPENDENCIES,
    )


def placement_copy_result(binding, body):
    from ..counter_placement_event_model import PLACEMENT_COPY_TEMPLATE, placement_copy_batch, placement_copy_condition

    if (binding.template_id != PLACEMENT_COPY_TEMPLATE or binding.event.value != "counter.put"
            or binding.body.casefold() != "you may " + body.casefold()
            or binding.event_condition != placement_copy_condition("kree")):
        return None
    return (PLACEMENT_COPY_TEMPLATE, (placement_copy_batch("kree"),), None, ("cr-122-counters",)), True


def counter_placement_event_binding_spec(material_line,*,card_name=None):
    if copied := placement_copy_binding(material_line, card_name):
        return copied
    if grouped := _recipient_counter_binding(material_line):
        return grouped
    match=re.fullmatch(r'Whenever (?:(?P<actor>you) put (?P<active_count>one or more|a|one) (?:(?P<active_kind>.+?) )?counter(?P<active_plural>s?) on (?P<active_subject>.+?)|'
        r'(?P<passive_count>a|one or more) (?:(?P<passive_kind>.+?) )?counters? (?:is|are) put on (?P<passive_subject>.+?)), (?P<body>.+)',material_line,re.I)
    if match is None:
        return None
    subject=match['active_subject'] or match['passive_subject'];count=match['active_count'] or match['passive_count']
    singular = count.casefold() in {'a', 'one'}
    if match['actor'] and bool(match['active_plural']) == singular:
        return None
    kind=match['active_kind'] or match['passive_kind']
    if re.search(r'\b(?:first|each turn|one or more|while|tenth)\b',subject,re.I):
        return None
    if kind is not None:
        if not re.fullmatch(r'[+-]\d+/[+-]\d+|[A-Za-z][A-Za-z\'-]*(?: [A-Za-z][A-Za-z\'-]*){0,2}',kind):
            return None
        try:
            kind=normalized_counter_name(kind)
        except ValueError:
            return None
    conditions=[]
    if match['actor']:
        conditions.append({'field':'placing_player','op':'eq','value':'$source.controller'})
    if kind is not None:conditions.append({'field':'counter','op':'eq','value':kind})
    elif not singular:conditions.append({'field':'counter_kind_index','op':'eq','value':1})
    source=bool(re.fullmatch(r'this (?:creature|artifact|enchantment|land|permanent)',subject,re.I) or
        (card_name is not None and SourceReferenceSpec(card_name).matches(subject)))
    if source:
        conditions.append({'field':'card','op':'eq','value':'$source.ref'})
    else:
        article=re.fullmatch(r'(?P<article>a|an|another) (?P<body>.+)',subject,re.I)
        if article is None:return None
        parsed=_subject_query(('another target ' if article['article'].casefold()=='another' else 'target ')+article['body'])
        if parsed is None:return None
        query,token=parsed
        if any((query.state_predicate,query.combat_state,query.damage_history,query.commander,query.numeric_characteristic,query.color_count_min,query.color_count_equal)):
            return None
        condition=_subject_condition(query)
        if condition is not None:conditions.append(condition)
        if token is not None:conditions.append({'field':'token','op':'eq','value':token})
    conditions.append({'field':'amount','op':'gte','value':1})
    return FixedPublicEventBindingSpec(event='counter.single_put' if singular else 'counter.put',
        variant='counter_placement_each_counter' if singular else 'counter_placement_one_or_more',body=match['body'],
        template_id='fixed-counter-placement-occurrence-trigger-v1',mechanic=COUNTER_EVENT_MECHANIC,
        condition={'all':conditions},capabilities=(COUNTER_EVENT_CAPABILITY,))

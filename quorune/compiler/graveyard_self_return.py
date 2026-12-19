"""An existing event head with a source-self graveyard-to-hand result."""
from . import regex_working_set as re
from dataclasses import replace
from ..rules.source_references import SourceReferenceSpec
from ..rules.graveyard_self_return import (
    GRAVEYARD_SELF_RETURN_CAPABILITY, GRAVEYARD_SELF_RETURN_EVENTS, GRAVEYARD_SELF_RETURN_VERSION,
    GRAVEYARD_SELF_ENTRY_CAPABILITY, GRAVEYARD_SELF_ENTRY_EVENTS, GRAVEYARD_SELF_ENTRY_VERSION,
    GRAVEYARD_SELF_ENTRY_MECHANIC,
)


def _return_body(body,card_name,*,optional):
    source='this card'+('|'+SourceReferenceSpec(card_name).regex_pattern if card_name else '')
    match = re.fullmatch((r'(?:you may )?' if optional else '') + r'return (?:'+source+
        r') from your graveyard to (?P<destination>your hand|the battlefield)(?P<tapped> tapped)?\.?', body, re.I)
    return match if match is not None and (match['destination'].casefold() == 'the battlefield' or not match['tapped']) else None


def graveyard_self_return_binding(text,*,card_name,compile_binding):
    split=re.fullmatch(r'(?P<head>.+?), (?P<body>.+)',text,re.I)
    if split is None:return None
    head=split['head']
    body=split['body']
    if (head.casefold() in {'at the beginning of your upkeep', 'whenever you surveil'}
            and body.casefold().startswith('if this card is in your graveyard, ')):
        inner = body[len('if this card is in your graveyard, '):]
        life_ret = re.fullmatch(
            r"(?P<pay>you may pay [1-9][0-9]* life)\. If you do, return (?:it|this card) to your hand\.?",
            inner, re.I,
        )
        if life_ret is not None:
            body = f"{life_ret['pay']}. If you do, return this card from your graveyard to your hand."
            text = f"{head}, {body}"
    if (split["head"].casefold() == "whenever a permanent you control is turned face up"
            and body.casefold() == "you may return this card from your graveyard to the battlefield face up or face down."):
        from ..face_up_effect_model import TURN_FACE_UP_EVENT
        base = compile_binding(split["head"] + ", draw a card.")
        if base is None or base.event.value != TURN_FACE_UP_EVENT:
            return None
        return replace(base, body=body, public_active_zone="graveyard",
                       public_condition={"field": "controller", "op": "eq", "value": "$source.owner"},
                       public_capabilities=(*base.explicit_capabilities, GRAVEYARD_SELF_ENTRY_CAPABILITY))
    paid=re.fullmatch(
        r'you may (?:pay (?P<mana>(?:\{(?:0|[1-9][0-9]*|[WUBRGC])\})+)|pay [1-9][0-9]* life|discard two cards)\. If you do, (?P<result>return .+)',
        body, re.I,
    )
    result = _return_body(paid['result'] if paid else body,card_name,optional=paid is None)
    if result is None:return None
    battlefield = result['destination'].casefold() == 'the battlefield'
    if battlefield and paid is not None and paid["mana"] == "{B}" and not result["tapped"] and re.fullmatch(
        r"Whenever another creature is put into your graveyard from the battlefield", split["head"], re.I,
    ):
        from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
        from .fixed_public_event_trigger_bindings import _spec
        from .qualified_zone_event_bindings import public_binding_from_spec
        from .trigger_event_vocabulary import FixedCounterTriggerEvent
        from ..rules.graveyard_self_return import owned_other_creature_death_condition

        spec = _spec("creature.dies", "owned_other_creature_death_paid_return", body,
                     "fixed-counter-graveyard-self-return-v1", "trigger-event-normalized-zone-change",
                     condition=owned_other_creature_death_condition(), active_zone="graveyard",
                     capabilities=(GRAVEYARD_SELF_ENTRY_CAPABILITY,))
        return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)
    if 'one or more' in split['head'].casefold():return None
    base=compile_binding(split['head']+', draw a card.')
    if base is None or not battlefield and base.public_state_condition is not None:return None
    if base.event.value == 'card.enter_graveyard':
        from ..rules.graveyard_self_return import land_arrival_condition
        from ..replacement.immutable import thaw_value
        if (battlefield or paid is None or paid['mana'].upper() != '{G}{G}'
                or thaw_value(base.event_condition) != land_arrival_condition()):
            return None
    elif base.event.value == 'creature.dies':
        return None
    elif base.event.value not in (GRAVEYARD_SELF_ENTRY_EVENTS if battlefield else GRAVEYARD_SELF_RETURN_EVENTS):
        return None
    if any(word in split['head'].casefold() for word in ('enchanted','equipped','this creature','this artifact','this enchantment')):return None
    condition=base.event_condition
    def owner_relative(value):
        if isinstance(value,dict):return {key:owner_relative(child) for key,child in value.items()}
        if isinstance(value,(list,tuple)):return [owner_relative(child) for child in value]
        return '$source.owner' if value=='$source.controller' else value
    return replace(base,body=body,public_active_zone='graveyard',public_condition=owner_relative(condition),
        public_mechanic=base.public_mechanic or (base.event_mechanics[0] if base.event_mechanics else 'cr-603-handling-triggered-abilities'),public_template_id='fixed-counter-graveyard-self-return-v1',
        public_capabilities=tuple(dict.fromkeys((*base.explicit_capabilities,
            GRAVEYARD_SELF_ENTRY_CAPABILITY if battlefield else GRAVEYARD_SELF_RETURN_CAPABILITY))),
        spell_subject=None,zone_subject=None)


def graveyard_self_return_result(binding,body,*,card_name):
    if binding.active_zone != "graveyard":
        return None
    from ..rules.graveyard_self_return import face_return
    if (binding.event.value == "permanent.turned_face_up"
            and GRAVEYARD_SELF_ENTRY_CAPABILITY in binding.explicit_capabilities
            and body.casefold().rstrip(".") == "return this card from your graveyard to the battlefield face up or face down"):
        return ("source-graveyard-face-choice-v1", (face_return(),), None,
                (GRAVEYARD_SELF_ENTRY_MECHANIC,)), False
    if binding.event.value == "creature.attacks":
        from .attacking_card_entry_templates import fixed_source_graveyard_attacking_entry_template

        entry = fixed_source_graveyard_attacking_entry_template(body)
        return (entry, False) if entry is not None else None
    result = _return_body(body,card_name,optional=False)
    if result is None:return None
    if result['destination'].casefold() == 'the battlefield':
        if GRAVEYARD_SELF_ENTRY_CAPABILITY not in binding.explicit_capabilities:return None
        return ('source-graveyard-battlefield-v1',({'op':'self_zone_move','origin':'graveyard',
            'destination':'battlefield','tapped':bool(result['tapped']),'source_form':'card',
            GRAVEYARD_SELF_ENTRY_VERSION:1},),None,(GRAVEYARD_SELF_ENTRY_MECHANIC,)),False
    if GRAVEYARD_SELF_RETURN_CAPABILITY not in binding.explicit_capabilities:return None
    return ('source-graveyard-hand-v1',({'op':'self_zone_move','origin':'graveyard','destination':'hand',
        'tapped':False,'source_form':'card',GRAVEYARD_SELF_RETURN_VERSION:1},),None,('source-graveyard-hand-return',)),False

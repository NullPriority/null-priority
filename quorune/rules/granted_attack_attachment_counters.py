from __future__ import annotations

"""Bind one granted attack to its Aura, attacker, and current attachment set."""

from collections.abc import Mapping

from ..attachments import attached_object_identity
from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import ContinuousObjectIdentity
from ..created_token_counter_model import (
    COUNTER_CREATED, CREATE_THEN_COUNTER, uses_attachment_count_counters,
    validate_created_token_counter,
)


ATTACK_ATTACHMENT_CONTEXT = 'granted_attack_attachment_counters'


def _identity(card):
    return ContinuousObjectIdentity(card.object_id, card.logical_object_id)


def _current_attachments(host, attacker):
    identity = _identity(attacker)
    attachments = set()
    for object_id in attacker.attachments:
        attachment = host.state.cards.get(object_id)
        if attachment is None or attached_object_identity(host.state.cards, attachment) != identity:
            continue
        _, subtypes, _ = type_parts(host._effective_card_data(attachment)['type_line'])
        if subtypes.intersection({'aura', 'equipment'}):
            attachments.add(_identity(attachment))
    return attachments


def is_granted_attachment_counter_program(program):
    return (program is not None and program.provenance.get('granted_only') is True
            and program.event == 'creature.attacks' and program.active_zone == 'battlefield'
            and program.event_condition == {'field': 'card', 'op': 'eq', 'value': '$source.ref'}
            and program.target_schema is None and not program.handlers
            and len(program.effects) == 1 and uses_attachment_count_counters(program.effects[0])
            and program.effects[0].get('op') == CREATE_THEN_COUNTER)


def granted_attack_attachment_context(host, source, program, grantor):
    attachment = host.state.cards.get(grantor.object_id) if grantor is not None else None
    if (not is_granted_attachment_counter_program(program) or attachment is None
            or _identity(attachment) != grantor
            or attached_object_identity(host.state.cards, attachment) != _identity(source)
            or 'aura' not in type_parts(host._effective_card_data(attachment)['type_line'])[1]):
        raise ValueError('Attachment-count trigger requires its current granting Aura and attacker')
    return {'attacker': _identity(source).to_dict(), 'grantor': grantor.to_dict(), 'last_known': None}


def _binding(context):
    binding = context[ATTACK_ATTACHMENT_CONTEXT]
    if not isinstance(binding, Mapping) or set(binding) != {'attacker', 'grantor', 'last_known'}:
        raise ValueError('Granted attack attachment information has unexpected fields')
    attacker = ContinuousObjectIdentity.from_dict(binding['attacker'])
    grantor = ContinuousObjectIdentity.from_dict(binding['grantor'])
    return binding, attacker, grantor


def attachment_count_departure_context(host, context, departing):
    binding, identity, _ = _binding(context)
    attacker = departing.get(identity.object_id)
    if attacker is None or attacker.zone != 'battlefield' or _identity(attacker) != identity:
        return None
    attachments = sorted(_current_attachments(host, attacker), key=lambda item: item.object_id)
    last_known = [attachment.to_dict() for attachment in attachments]
    return {**context, ATTACK_ATTACHMENT_CONTEXT: {**binding, 'last_known': last_known}}


def bind_attachment_count_counter_instruction(host, item, effect):
    if not uses_attachment_count_counters(effect):
        return effect
    validate_created_token_counter(effect, resolved=True)
    program = host.semantics.get(item.semantic_key)
    if (item.kind != 'triggered_ability' or not is_granted_attachment_counter_program(program)
            or ATTACK_ATTACHMENT_CONTEXT not in item.context):
        raise ValueError('Attachment-count instruction requires its granted attack occurrence')
    binding, identity, grantor = _binding(item.context)
    if identity.object_id != item.source_object_id or item.context.get('event') != 'creature.attacks':
        raise ValueError('Attachment-count instruction lost its original attacker')
    if effect['op'] != COUNTER_CREATED:
        return effect
    attacker = host.state.cards.get(identity.object_id)
    if (attacker is not None and attacker.zone == 'battlefield'
            and not attacker.phased_out and _identity(attacker) == identity):
        attachments = _current_attachments(host, attacker)
    else:
        last_known = binding['last_known']
        if not isinstance(last_known, (tuple, list)):
            raise ValueError('Departed attacker requires its last known attachments')
        attachments = {ContinuousObjectIdentity.from_dict(value) for value in last_known}
    return {**effect, 'amount': len(attachments - {grantor})}

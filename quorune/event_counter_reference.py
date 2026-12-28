from __future__ import annotations

"""Sealed public incarnation for one counter-result occurrence object."""

from collections.abc import Mapping
from .discard_effect_origin import DISCARD_BATCH_COUNTER_AMOUNT, DISCARD_BATCH_DAMAGE_AMOUNT, DISCARD_BATCH_TOKEN_QUANTITY
from .damage_recipient_model import (DAMAGE_PERMANENT_OBJECT,DAMAGE_PERMANENT_CONTEXT,
    uses_damaged_permanent,capture_damaged_permanent)
from .transform_timestamp_model import TRANSFORM_EVENT
from .face_up_effect_model import TURN_FACE_UP_EVENT

EVENT_COUNTER_OBJECT='$event.counter_object'
EVENT_ENTRY_OBJECT='$event.entry_object'
EVENT_COUNTER_CONTEXT='event_counter_recipient'
DAMAGE_DEALER_PERMANENT = "$event.damage_dealer_permanent"
DAMAGE_DEALER_PERMANENT_CONTEXT = "damage_dealer_permanent"
POWER_COST_PERMANENT = "$event.power_cost_permanent"
BLOCK_COUNTERPART_OBJECT = '$event.block_counterpart'
BLOCK_COUNTERPART_CONTEXT = 'block_counterpart_recipient'


def attached_attack_counter_context_matches(*, event, active_zone, event_condition):
    """Check the normalized attachment and one declared-attacker occurrence."""
    return event == "creature.attacks" and active_zone == "battlefield" and event_condition == {
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    }


def _uses_event_counter_reference(value, references):
    if isinstance(value, Mapping):
        return any(_uses_event_counter_reference(child, references) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_uses_event_counter_reference(child, references) for child in value)
    return value in references


def uses_modal_event_counter_recipient(target_schema):
    """Inspect branch instructions before the controller announces a mode."""
    if not isinstance(target_schema, Mapping):
        return False
    modes = target_schema.get("modes")
    return isinstance(modes, Mapping) and any(
        isinstance(mode, Mapping)
        and _uses_event_counter_reference(mode.get("effects"), (EVENT_COUNTER_OBJECT,))
        for mode in modes.values()
    )


def event_counter_recipient_context(program,event,context):
    if uses_damaged_permanent(program.effects):return capture_damaged_permanent(event,context)
    def uses_pair(value):
        if isinstance(value, Mapping):return any(uses_pair(child) for child in value.values())
        if isinstance(value, (list, tuple)):return any(uses_pair(child) for child in value)
        return value == BLOCK_COUNTERPART_OBJECT
    if uses_pair(program.effects):
        from .block_transitions import BlockTransitionEvent
        transition = BlockTransitionEvent.from_dict(context.get('block_transition'))
        reference = context.get('card')
        counterpart = context.get('blocked_attacker') if event == 'creature.blocks' else context.get('blocking_creature') if event == 'creature.becomes_blocked_by' else None
        participants = {participant.reference: participant for participant in transition.participants}
        actor, other = participants.get(reference), participants.get(counterpart)
        if actor is None or other is None:
            raise ValueError('Block counterpart requires two sealed transition participants')
        attacker, blocker = (other, actor) if event == 'creature.blocks' else (actor, other)
        if not any(row.attacker_object_id == attacker.object_id and row.blocker_object_id == blocker.object_id
                   for row in transition.assignments):
            raise ValueError('Block counterpart is not the selected blocking pair')
        return {BLOCK_COUNTERPART_CONTEXT: {'reference': other.reference, 'logical_object_id': other.logical_object_id}}
    if _uses_event_counter_reference(program.effects, (DAMAGE_DEALER_PERMANENT,)):
        if event != 'damage.dealt':
            raise ValueError('An original damage dealer requires its committed damage occurrence')
        dealer = event_object_identity(event, context) if context.get('source_zone') == 'battlefield' else None
        return {DAMAGE_DEALER_PERMANENT_CONTEXT: dealer}
    if not (
        _uses_event_counter_reference(program.effects, (EVENT_COUNTER_OBJECT, "$event.permanent_object"))
        or uses_modal_event_counter_recipient(program.target_schema)
        or _uses_event_counter_reference(program.target_schema, ("$event.permanent_object",))
    ):
        return {}
    return {EVENT_COUNTER_CONTEXT:event_object_identity(event,context)}


def event_object_identity(event,context):
    """Seal the existing single public occurrence without a result-family dependency."""
    reference=context.get('card');identity=None
    if event in {'creature.enter','permanent.enter','counter.put','object.became_target'}:identity=context.get('card_object_identity')
    elif event == "permanent.connives":
        reference = context.get("conniver")
        identity = context.get("conniver_logical_object_id")
    elif event=='damage.dealt':identity=context.get('source_logical_object_id')
    elif event in {'damage.received','combat.damage.received'}:
        if context.get('target_kind')!='permanent':raise ValueError('Received event object must be a permanent')
        identity=context.get('target_logical_object_id')
    elif event in {'permanent.tap','permanent.untap','land.tapped_for_mana'}:identity=context.get('card_object_identity')
    elif event in {TRANSFORM_EVENT, TURN_FACE_UP_EVENT}:identity=context.get("logical_object_id")
    elif event=='creature.attacks':
        from .attack_transition_model import AttackTransitionEvent
        transition=AttackTransitionEvent.from_dict(context.get('attack_transition'))
        participant=next((p for p in transition.participants if p.reference==reference),None)
        identity=participant.logical_object_id if participant is not None else None
    elif event in {'creature.blocks', 'creature.becomes_blocked'}:
        from .block_transitions import BlockTransitionEvent
        transition = BlockTransitionEvent.from_dict(context.get('block_transition'))
        participant_ids = (
            {assignment.blocker_object_id for assignment in transition.assignments}
            if event == 'creature.blocks' else transition.blocked_attacker_ids
        )
        participant = next((p for p in transition.participants if p.reference == reference
                            and p.object_id in participant_ids), None)
        identity = participant.logical_object_id if participant is not None else None
    if type(reference) is not str or not reference or type(identity) is not str or not identity:
        raise ValueError('Counter event recipient has no sealed public incarnation')
    return {'reference':reference,'logical_object_id':identity}


def _resolve_public_incarnation(host,value):
    if (not isinstance(value,Mapping) or set(value)!={'reference','logical_object_id'}
            or any(type(value[k]) is not str or not value[k] for k in value)):
        raise ValueError('Counter event recipient snapshot is missing or malformed')
    # A downstream action consumes the reference alone. Never let iteration
    # order choose between two incarnations bearing that same reference.
    matches = (card for card in host.state.cards.values() if card.ref == value['reference'])
    card = next(matches, None)
    if next(matches, None) is not None:
        raise ValueError('Ambiguous public event object reference')
    if card is None or card.zone != 'battlefield' or card.phased_out:
        return None
    return card.ref if card.logical_object_id == value['logical_object_id'] else None


def resolve_event_counter_recipient(host,item):
    return _resolve_public_incarnation(host,item.context.get(EVENT_COUNTER_CONTEXT))


def resolve_block_counterpart_recipient(host, item):
    return _resolve_public_incarnation(host, item.context.get(BLOCK_COUNTERPART_CONTEXT))


def resolve_sealed_event_object_value(host, item, value):
    if value == DISCARD_BATCH_TOKEN_QUANTITY:
        from .rules.discarded_card_exile import read_controller_discard_count_or_copy

        return True, read_controller_discard_count_or_copy(item)
    if value == DISCARD_BATCH_DAMAGE_AMOUNT:
        from .rules.discarded_card_exile import read_controller_discard_damage_count

        return True, read_controller_discard_damage_count(item)
    if value == DISCARD_BATCH_COUNTER_AMOUNT:
        from .rules.discarded_card_exile import read_controller_discard_count

        return True, read_controller_discard_count(item)
    if value == "$event.declared_attack_counter_members":
        from .rules.attack_batches import DECLARED_ATTACK_COUNTER_FIELD, validate_declared_attack_counter_members

        return True, validate_declared_attack_counter_members(item.context.get(DECLARED_ATTACK_COUNTER_FIELD))
    if value == "$event.matched_arrival_count":
        from .rules.aggregated_arrival_counters import matched_arrival_identities

        return True, len(matched_arrival_identities(item.context))
    if value in {"$event.counter_threshold_count", "$source.depletion_counter_count"}:
        from .rules.event_counter_threshold import current_source_depletion_count, event_counter_threshold_count

        count = current_source_depletion_count if value == "$source.depletion_counter_count" else event_counter_threshold_count
        return True, count(host, item)
    if value==DAMAGE_PERMANENT_OBJECT:
        return True,_resolve_public_incarnation(host,item.context.get(DAMAGE_PERMANENT_CONTEXT))
    if value == POWER_COST_PERMANENT:
        from .crew import validated_power_cost_recipient

        return True, _resolve_public_incarnation(host, validated_power_cost_recipient(host, item))
    if value == BLOCK_COUNTERPART_OBJECT:
        return True, resolve_block_counterpart_recipient(host, item)
    if value == DAMAGE_DEALER_PERMANENT:
        if item.context.get("event") != "damage.dealt" or DAMAGE_DEALER_PERMANENT_CONTEXT not in item.context:
            raise ValueError("An original damage dealer requires its sealed damage occurrence")
        dealer = item.context[DAMAGE_DEALER_PERMANENT_CONTEXT]
        return True, _resolve_public_incarnation(host, dealer) if dealer is not None else None
    if value in {EVENT_ENTRY_OBJECT, EVENT_COUNTER_OBJECT, '$event.permanent_object'}:
        resolver = resolve_entry_event_counter_recipient if value == EVENT_ENTRY_OBJECT else resolve_event_counter_recipient
        return True, resolver(host, item)
    return False, None


def resolve_entry_event_counter_recipient(host,item):
    reference=item.context.get('card');identity=item.context.get('card_object_identity')
    if type(reference) is not str or type(identity) is not str or not identity:
        raise ValueError('Entry event object identity is unavailable')
    return _resolve_public_incarnation(host,{'reference':reference,'logical_object_id':identity})

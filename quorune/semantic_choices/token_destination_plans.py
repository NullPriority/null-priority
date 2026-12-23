"""Shared replacement-aware destination plans for creatures entering attacking."""
from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from ..rules.attacking_card_entry import merge_attacking_recipients
from ..semantic_runtime.intents import CreateTokenIntent
from .model import (AutoContinue, DecisionMapChoice, SemanticChoiceCompletion,
    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest)
from .model import automatic_preparation, intent_completion, requested_preparation


def attacking_opponents(query, actor):
    from ..rules.influence import InfluenceError, opponents_for

    try:
        return opponents_for(tuple(query.active_seats), actor, getattr(query, "team_groups", ()))
    except InfluenceError as exc:
        raise SemanticChoiceError("Invalid combat opponent snapshot") from exc


def legal_attacking_destinations(query, actor):
    opponents = attacking_opponents(query, actor)
    destinations = set(opponents)
    for row in query.objects(zones=('battlefield',)):
        if 'planeswalker' in row.types and row.controller in opponents:
            destinations.add(row.ref)
        elif 'battle' in row.types and row.battle_protector in opponents:
            destinations.add(row.ref)
    seat_order = {seat: index for index, seat in enumerate(query.seats)}
    return tuple(sorted(destinations, key=lambda value: (
        0 if value in seat_order else 1, seat_order.get(value, 0), value)))


def _attack_slots(preview):
    """Keep replacement expansion order, including already fixed slots."""
    slots = []
    for row in preview:
        group = row.get('_attacking_group')
        if group is None:
            continue
        try:
            target = merge_attacking_recipients(None, row.get('attacking'), token_refs=True)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if group != 'any':
            raise SemanticChoiceError('Malformed attacking token instruction')
        slots.extend([target] * int(row.get('quantity', 1)))
    return tuple(slots)


def prepare_attacking_destinations(effect, context, *, operation, label, prefix):
    destinations = legal_attacking_destinations(context.query, context.actor)
    if not destinations:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason='no defending recipient',
        )
    preview = tuple(context.query.token_creation_preview())
    slots = _attack_slots(preview)
    if not preview:
        raise SemanticChoiceError(f'{label} token replacement preview is malformed')
    token_ids = tuple(f'{prefix}:{index}' for index, target in enumerate(slots) if target is None)
    continuation = FrozenMap({**dict(effect), '_choice_actor': context.actor,
        '_token_ids': token_ids, '_destinations': destinations,
        '_stack_label': context.stack_label, '_preview_specs': preview})
    if slots and not token_ids:
        from .attacking_tokens import ATTACKING_TOKEN_DESTINATION_OPERATION
        from ..created_token_cleanup import CreatedTokenCleanupPlan

        mobilize = operation == ATTACKING_TOKEN_DESTINATION_OPERATION
        cleanup = (CreatedTokenCleanupPlan.from_dict(effect['_token_cleanup_plan'])
                   if '_token_cleanup_plan' in effect else None)
        result = complete_attacking_destinations(continuation, {'attacking': {}}, context.query,
            name=effect.get('name', ''), tapped=True if mobilize else effect['tapped'],
            sacrifice=mobilize, label=label, token_cleanup=cleanup)
        return automatic_preparation(
            continuation_effect=continuation,
            intents=result.intents,
            reason='fixed token recipients',
        )
    return requested_preparation(
        prompt=f'Choose what each {label} token is attacking.',
        choice=DecisionMapChoice(field_name='attacking', legal_refs=token_ids,
            required=len(token_ids), legal_values=destinations),
        public_context=FrozenMap({'stack': context.stack_ref, 'operation': operation,
            'destinations': destinations}),
        continuation_effect=continuation,
    )


def complete_attacking_destinations(effect, response, query, *, name, tapped, sacrifice, label, token_cleanup=None):
    raw = response.get('attacking')
    if not isinstance(raw, Mapping):
        raise SemanticChoiceError(f'{label} assignments must be an object map')
    decisions = {str(key): str(value) for key, value in raw.items()}
    token_ids = tuple(str(value) for value in effect.get('_token_ids', ()))
    destinations = set(str(value) for value in effect.get('_destinations', ()))
    actor = str(effect.get('_choice_actor') or '')
    if (set(decisions) != set(token_ids) or any(value not in destinations for value in decisions.values())
            or not destinations.issubset(set(legal_attacking_destinations(query, actor)))
            or tuple(query.token_creation_preview()) != tuple(effect.get('_preview_specs', ()))):
        raise SemanticChoiceError(f'{label} assignments are stale or incomplete')
    slots = _attack_slots(effect.get('_preview_specs', ()))
    if len(token_ids) != slots.count(None) or len(set(token_ids)) != len(token_ids):
        raise SemanticChoiceError(f'{label} recipient slot count changed')
    chosen = iter(decisions[token_id] for token_id in token_ids)
    assignments = tuple(target if target is not None else next(chosen) for target in slots)
    return intent_completion(
        intent=CreateTokenIntent(actor=actor, controller=actor,
            name=name, quantity=int(effect.get('quantity', 0)),
            characteristics=FrozenMap(dict(effect.get('characteristics') or {})), tapped=tapped,
            copy_of=effect.get('copy_of'),
            copy_snapshot=FrozenMap(effect['copy_snapshot']) if 'copy_snapshot' in effect else None,
            attacking_assignments=assignments,
            attacking_groups=tuple('any' for _ in range(int(effect.get('quantity', 0)))),
            sacrifice_at_end_step=sacrifice, token_cleanup=token_cleanup, reason=str(effect.get('_stack_label') or label),
            replacement_selections=tuple(effect.get('_replacement_selections', ()))),
    )

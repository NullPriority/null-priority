"""Public counted reveal using existing owned zone and random-bottom intents."""
from dataclasses import dataclass
from collections.abc import Mapping
from _quorune_rules_native import native_counted_reveal_state, native_reveal_until_count
from ..object_predicate import ObjectQuerySpec
from ..object_query import object_matches_query
from ..replacement.immutable import FrozenMap
from ..rules.cast_x_reveal_creatures import OPERATION, DEPENDENCIES, ORDER_FIELD, STATE_FIELD
from ..rules.library_selection import LibrarySelectionArrangement, LibrarySelectionObjectIdentity
from ..semantic_runtime.intents import RevealLibraryCardsIntent, LibrarySelectionIntent
from ..semantic_runtime.revealed_remainder_intent import RevealedRemainderMoveIntent
from .model import (AutoContinue, OrderingChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest)
from .model import automatic_preparation, intent_completion, requested_preparation
from .intent_replacement import serialized_replacement_selections
from ..graveyard_arrival_order_model import GraveyardArrivalOrders

_BASE = {'op', 'schema_version', 'player', 'stop_count'}
_QUERY = ObjectQuerySpec(zones=('library',), types_any=('creature',))


def _identity(row):
    return LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref)


def _snapshot(query, actor):
    rows = tuple(query.object(ref, zones=('library',)) for ref in query.library_refs(actor, top_first=True))
    if any(row is None or row.owner != actor or not row.physical_card or not row.logical_object_id for row in rows):
        raise SemanticChoiceError('A counted reveal requires owned physical library cards')
    if len({row.object_id for row in rows}) != len(rows):
        raise SemanticChoiceError('A counted reveal requires distinct library incarnations')
    return rows


def _state(effect, actor):
    decoded = native_counted_reveal_state(effect, actor)
    if decoded is None:
        raise SemanticChoiceError('Counted reveal lost its controller, count or sealed partition')
    phase, selected = decoded
    if phase == 'start':
        return None, (), ()
    looked = tuple(LibrarySelectionObjectIdentity.from_dict(row) for row in effect[STATE_FIELD]['looked'])
    return phase, looked, tuple(selected)


def _next(effect, phase, looked, selected):
    return FrozenMap({**{key: effect[key] for key in _BASE}, STATE_FIELD: {
        'phase': phase, 'looked': tuple(row.to_dict() for row in looked), 'selected': selected}})


@dataclass(frozen=True, slots=True)
class CastXCreatureRevealHandler:
    operation: str = OPERATION
    handler_id: str = 'choice.library.cast-x-creature-reveal.v1'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('107.3a', '400.7', '401.4', '608.2c', '609.3', '701.20a')
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ('schema_version', 'player', 'stop_count', STATE_FIELD, ORDER_FIELD)
    private_data: tuple[str, ...] = ('library prefix before its public reveal',)
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ('RevealLibraryCardsIntent', 'RevealedRemainderMoveIntent', 'LibrarySelectionIntent')
    replay_fixture: str = 'cast-x-creature-reveal'
    test_modules: tuple[str, ...] = ('tests.test_old_stickfingers_c9',)

    def prepare(self, effect, context):
        actor = context.actor
        if actor != context.stack_controller or actor not in context.query.active_seats:
            raise SemanticChoiceError('Only the resolving controller may reveal this library')
        phase, looked, selected = _state(effect, actor)
        if phase is None:
            if effect['stop_count'] == 0:
                return automatic_preparation(continuation_effect=FrozenMap(effect), reason='Zero cards are revealed.')
            rows = _snapshot(context.query, actor)
            flags = [object_matches_query(row, _QUERY) for row in rows]
            matching, rest = native_reveal_until_count(flags, effect['stop_count'])
            indices = sorted((*matching, *rest))
            prefix = tuple(rows[index] for index in indices)
            if not prefix:
                return automatic_preparation(continuation_effect=FrozenMap(effect), reason='The library is empty.')
            looked = tuple(_identity(row) for row in prefix)
            selected = tuple(rows[index].ref for index in matching)
            reveal = RevealLibraryCardsIntent(actor, actor, actor, tuple(row.ref for row in prefix),
                context.stack_label, public=True, announce_public_prefix=True)
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intent=reveal,
                reason='Move the matching revealed cards.',
                prepend_effects=(_next(effect, 'graveyard', looked, selected),),
            )
        refs = tuple(row.ref for row in looked)
        if phase == 'graveyard':
            rows = _snapshot(context.query, actor)
            if tuple(_identity(row) for row in rows[:len(looked)]) != looked:
                raise SemanticChoiceError('The original public library prefix changed')
            actual = tuple(row.ref for row in rows[:len(looked)] if object_matches_query(row, _QUERY))
            if actual != selected:
                raise SemanticChoiceError('The original revealed creature partition changed')
            intent = RevealedRemainderMoveIntent(actor=actor, object_refs=selected, expected_zones=('library',),
                destination='graveyard', reason=context.stack_label, owned_only=True) if selected else None
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intents=(intent,) if intent else (),
                reason='Put the remaining revealed cards on the bottom.',
                prepend_effects=(_next(effect, 'bottom', looked, selected),),
            )
        remaining = tuple(identity for identity in looked if identity.ref not in selected)
        rows = tuple(context.query.object(identity.ref, zones=('library',)) for identity in remaining)
        if any(row is None or _identity(row) != identity or row.owner != actor for row, identity in zip(rows, remaining)):
            raise SemanticChoiceError('The unreplaced revealed remainder changed')
        if not remaining:
            return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No cards remain to bottom.')
        # A replacement may have put a selected creature back in the library.
        # Retain every current card above the last original remainder at the top;
        # only the original nonmatching group is randomly moved to the bottom.
        current = _snapshot(context.query, actor)
        needed = {identity.ref for identity in remaining}
        last = max(index for index, row in enumerate(current) if row.ref in needed)
        prefix = current[:last + 1]
        if {row.ref for row in prefix if row.ref in needed} != needed:
            raise SemanticChoiceError('The revealed remainder is no longer in its owner library')
        retained = tuple(row.ref for row in prefix if row.ref not in needed)
        arrangement = LibrarySelectionArrangement(looked=tuple(_identity(row) for row in prefix),
            selected_refs=retained, remainder_refs=tuple(row.ref for row in prefix if row.ref in needed),
            selected_destination='library_top', remainder_destination='library_bottom', remainder_order='random')
        intent = LibrarySelectionIntent(actor=actor, player=actor, arrangement=arrangement, reason=context.stack_label,
            source_stack_ref=context.stack_ref, looked_are_public=False, selected_are_public=False)
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=intent,
            reason='The remaining cards are randomly bottomed.',
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        phase, looked, selected = _state(effect, actor)
        retained = effect.get(ORDER_FIELD)
        if (phase != 'graveyard' or not isinstance(retained, Mapping)
                or set(retained) != {'orders', 'replacement_selections'}
                or set(response) - {'action', 'action_id', 'choice_schema', 'cards'} or 'cards' not in response):
            raise SemanticChoiceError('Only the original graveyard order can be chosen')
        orders = GraveyardArrivalOrders.from_dict(retained['orders'])
        group = orders.current_group
        if group is None or group.owner != actor or len(orders.groups) != 1:
            raise SemanticChoiceError('The graveyard order belongs to its original owner')
        rows = _snapshot(query, actor)
        if tuple(_identity(row) for row in rows[:len(looked)]) != looked:
            raise SemanticChoiceError('The revealed prefix changed before ordering')
        intent = RevealedRemainderMoveIntent(actor=actor, object_refs=selected, expected_zones=('library',),
            destination='graveyard', reason=continuation.note or 'Put the revealed creatures into the graveyard.',
            owned_only=True, graveyard_orders=orders.submit(actor, response['cards']),
            replacement_selections=tuple(retained['replacement_selections']))
        return intent_completion(intent=intent, prepend_effects=(_next(effect, 'bottom', looked, selected),))


def prepare_cast_x_graveyard_order(host, continuation, intent, required, *, index, count):
    orders = required.orders
    group = orders.current_group
    if index != 0 or count != 1 or group is None or len(orders.groups) != 1 or group.owner != intent.actor:
        raise SemanticChoiceError('Counted reveal ordering requires its actual owned arrivals')
    objects = []
    for ref, identity in group.members:
        card = host.state.cards.get(identity.object_id)
        if (card is None or card.ref != ref or card.logical_object_id != identity.logical_object_id
                or card.owner != group.owner or ref not in intent.object_refs or card.zone != 'library'):
            raise SemanticChoiceError('A revealed arrival changed before its order choice')
        objects.append({'id': ref, 'name': card.printed_name})
    retained = {'orders': orders.to_dict(),
                'replacement_selections': serialized_replacement_selections(intent.replacement_selections)}
    return group.owner, requested_preparation(
        prompt='Order the cards entering your graveyard from bottom to top.',
        choice=OrderingChoice('cards', group.refs, visibility='actor_private',
            schema_extras=FrozenMap({'order': 'bottom_to_top'})),
        public_context=FrozenMap({'operation': OPERATION, 'stack': continuation.stack_ref, 'objects': objects}),
        continuation_effect=FrozenMap({**continuation.effect, ORDER_FIELD: retained}),
    )

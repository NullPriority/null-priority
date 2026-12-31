"""Retain only committed discard occurrences of the sealed hand incarnations."""
from ..discard_result_model import (
    DISCARD_TYPES_OFFER, DISCARD_TYPES_SELECTED, DISCARD_TYPES_VERSION,
    CommittedDiscardTypes, PlayerDiscardCounts,
)
from ..whole_hand_discard import whole_hand_input_snapshot
from ..whole_hand_discard_model import DiscardWholeHandsIntent
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap


def discard_result_hand_snapshot(host, actor, effect):
    from ..discard_result_model import (
        DISCARD_GRAVEYARD_ORDER_FIELD, DISCARD_RESULT_OPERATION, SELECTED_LAND_DISCARD_FIELD,
        event_discard_player_departed, is_ordered_group_discard, ordered_group_discard_players, validate_discard_draw,
    )
    if effect.get('op') != DISCARD_RESULT_OPERATION:return None
    if DISCARD_GRAVEYARD_ORDER_FIELD in effect:
        from ..graveyard_arrival_order_model import GraveyardArrivalOrders

        try:
            pending = GraveyardArrivalOrders.from_dict(effect[DISCARD_GRAVEYARD_ORDER_FIELD]["orders"])
        except (ValueError, TypeError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        if pending.current_group is None or pending.current_group.owner != actor:
            raise GameRuleError("The decision actor must be the pending graveyard owner")
        fields = {DISCARD_GRAVEYARD_ORDER_FIELD}
        if is_ordered_group_discard(effect):
            fields.add("player")
        effect = {k: v for k, v in effect.items() if k not in fields}
        actor = effect["actor"]
    validate_discard_draw(effect)
    if event_discard_player_departed(effect, seats=host.seats, active_seats=host.active_seats):
        return None
    players = (ordered_group_discard_players(effect, host.apnap_order())
               if is_ordered_group_discard(effect) else effect["players"])
    snapshot = whole_hand_input_snapshot(host, {'op': 'discard_whole_hands', 'actor': actor, 'players': players}, actor=actor)
    hands = FrozenMap({row['seat']: sorted(row['members'], key=lambda member: member['object_id'])
                       for row in snapshot['hands']})
    if effect["schema_version"] == DISCARD_TYPES_VERSION:
        if actor != effect["actor"]:
            raise GameRuleError("Only the resolving controller may discard their hand")
        if DISCARD_TYPES_OFFER in effect and FrozenMap({actor: effect[DISCARD_TYPES_OFFER]}) != hands:
            raise GameRuleError("The hand changed after the private discard offer")
        if DISCARD_TYPES_SELECTED in effect:
            selected = FrozenMap({actor: effect[DISCARD_TYPES_SELECTED]})
            if (len(selected[actor]) != min(effect["count"], len(hands[actor]))
                    or any(member not in hands[actor] for member in selected[actor])):
                raise GameRuleError("The discard selection no longer matches the resulting hand")
            return selected
        return hands
    if SELECTED_LAND_DISCARD_FIELD not in effect:
        return hands
    selected = tuple(FrozenMap(row) for row in effect[SELECTED_LAND_DISCARD_FIELD])
    if actor != effect['actor'] or any(member not in hands[actor] for member in selected):
        raise GameRuleError('The selected land discard no longer matches the retained hand')
    return FrozenMap({actor: selected})


def _commit_selected_discards(sink, intent, current):
    from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
    from ..zone_trigger_events import ZoneTransitionKind

    selections = intent.hands[intent.actor]
    if any(member not in current[intent.actor] for member in selections):
        raise GameRuleError('A selected hand incarnation changed before discard')
    types = {}
    for member in selections:
        card = sink.state.cards[member['object_id']]
        data = sink._effective_card_data(card)
        card_types = sink._type_parts(str(data.get('type_line') or ''))[0]
        if intent.selected_lands and 'land' not in card_types:
            raise GameRuleError('The selected card must still be a land')
        types[member["logical_object_id"]] = frozenset(card_types)
    move = MoveObjectsSimultaneouslyIntent(
        actor=intent.actor, object_refs=tuple(member['ref'] for member in selections), expected_zones=('hand',),
        destination='graveyard', reason=intent.reason, transition_kind=ZoneTransitionKind.DISCARD,
        replacement_selections=intent.replacement_selections, owned_only=True,
        discard_effect_origin=intent.discard_effect_origin,
    )
    sink.move_objects_simultaneously_intent(
        move, graveyard_orders=intent.graveyard_orders, require_graveyard_order=True,
    )
    return types


def _require_discard_types_parent(sink, intent, current):
    from ..stack_resolution import live_resolution_item
    from .discard_result_shapes import is_closed_discard_types_program

    origin = intent.discard_effect_origin
    if origin is None or origin.kind not in {"spell", "spell_copy"} or origin.controller != intent.actor:
        raise GameRuleError("Discarded types require their original resolving spell")
    item = live_resolution_item(sink, origin.stack_ref)
    program = sink.semantics.get(item.semantic_key)
    if (item.kind != origin.kind or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True
            or type(item.x_value) is not int or item.x_value <= 0
            or len(intent.hands[intent.actor]) != min(item.x_value, len(current[intent.actor]))
            or program is None or not is_closed_discard_types_program(program)
            or not sink.semantic_program_is_current_trusted(program)):
        raise GameRuleError("The announced X, resolving discard source or committed selection changed")


def committed_discard_types(sink, intent, events, types):
    """CR 701.9c. An unrevealed discard to a hidden zone has no defined characteristics."""
    from ..connive import connive_discard_characteristic_ids

    committed = committed_discard_members(events, ((intent.actor, identity) for identity in types))
    defined = connive_discard_characteristic_ids(sink, intent.actor, {"_discards": types})
    union = {kind for identity in defined if (intent.actor, identity) in committed for kind in types[identity]}
    return CommittedDiscardTypes(((intent.actor, len(committed)),), tuple(sorted(union)))


def committed_discard_members(events, members):
    selected = {tuple(member) for member in members}
    return frozenset((event.actor, event.object_incarnation) for event in events
                     if (event.actor, event.object_incarnation) in selected)


def execute_discard_result(sink, intent):
    from ..semantic_runtime.whole_hand_discard import execute_whole_hand_discard
    snapshot = whole_hand_input_snapshot(sink, {'op': 'discard_whole_hands', 'actor': intent.actor, 'players': list(intent.players)}, actor=intent.actor)
    current = FrozenMap({row['seat']: sorted(row['members'], key=lambda member: member['object_id']) for row in snapshot['hands']})
    if intent.selected_types:
        _require_discard_types_parent(sink, intent, current)
    elif not intent.selected_lands and current != intent.hands:
        raise GameRuleError('Retained whole-hand discard membership changed')
    before = len(tuple(sink._current_turn_history('card_discarded')))
    if intent.selected_lands or intent.selected_types:
        types = _commit_selected_discards(sink, intent, current)
    else:
        execute_whole_hand_discard(
            sink, DiscardWholeHandsIntent(intent.actor, intent.players, intent.reason, intent.replacement_selections,
                                          effect_origin=intent.discard_effect_origin),
            graveyard_orders=intent.graveyard_orders, require_graveyard_order=intent.require_graveyard_order,
        )
    events = tuple(sink._current_turn_history('card_discarded'))[before:]
    if intent.selected_types:
        return committed_discard_types(sink, intent, events, types)
    return PlayerDiscardCounts(tuple((player, len(committed_discard_members(
        events, ((player, member["logical_object_id"]) for member in intent.hands[player]),
    ))) for player in intent.players))

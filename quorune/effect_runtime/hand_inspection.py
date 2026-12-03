from __future__ import annotations

"""Authoritative knowledge mutation for one inspected player hand."""

from typing import Any

from ..discard_effect_origin import DISCARD_EVENT_JOURNAL_VERSION
from ..errors import GameRuleError
from ..rules.hand_inspection import InspectHandIntent
from ..zone_transition_journal import journal_public_stack_source


def validate_entry_hand_reveal(host: Any,selection: Any) -> Any:
    """Preflight one retained private selection before any simultaneous move."""
    from collections.abc import Mapping
    if selection is None or selection=='declined':return None
    fields={'object_id','logical_object_id','ref','player','oracle_id','name'}
    if not isinstance(selection,Mapping) or set(selection)!=fields or any(type(selection[key]) is not str or not selection[key] for key in fields):
        raise GameRuleError('Entry hand reveal identity is malformed')
    actor=selection['player'];card=host.state.cards.get(selection['object_id'])
    if (actor not in host.active_seats or card is None or card.ref!=selection['ref']
            or card.logical_object_id!=selection['logical_object_id'] or card.zone!='hand'
            or card.owner!=actor or card.oracle_id!=selection['oracle_id']
            or card.object_id not in host.state.players[actor].zones['hand']):
        raise GameRuleError('Entry hand reveal lost its original private card')
    return card


def commit_entry_hand_reveal(host: Any,selection: Any,*,source_ref: str) -> None:
    """Publish the preflighted snapshot even when its card entered simultaneously."""
    commit_selected_hand_reveal(host, selection, source_ref=source_ref,
        summary='A card was revealed for battlefield entry.')


def commit_selected_hand_reveal(host: Any, selection: Any, *, source_ref: str, summary: str) -> None:
    """Publish only one selected card, retaining knowledge without a lasting reveal."""
    if selection is None or selection=='declined':return
    actor=selection['player'];card=host.state.cards.get(selection['object_id'])
    if card is not None and card.logical_object_id==selection['logical_object_id']:
        card.known_to=sorted(set(card.known_to).union(host.seats))
    source = _hand_inspection_source(host, source_ref)
    host._log(actor,'card.reveal',summary,
        {'player':actor,'object':selection['ref'],'card':selection['name'],'source':source_ref, **source},
        changed_objects=[selection['object_id']],changed_players=[actor])


def commit_selected_resolution_hand_reveal(host, intent):
    """Publish the exact resolving controller's chosen hand incarnation."""
    item = next((entry for entry in host.state.stack if entry.ref == intent.stack_ref), None)
    card = host.state.cards.get(intent.object_id)
    if (item is None or item.controller != intent.actor or not item.context.get("currently_resolving")
            or card is None or not card.is_card_object or card.face_down):
        raise GameRuleError("Selected hand reveal requires its exact resolving controller and card")
    snapshot = {
        "object_id": intent.object_id, "logical_object_id": intent.logical_object_id,
        "ref": intent.ref, "player": intent.actor, "oracle_id": card.oracle_id, "name": card.printed_name,
    }
    validate_entry_hand_reveal(host, snapshot)
    commit_selected_hand_reveal(host, snapshot, source_ref=intent.source_ref,
                                summary="A selected hand card was revealed.")
    return card.ref


def commit_colored_hand_reveal(host: Any, intent: Any) -> tuple[str, ...]:
    """Preflight the entire immutable group before publishing any card."""
    from ..semantic_runtime.colored_hand_reveal import RevealColoredHandCardsIntent
    if not isinstance(intent,RevealColoredHandCardsIntent):raise GameRuleError('Colored reveal intent must be typed')
    selections=[]
    for row in intent.snapshots:
        card=host.state.cards.get(row['object_id'])
        if card is None or not card.is_card_object:
            raise GameRuleError('Colored reveal lost its original hand card')
        selection={key:value for key,value in row.items() if key != "mana_value"}
        selection["oracle_id"] = card.oracle_id
        card=validate_entry_hand_reveal(host,selection)
        data = host._effective_card_data(card)
        if intent.color is None:
            from ..public_quantity_reductions import public_mana_value

            if ("land" in host._type_parts(data["type_line"])[0]
                    or public_mana_value(data) != row["mana_value"]):
                raise GameRuleError("Nonland reveal changed its original card or mana value")
        elif intent.color not in data.get('colors',[]):
            raise GameRuleError('Colored reveal card no longer matches its color')
        selections.append(selection)
    for selection in selections:
        commit_selected_hand_reveal(host,selection,source_ref=intent.source_ref,
            summary='A selected hand card was revealed.')
    return tuple(selection['ref'] for selection in selections)


def _commit_selected_hand_inspection(host, intent, cards):
    item = next((entry for entry in host.state.stack if entry.ref == intent.scoped_stack_ref), None)
    selected = tuple(card for card in cards if card.ref in intent.refs)
    if (
        item is None or item.controller != intent.actor or not item.context.get("currently_resolving")
        or len(intent.refs) != min(3, len(cards)) or len(selected) != len(intent.refs)
        or any(not card.is_card_object for card in selected)
    ):
        raise GameRuleError("Selected hand reveal requires its exact resolving subset")
    snapshots = tuple({
        "object_id": card.object_id, "logical_object_id": card.logical_object_id,
        "ref": card.ref, "player": intent.player, "oracle_id": card.oracle_id,
        "name": host.display_name(card.object_id),
    } for card in selected)
    for snapshot in snapshots:
        validate_entry_hand_reveal(host, snapshot)
    for snapshot in snapshots:
        begin_stack_cost_hand_reveal(
            host, snapshot, item=item, source_ref=item.ref,
            summary="A selected card was revealed from hand.",
        )
    return intent.refs


def commit_hand_inspection(
    host: Any,
    intent: InspectHandIntent,
) -> tuple[str, ...]:
    """Record exactly one public reveal or controller-private hand look."""

    host._require_seat(intent.actor, in_game=True)
    host._require_seat(intent.player, in_game=True)
    hand_ids = tuple(host.state.players[intent.player].zones["hand"])
    cards = tuple(host.state.cards[object_id] for object_id in hand_ids)
    if intent.scoped_stack_ref is not None:
        return _commit_selected_hand_inspection(host, intent, cards)
    current_refs = tuple(card.ref for card in cards)
    if len(intent.refs) != len(current_refs) or set(intent.refs) != set(
        current_refs
    ):
        raise GameRuleError("The inspected hand changed")
    return _publish_hand_inspection(host, intent, cards)


def _publish_hand_inspection(host, intent, cards, *, random_card=False):
    viewers = set(host.seats) if intent.public else {intent.actor}
    for card in cards:
        card.known_to = sorted(set(card.known_to).union(viewers))
        if intent.public and intent.keep_revealed:
            card.revealed_to = sorted(
                set(card.revealed_to).union(viewers)
            )
    host._log(
        intent.actor,
        "hand.reveal" if intent.public else "hand.look",
        (
            f"{intent.player} revealed their hand."
            if intent.public
            else f"{intent.actor} looked at one random card in {intent.player}'s hand."
            if random_card else f"{intent.actor} looked at {intent.player}'s hand."
        ),
        {
            "player": intent.player,
            "count": len(cards),
            "objects": list(intent.refs),
            "public": intent.public,
            "reason": intent.reason,
            **_hand_inspection_source(host, intent.source_stack_ref),
        },
        visibility=(None if intent.public else [intent.actor, "analyst"]),
        importance=1,
        changed_objects=tuple(card.object_id for card in cards),
        changed_players=[intent.player],
    )
    return intent.refs


def apply_random_hand_observation(host, effect, *, actor, operation, reason):
    from ..rules.random_selection import sample_identity_rows
    from ..rules.target_random_hand_observation import resolving_target

    try:
        stack_ref, player = resolving_target(host, effect, actor)
        members = tuple(host.state.cards[object_id] for object_id in host.state.players[player].zones["hand"])
        if any(card.zone != "hand" or card.owner != player or not card.is_card_object for card in members):
            raise ValueError("Random hand observation lost the target's current physical membership")
        if not members:
            return
        selected, = sample_identity_rows(
            ({"object_id": card.object_id, "card": card} for card in members), 1,
            seed=host.state.config.seed, instruction_key=f"{stack_ref}|0",
            namespace="private-random-hand-observation", seat=player,
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    card = selected["card"]
    intent = InspectHandIntent(actor, player, (card.ref,), reason, False, source_stack_ref=stack_ref)
    _publish_hand_inspection(host, intent, (card,), random_card=True)


def _hand_inspection_source(host, source_stack_ref):
    if (source_stack_ref is None
            or getattr(host.state, "discard_event_journal_version", None) != DISCARD_EVENT_JOURNAL_VERSION):
        return {}
    item = next((entry for entry in host.state.stack if entry.ref == source_stack_ref), None)
    if item is not None and item.context.get("currently_resolving"):
        if (source := journal_public_stack_source(host, item)) is not None:
            return {"source_event": source}
    return {}


def begin_opening_hand_reveal(host,selection):
    """Disclose one selected final-hand card until first-turn start."""
    return begin_scoped_hand_reveal(host, selection, summary='A card was revealed from the opening hand.')


def begin_scoped_hand_reveal(host, selection, *, summary):
    card=validate_entry_hand_reveal(host,selection)
    if card is None:raise GameRuleError('Opening reveal requires its selected hand card')
    prior=tuple(card.revealed_to)
    commit_selected_hand_reveal(host,selection,source_ref=card.ref,summary=summary)
    card.revealed_to=sorted(set(card.revealed_to).union(host.seats))
    return prior


def end_opening_hand_reveal(host,*,object_id,logical_object_id,prior_revealed_to):
    """End only this duration, retaining learned identity and earlier disclosure."""
    end_scoped_hand_reveal(host, object_id=object_id, logical_object_id=logical_object_id, prior_revealed_to=prior_revealed_to)


def end_scoped_hand_reveal(host, *, object_id, logical_object_id, prior_revealed_to):
    card=host.state.cards.get(object_id)
    if card is not None and card.zone=='hand' and card.logical_object_id==logical_object_id:
        card.revealed_to=list(prior_revealed_to)


def _stack_cost_reveal_rows(item):
    from collections.abc import Mapping
    raw=item.context.get('casting_hand_reveals')
    if raw is None:return ()
    if (not isinstance(raw,Mapping) or set(raw)!={'schema_version','reveals'}
            or type(raw['schema_version']) is not int or raw['schema_version']!=1 or type(raw['reveals']) is not list):
        raise GameRuleError('Casting hand reveal frame is malformed')
    for row in raw['reveals']:
        if (not isinstance(row,Mapping) or set(row)!={'selection','previous_revealed_to','stack_ref'}
                or type(row['stack_ref']) is not str or type(row['previous_revealed_to']) is not list
                or any(type(s) is not str for s in row['previous_revealed_to'])
                or not isinstance(row['selection'],Mapping) or set(row['selection'])!={'object_id','logical_object_id','ref','player','oracle_id','name'}
                or any(type(v) is not str or not v for v in row['selection'].values())):
            raise GameRuleError('Casting hand reveal identity is malformed')
    return tuple(raw['reveals'])


def begin_stack_cost_hand_reveal(
    host, selection, *, item, source_ref, summary="A card was revealed to pay a casting cost.",
):
    """Keep a scoped disclosure in the existing stack reveal ledger until departure."""
    card=validate_entry_hand_reveal(host,selection);prior=list(card.revealed_to)
    for pending in host.state.stack:
        for row in _stack_cost_reveal_rows(pending):
            if (row['stack_ref']==pending.ref and row['selection']['object_id']==card.object_id
                    and row['selection']['logical_object_id']==card.logical_object_id):
                prior=list(row['previous_revealed_to'])
                break
    rows=list(_stack_cost_reveal_rows(item));rows.append({'selection':dict(selection),'previous_revealed_to':prior,'stack_ref':item.ref})
    commit_selected_hand_reveal(host, selection, source_ref=source_ref, summary=summary)
    card.revealed_to=sorted(set(card.revealed_to).union(host.seats))
    item.context['casting_hand_reveals']={'schema_version':1,'reveals':rows}


def has_current_stack_reveal(item, card):
    return any(
        row["stack_ref"] == item.ref and row["selection"]["object_id"] == card.object_id
        and row["selection"]["logical_object_id"] == card.logical_object_id
        for row in _stack_cost_reveal_rows(item)
    )


def cleanup_stack_cost_hand_reveals(host,item):
    """End only departing spell disclosures; overlapping spells keep their reveal."""
    rows=_stack_cost_reveal_rows(item)
    item.context.pop('casting_hand_reveals',None)
    for row in rows:
        if row['stack_ref']!=item.ref:continue
        selection=row['selection'];card=host.state.cards.get(selection['object_id'])
        if card is None or card.zone!='hand' or card.logical_object_id!=selection['logical_object_id']:continue
        active=any(other['stack_ref']==pending.ref and other['selection']['object_id']==card.object_id
            and other['selection']['logical_object_id']==card.logical_object_id
            for pending in host.state.stack if pending is not item for other in _stack_cost_reveal_rows(pending))
        if not active:card.revealed_to=list(row['previous_revealed_to'])


__all__ = ["commit_hand_inspection"]

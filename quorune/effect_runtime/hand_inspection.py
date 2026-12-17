from __future__ import annotations

"""Authoritative knowledge mutation for one inspected player hand."""

from collections.abc import Mapping, MutableMapping
from typing import Any, NamedTuple

from ..discard_effect_origin import DISCARD_EVENT_JOURNAL_VERSION
from ..errors import GameRuleError
from ..rules.hand_inspection import InspectHandIntent
from ..zone_transition_journal import journal_public_stack_source


def _is_hand_selection(selection: Any) -> bool:
    return (
        isinstance(selection, Mapping)
        and set(selection) == {"object_id", "logical_object_id", "ref", "player", "oracle_id", "name"}
        and all(type(value) is str and value for value in selection.values())
    )


def _matches_hand_selection(card, selection: Mapping[str, str]) -> bool:
    return (
        card.zone == "hand"
        and card.object_id == selection["object_id"]
        and card.logical_object_id == selection["logical_object_id"]
        and card.ref == selection["ref"]
        and card.owner == selection["player"]
        and card.oracle_id == selection["oracle_id"]
    )


def validate_entry_hand_reveal(host: Any, selection: Any) -> Any:
    """Preflight one retained private selection before any simultaneous move."""
    if selection is None or selection == "declined":
        return None
    if not _is_hand_selection(selection):
        raise GameRuleError("Entry hand reveal identity is malformed")
    actor = selection["player"]
    card = host.state.cards.get(selection["object_id"])
    if (
        actor not in host.active_seats or card is None or not _matches_hand_selection(card, selection)
        or card.object_id not in host.state.players[actor].zones["hand"]
    ):
        raise GameRuleError('Entry hand reveal lost its original private card')
    _require_hand_audiences(card)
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
        _require_hand_audiences(card)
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
    _begin_stack_hand_reveals(
        host, snapshots, item=item, source_ref=item.ref,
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
    for card in cards:
        _require_hand_audiences(card)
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
            else f"{intent.actor} looked at {intent.player}'s hand."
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
        changed_objects=hand_ids,
        changed_players=[intent.player],
    )
    return intent.refs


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
    active = _pending_reveal_baselines(host, None)
    prior = _disclosure_baseline(card, active)
    commit_selected_hand_reveal(host,selection,source_ref=card.ref,summary=summary)
    card.revealed_to=sorted(set(card.revealed_to).union(host.seats))
    return prior


def end_opening_hand_reveal(host,*,object_id,logical_object_id,prior_revealed_to):
    """End only this duration, retaining learned identity and earlier disclosure."""
    end_scoped_hand_reveal(host, object_id=object_id, logical_object_id=logical_object_id, prior_revealed_to=prior_revealed_to)


def end_scoped_hand_reveal(host, *, object_id, logical_object_id, prior_revealed_to):
    # Forecast still owns its annotation here. Only another stack duration
    # may prevent this caller from restoring the original audience.
    key = _HandIncarnation(object_id, logical_object_id)
    card = _release_candidate(host, key, _pending_reveal_baselines(host, None))
    if card is not None:
        card.revealed_to = list(prior_revealed_to)


class _HandIncarnation(NamedTuple):
    object_id: str
    logical_object_id: str


def _release_candidate(
    host, key: _HandIncarnation, pending: Mapping[_HandIncarnation, tuple[str, ...]],
):
    """Restore only a current hand incarnation without a surviving stack owner."""
    card = host.state.cards.get(key.object_id)
    if (key in pending or card is None or card.zone != "hand"
            or card.logical_object_id != key.logical_object_id):
        return None
    return card


def _forecast_baseline(card) -> tuple[str, ...] | None:
    """Read the existing upkeep duration without making a second lifetime token."""
    from ..forecast_model import FORECAST_REVEAL_FIELD, ForecastRevealFrame

    annotations = getattr(card, "annotations", {})
    if FORECAST_REVEAL_FIELD not in annotations:
        return None
    try:
        frame = ForecastRevealFrame.from_dict(annotations[FORECAST_REVEAL_FIELD])
    except ValueError as exc:
        raise GameRuleError("Malformed Forecast disclosure") from exc
    if (frame.subject.object_id != card.object_id or frame.owner != card.owner
            or frame.subject.logical_object_id != card.logical_object_id):
        raise GameRuleError("Forecast disclosure lost its hand identity")
    return frame.prior_revealed_to


def _disclosure_baseline(
    card, active: Mapping[_HandIncarnation, tuple[str, ...]],
) -> tuple[str, ...]:
    """The first disclosure saves the audience. Later ones inherit even an empty one."""
    forecast = _forecast_baseline(card)
    key = _HandIncarnation(card.object_id, card.logical_object_id)
    return active.get(key, tuple(card.revealed_to) if forecast is None else forecast)


def _valid_reveal_audience(value: Any) -> bool:
    return (
        type(value) is list
        and all(type(seat) is str and seat for seat in value)
        and len(set(value)) == len(value)
    )


def _require_hand_audiences(card: Any) -> None:
    if not _valid_reveal_audience(card.known_to) or not _valid_reveal_audience(card.revealed_to):
        raise GameRuleError("Hand knowledge or reveal audience is malformed")


def _require_reveal_ref(item) -> None:
    if type(item.ref) is not str or not item.ref:
        raise GameRuleError("Stack reveal requires a stack reference")


def _require_reveal_writer(item) -> None:
    if not isinstance(item.context, MutableMapping):
        raise GameRuleError("Stack reveal requires a writable stack item")


def _stack_cost_reveal_rows(item, cards) -> tuple[Mapping[str, Any], ...]:
    """Read the complete saved frame, including duplicates and copied rows."""
    if not isinstance(item.context, Mapping):
        raise GameRuleError("Stack context is malformed")
    if "casting_hand_reveals" not in item.context:
        return ()
    raw = item.context["casting_hand_reveals"]
    if (
        not isinstance(raw, Mapping)
        or set(raw) != {"schema_version", "reveals"}
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != 1
        or type(raw["reveals"]) is not list
        or not raw["reveals"]
    ):
        raise GameRuleError("Casting hand reveal frame is malformed")
    _require_reveal_ref(item)
    for row in raw["reveals"]:
        if (
            not isinstance(row, Mapping)
            or set(row) != {"selection", "previous_revealed_to", "stack_ref"}
            or type(row["stack_ref"]) is not str
            or not row["stack_ref"]
            or not _valid_reveal_audience(row["previous_revealed_to"])
            or not _is_hand_selection(row["selection"])
        ):
            raise GameRuleError("Casting hand reveal identity is malformed")
        # A card may legitimately have left or returned. If this is still
        # the same hand object, its saved identity must agree with the card.
        selection = row["selection"]
        card = cards.get(selection["object_id"])
        if (
            card is not None and card.zone == "hand"
            and card.logical_object_id == selection["logical_object_id"]
            and not _matches_hand_selection(card, selection)
        ):
            raise GameRuleError("Casting hand reveal identity changed")
    return tuple(raw["reveals"])


def _reveal_baselines(
    item, rows: tuple[Mapping[str, Any], ...],
) -> dict[_HandIncarnation, tuple[str, ...]]:
    """A copy inherits context but never the original item's duration."""
    baselines: dict[_HandIncarnation, tuple[str, ...]] = {}
    for row in rows:
        if row["stack_ref"] == item.ref:
            selection = row["selection"]
            key = _HandIncarnation(selection["object_id"], selection["logical_object_id"])
            # Older saves may include a second payment that captured all seats.
            baselines.setdefault(key, tuple(row["previous_revealed_to"]))
    return baselines


def _pending_reveal_baselines(host, item) -> dict[_HandIncarnation, tuple[str, ...]]:
    """Validate every other frame before publishing or ending any disclosure."""
    active: dict[_HandIncarnation, tuple[str, ...]] = {}
    stack = getattr(host.state, "stack", ()) if item is None else host.state.stack
    for pending in stack:
        if pending is item:
            continue
        rows = _stack_cost_reveal_rows(pending, host.state.cards)
        for key, audience in _reveal_baselines(pending, rows).items():
            active.setdefault(key, audience)
    return active


def begin_stack_cost_hand_reveal(
    host, selection, *, item, source_ref, summary="A card was revealed to pay a casting cost.",
):
    """Keep a scoped disclosure in the existing stack reveal ledger until departure."""
    _begin_stack_hand_reveals(host, (selection,), item=item, source_ref=source_ref, summary=summary)


def _begin_stack_hand_reveals(host, selections, *, item, source_ref, summary):
    """Preflight the entire resolving subset or individual payment before disclosure."""
    _require_reveal_writer(item)
    rows = _stack_cost_reveal_rows(item, host.state.cards)
    if not rows:
        _require_reveal_ref(item)
    # The item may still be paying costs before insertion. Prefer its first
    # baseline, even when empty, and validate the whole stack in either case.
    own = _reveal_baselines(item, rows)
    pending = _pending_reveal_baselines(host, item)
    pending.update(own)
    additions = []
    for selection in selections:
        card = validate_entry_hand_reveal(host, selection)
        if card is None:
            raise GameRuleError("Stack reveal requires its selected hand card and audience")
        prior = _disclosure_baseline(card, pending)
        row = {"selection": dict(selection), "previous_revealed_to": list(prior), "stack_ref": item.ref}
        additions.append((card, row))

    for card, row in additions:
        commit_selected_hand_reveal(host, row["selection"], source_ref=source_ref, summary=summary)
        card.revealed_to = sorted(set(card.revealed_to).union(host.seats))
    item.context["casting_hand_reveals"] = {
        "schema_version": 1, "reveals": [*rows, *(row for _, row in additions)],
    }


def has_current_stack_reveal(item, card):
    rows = _stack_cost_reveal_rows(item, {card.object_id: card})
    baselines = _reveal_baselines(item, rows)
    return card.zone == "hand" and _HandIncarnation(card.object_id, card.logical_object_id) in baselines


def cleanup_stack_cost_hand_reveals(host, item):
    """End only departing spell disclosures; overlapping spells keep their reveal."""
    rows = _stack_cost_reveal_rows(item, host.state.cards)
    if not rows:
        return
    _require_reveal_writer(item)
    departing = _reveal_baselines(item, rows)
    pending = _pending_reveal_baselines(host, item)
    # Validate every remaining duration before consuming even one row.
    restores = []
    for key, audience in departing.items():
        card = _release_candidate(host, key, pending)
        if card is not None and _forecast_baseline(card) is None:
            restores.append((card, audience))
    item.context.pop("casting_hand_reveals")
    for card, audience in restores:
        card.revealed_to = list(audience)


__all__ = ["commit_hand_inspection"]

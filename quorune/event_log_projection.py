"""Browser narration for the card identities already authorized by a journal event."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import islice
from typing import Literal, NamedTuple, NotRequired, TypedDict

from .carddb import CardDatabase
from .discard_effect_origin import DiscardEffectOrigin
from .model import CardInstance, Event, GameState, StackItem
from .permissions import is_public_visibility
from .turn_history_model import DRAWN_HAND_CARD_EVENT, LAND_PLAY_HISTORY_EVENT, TurnHistoryEvent

_REVEAL_EVENTS = {
    "card.reveal", "card.draw.reveal", "hand.reveal", "hand.reveal.captured_draws",
    "library.reveal", "library.search.reveal", "library.top.reveal", "library.piles.reveal",
}
_DESTINATIONS = {
    "graveyard": "to the graveyard",
    "exile": "into exile",
    "library": "into their library",
    "battlefield": "onto the battlefield",
    "command": "into the command zone",
    "hand": "back to their hand",
}
_LEGACY_DISCARD_REASONS = {
    "cleanup discard", "discard specifically drawn nonland card", "matching hand cards discarded",
}
ActivitySourceKind = Literal["spell", "ability", "copy", "permanent", "card"]


class ActivitySource(TypedDict):
    v: Literal[1]
    kind: ActivitySourceKind
    label: NotRequired[str]


@dataclass(frozen=True, slots=True)
class CardEventPresentation:
    code: str
    actor: str | None
    summary: str
    cards: tuple[dict, ...] = ()
    public_move: int | None = None
    detail: str = ""
    source: ActivitySource | None = None


class _NamedCard(NamedTuple):
    name: str
    oracle_id: str = ""


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(entry if isinstance(entry, str) else "" for entry in value)


def _named_card(name, oracle_id="") -> _NamedCard | None:
    return _NamedCard(name.strip(), oracle_id if isinstance(oracle_id, str) else "") if (
        isinstance(name, str) and name.strip()
    ) else None


def _preview_cards(card_db, definition, event: Event, cards: tuple[_NamedCard, ...]) -> tuple[dict, ...]:
    previews = []
    for index, card in enumerate(cards):
        # The identity is known because of the event. Never let its preview track
        # the same physical card after it moves to an unrelated hidden location.
        result = {"id": f"event-{event.event_id}-card-{index}", "n": card.name}
        oracle_id = card.oracle_id
        if not oracle_id and card_db is not None:
            try:
                oracle_id = card_db.lookup(card.name, fuzzy=False).oracle_id
            except KeyError:
                pass
        if oracle_id:
            if card_db is not None:
                result.update({key: value for key, value in definition(oracle_id).items() if key in {"cid", "t", "m", "o"}})
            else:
                result["cid"] = oracle_id[:8]
        previews.append(result)
    return tuple(previews)


def _legacy_discard(state: GameState, event: Event) -> dict:
    reason = event.details.get("reason")
    if not isinstance(reason, str) or reason not in _LEGACY_DISCARD_REASONS:
        return {}
    affected = [seat for seat in dict.fromkeys(event.changed_players) if seat in state.players]
    if len(affected) != 1:
        return {}
    details = {"player": affected[0]}
    ref = event.details.get("object")
    for object_id in event.changed_objects:
        card = state.cards.get(object_id)
        if card is not None and card.ref == ref and card.owner == affected[0]:
            details["card"] = {"name": card.printed_name, "oracle_id": card.oracle_id}
            break
    return details


def _effect_phrase(state: GameState, source: object) -> tuple[str, _NamedCard | None]:
    recorded = _recorded_effect_source(state, source)
    if recorded is None:
        return "", None
    origin, preview = recorded
    ability = origin.kind in ("activated_ability", "triggered_ability")
    if preview is None:
        name = "an ability" if ability else "a spell"
    elif ability:
        name = f"an ability from {preview.name}"
    elif origin.kind == "spell_copy":
        name = f"a copy of {preview.name}"
    else:
        name = preview.name
    return f" because of {name} controlled by Seat {origin.controller}", preview


def _activity_source(kind: ActivitySourceKind, label: object = None) -> ActivitySource:
    source: ActivitySource = {"v": 1, "kind": kind}
    if isinstance(label, str) and label.strip():
        source["label"] = label
    return source


def _recorded_effect_source(state: GameState, raw: object) -> tuple[DiscardEffectOrigin, _NamedCard | None] | None:
    if not isinstance(raw, Mapping):
        return None
    try:
        origin = DiscardEffectOrigin.from_dict({key: value for key, value in raw.items() if key not in {"name", "card"}})
    except ValueError:
        return None
    if origin.controller not in state.players:
        return None
    # The journal owner includes a card snapshot only when the exact source
    # was disclosed. A name alone is insufficient to identify a source.
    card = raw.get("card")
    preview = None
    if isinstance(card, Mapping) and set(card) == {"ref", "name", "oracle_id"} and all(
        isinstance(value, str) and value for value in card.values()
    ) and card["name"] == raw.get("name"):
        preview = _named_card(card["name"], card["oracle_id"])
    return origin, preview


def _journal_activity_source(state: GameState, raw: object) -> ActivitySource | None:
    recorded = _recorded_effect_source(state, raw)
    if recorded is None:
        return None
    origin, preview = recorded
    kind: ActivitySourceKind = {"spell": "spell", "spell_copy": "copy"}.get(origin.kind, "ability")
    return _activity_source(kind, preview.name if preview else None)


def _discard(event: Event, state: GameState, card_db, definition, public: bool) -> CardEventPresentation | None:
    details = event.details
    if details.get("from") != "hand":
        return None
    discard = details.get("discard")
    if not isinstance(discard, Mapping):
        discard = _legacy_discard(state, event) if event.code == "zone.move" else {}
    player = discard.get("player")
    if not isinstance(player, str) or player not in state.players:
        return None
    raw_card = discard.get("card")
    card = _named_card(raw_card.get("name"), raw_card.get("oracle_id")) if isinstance(raw_card, Mapping) else None
    summary = f"Seat {player} discarded {card.name if card else 'a card'}"
    zone = details.get("to")
    destination = _DESTINATIONS.get(zone) if isinstance(zone, str) else None
    if destination:
        summary += " " + destination
    if details.get("reason") == "cleanup discard":
        summary += " to reach maximum hand size"
    previews = (card,) if card else ()
    cause, origin_card = _effect_phrase(state, discard.get("source"))
    if origin_card:
        previews += (origin_card,)
    alternate = discard.get("public_move")
    return CardEventPresentation(
        "card.discard", player, summary + cause + ".",
        _preview_cards(card_db, definition, event, previews) if public else (),
        alternate if type(alternate) is int and 0 < alternate < event.event_id else None,
    )


def _revealed_cards(state: GameState, event: Event) -> tuple[_NamedCard, ...]:
    details = event.details
    changed = tuple(state.cards[oid] for oid in event.changed_objects if oid in state.cards)
    by_ref = {card.ref: card for card in changed}

    def named(ref, name="", oracle_id=""):
        card = by_ref.get(ref) if isinstance(ref, str) else None
        return _named_card(name or (card.printed_name if card else ""), oracle_id or (card.oracle_id if card else ""))

    for field, ref_key, name_key in (("components", "object", "card"), ("cards", "ref", "name")):
        rows = details.get(field)
        if isinstance(rows, (list, tuple)) and rows and all(isinstance(row, Mapping) for row in rows):
            return tuple(card for row in rows if (card := named(row.get(ref_key), row.get(name_key), row.get("oracle_id"))))

    refs = _strings(details.get("objects"))
    names = _strings(details.get("names") or details.get("cards"))
    if refs or names:
        return tuple(card for index in range(max(len(refs), len(names))) if (
            card := named(refs[index] if index < len(refs) else None, names[index] if index < len(names) else "")
        ))
    card = named(details.get("object"), details.get("card"))
    if card is not None:
        return (card,)
    if event.code == "library.look" and details.get("count") == len(changed):
        # The public form of this exact producer marks every looked-at library
        # card revealed. The two private producers always use a restricted row.
        return tuple(_NamedCard(card.printed_name, card.oracle_id) for card in changed)
    return ()


def _look(event: Event, state: GameState, player: str) -> CardEventPresentation:
    viewer, *_ = [seat for seat in event.visibility if seat in state.players] or [event.actor]
    subject = f"Seat {viewer}" if viewer in state.players else "A player"
    if event.code == "hand.look":
        location = "their hand" if viewer == player else f"Seat {player}’s hand"
        text = f"{subject} looked privately at {location}"
    else:
        count = event.details.get("count")
        prefix = f"the top {count} {'card' if count == 1 else 'cards'}" if type(count) is int else "cards"
        location = "their library" if viewer == player else f"Seat {player}’s library"
        text = f"{subject} looked privately at {prefix} of {location}"
    cause, _ = _effect_phrase(state, event.details.get("source_event"))
    names = ", ".join(card.name for card in _revealed_cards(state, event)) if event.code == "library.look" else ""
    if names and viewer in state.players:
        return CardEventPresentation(event.code, viewer, f"{text}{cause}. Only {subject} saw: {names}.")
    return CardEventPresentation(event.code, viewer, text + cause + ".")



def _protection_grant_card(card_db, event: Event) -> _NamedCard | None:
    reason = event.details.get("reason")
    if card_db is None or not isinstance(reason, str) or not reason:
        return None
    try:
        card = card_db.lookup(reason, fuzzy=False)
    except KeyError:
        return None
    return _NamedCard(card.name, card.oracle_id)


def _preceding_protection_grant(state: GameState, event: Event, seat: str) -> Event | None:
    index = bisect_left(state.events, event.event_id, key=lambda row: row.event_id)
    for i in range(index - 1, -1, -1):
        prior = state.events[i]
        if prior.code == "turn.begin" and prior.actor == seat:
            break
        if prior.code == "player.protection" and prior.details.get("player") == seat and "spectator" in prior.visibility:
            return prior
    return None


def _protection_event(state, card_db, event, definition, public_source):
    target = event.details.get("player" if event.code == "player.protection" else "target")
    if not isinstance(target, str):
        return None
    seat = target if target in state.players else None
    if event.code == "player.protection":
        if seat is None or (grant := _protection_grant_card(card_db, event)) is None:
            return None
        summary = f"{grant.name} gave Seat {seat} protection from everything until their next turn."
        cards = _preview_cards(card_db, definition, event, (grant,))
        return CardEventPresentation(event.code, seat, summary, cards)
    source_id = event.details.get("source")
    prevented = event.details.get("prevented")
    if (not isinstance(source_id, str) or not source_id.startswith("rules:protection:")
            or type(prevented) is not int or prevented <= 0):
        return None
    grant = None
    if seat is not None and (prior := _preceding_protection_grant(state, event, seat)) is not None:
        grant = _protection_grant_card(card_db, prior)
    damage_ref = event.details.get("damage_source")
    attacker = public_source(damage_ref) if isinstance(damage_ref, str) else None
    permanent = public_source(target) if seat is None else None
    recipient = f"Seat {seat}" if seat is not None else (permanent.printed_name if permanent else "a permanent")
    attacker_phrase = f" from {attacker.printed_name}" if attacker else ""
    effect = grant.name if grant else "Protection"
    summary = f"{effect} stopped damage{attacker_phrase} to {recipient} ({prevented} prevented in total)."
    cards = ((grant,) if grant else ()) + (
        (_NamedCard(attacker.printed_name, attacker.oracle_id),) if attacker is not None else ()
    )
    return CardEventPresentation("effect.damage.prevented", seat, summary,
                                 _preview_cards(card_db, definition, event, cards))


def committed_damage_hits(event: Event) -> list[tuple[str, str, int]]:
    damages = event.details.get("damage_events")
    if not isinstance(damages, (list, tuple)):
        damages = (event.details.get("damage_event") or event.details,)
    return [
        (source, target, damage["amount"])
        for damage in damages
        if isinstance(damage, Mapping) and type(damage.get("amount")) is int and damage["amount"] > 0
        and isinstance(source := damage.get("source"), str)
        and isinstance(target := damage.get("player") or damage.get("target"), str)
    ]


class CombatMotionEndpoint(TypedDict):
    kind: Literal["seat", "card"]
    ref: str


class DamageMotionHit(TypedDict):
    recipient: CombatMotionEndpoint
    amount: int


class CombatMotionHit(DamageMotionHit):
    source: NotRequired[CombatMotionEndpoint]


class EffectDamageMotion(TypedDict):
    v: Literal[1]
    kind: Literal["effect_damage"]
    hits: list[DamageMotionHit]


class CombatMotion(TypedDict):
    v: Literal[1]
    kind: Literal["hits"]
    turn: int
    step: int
    firstStrike: bool
    hits: list[CombatMotionHit]


def _public_damage_permanent(
    state: GameState, hit: Mapping[str, Any], role: Literal["source", "target"],
    public_card: Callable[[CardInstance], bool],
) -> CardInstance | None:
    identity = hit.get(f"{role}_object_id")
    card = state.cards.get(identity) if isinstance(identity, str) else None
    if (card is None or card.zone != "battlefield" or card.face_down or card.phased_out
            or card.ref != hit.get(role) or card.logical_object_id != hit.get(f"{role}_logical_object_id")
            or not public_card(card)):
        return None
    return card


def _combat_motion_card(
    state: GameState, hit: Mapping[str, Any], role: Literal["source", "target"],
    public_card: Callable[[CardInstance], bool],
) -> CombatMotionEndpoint | None:
    card = _public_damage_permanent(state, hit, role, public_card)
    return {"kind": "card", "ref": card.ref} if card is not None else None


def _damage_motion_recipient(
    state: GameState, event: Event, row: Mapping[str, Any], public_card: Callable[[CardInstance], bool],
) -> CombatMotionEndpoint | None:
    target = row.get("target")
    if row.get("target_kind") == "player":
        if (isinstance(target, str) and target in state.players and target in event.changed_players
                and row.get("player") == target and row.get("target_object_id") is None
                and row.get("target_logical_object_id") is None):
            return {"kind": "seat", "ref": target}
    elif row.get("target_kind") == "permanent" and row.get("target_object_id") in event.changed_objects:
        return _combat_motion_card(state, row, "target", public_card)
    return None


def public_effect_damage_motion(
    state: GameState, event: Event, public_card: Callable[[CardInstance], bool],
) -> EffectDamageMotion | None:
    """Project dealt amounts without identifying an effect's source or authority."""
    if event.code != "effect.damage" or not is_public_visibility(event.visibility, state.players):
        return None
    rows = event.details.get("damage_events")
    if rows is None:
        rows = (event.details.get("damage_event"),)
    if not isinstance(rows, (list, tuple)) or len(rows) > 32:
        return None
    hits: list[DamageMotionHit] = []
    for row in rows:
        if (not isinstance(row, Mapping) or row.get("combat") is not False
                or row.get("damage_step") is not None or row.get("first_strike_step") is not False):
            return None
        amount = row.get("amount")
        if type(amount) is not int or not 0 <= amount <= (1 << 53) - 1:
            return None
        if amount and (recipient := _damage_motion_recipient(state, event, row, public_card)):
            hits.append({"recipient": recipient, "amount": amount})
    return {"v": 1, "kind": "effect_damage", "hits": hits} if hits else None


def public_combat_motion(
    state: GameState, event: Event, public_card: Callable[[CardInstance], bool],
) -> CombatMotion | None:
    """Keep only committed damage to public seats and continuous public board objects."""
    if event.code != "combat.damage" or not is_public_visibility(event.visibility, state.players):
        return None
    step = event.details.get("damage_step")
    first = event.details.get("first_strike_step")
    rows = event.details.get("damage_events")
    if (type(step) is not int or step not in {1, 2} or type(first) is not bool
            or not 1 <= event.turn_sequence <= (1 << 53) - 1
            or not isinstance(rows, (list, tuple)) or len(rows) > 32):
        return None
    hits: list[CombatMotionHit] = []
    for row in rows:
        if (not isinstance(row, Mapping) or row.get("combat") is not True
                or type(row.get("damage_step")) is not int or row["damage_step"] != step
                or row.get("first_strike_step") is not first):
            return None
        amount = row.get("amount")
        if type(amount) is not int or not 0 <= amount <= (1 << 53) - 1:
            return None
        if not amount:
            continue
        recipient = _damage_motion_recipient(state, event, row, public_card)
        if recipient is None:
            continue
        source = (_combat_motion_card(state, row, "source", public_card)
                  if row.get("source_zone") == "battlefield" else None)
        hit: CombatMotionHit = {"recipient": recipient, "amount": amount}
        if source is not None:
            hit["source"] = source
        hits.append(hit)
    return {"v": 1, "kind": "hits", "turn": event.turn_sequence, "step": step, "firstStrike": first, "hits": hits} if hits else None


class StackArrival(TypedDict):
    ref: str
    seat: str
    zone: Literal["bf", "gy", "ex", "cmd"]


class StackMotion(TypedDict):
    v: Literal[1]
    kind: Literal["stack"]
    ref: str
    did_not_resolve: NotRequired[Literal[True]]
    arrival: NotRequired[StackArrival]


_STACK_MOTION_ADDITIONS = {
    "stack.cast": "spell",
    "stack.activate": "activated_ability",
    "stack.trigger": "triggered_ability",
}
_STACK_MOTION_REMOVALS = {"stack.resolve", "stack.counter"}


def public_stack_motion(
    state: GameState, event: Event, live: Mapping[str, StackItem],
    stack_commit: Callable[[Event, object], Event | None], public_card: Callable[[CardInstance], bool],
) -> StackMotion | None:
    """Export only the public stack ref needed to match an observed row."""
    code = event.code
    if code not in _STACK_MOTION_ADDITIONS and code not in _STACK_MOTION_REMOVALS and code != "stack.copy":
        return None
    ref = event.details.get("copy_stack" if code == "stack.copy" else "stack")
    if (not isinstance(ref, str) or not 2 <= len(ref) <= 24 or ref[0] != "S"
            or not ref[1:].isascii() or not ref[1:].isdecimal()
            or not is_public_visibility(event.visibility, state.players)):
        return None
    item = live.get(ref)
    commit = stack_commit(event, ref)
    if code in _STACK_MOTION_REMOVALS:
        if item is not None or commit is None or commit.event_id >= event.event_id:
            return None
    else:
        if (item is None or commit is not event or item.controller != event.actor
                or not is_public_visibility(item.visibility, state.players)):
            return None
        matches_kind = (item.kind == "spell_copy" or bool(item.context.get("copied_from_stack"))
                        if code == "stack.copy" else item.kind == _STACK_MOTION_ADDITIONS[code])
        card = state.cards.get(item.card_object_id) if item.card_object_id else None
        if not matches_kind or (item.card_object_id and (card is None or card.face_down or not public_card(card))):
            return None
    motion: StackMotion = {"v": 1, "kind": "stack", "ref": ref}
    if code == "stack.counter" and event.details.get("reason") == "all targets illegal on resolution":
        motion["did_not_resolve"] = True
    return motion


class DrawMotion(TypedDict):
    v: Literal[1]
    kind: Literal["draw"]
    count: int
    ref: NotRequired[str]


class LandMotion(TypedDict):
    v: Literal[1]
    kind: Literal["land"]
    ref: str


def _motion_incarnations(state: GameState, event_kind: str) -> set[tuple[str | None, str | None]]:
    history = state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence:
        return set()
    return {(fact.actor, fact.object_incarnation) for fact in history.events if fact.kind == event_kind}


def _movement_card(state: GameState, event: Event, ref: object, destination: str) -> CardInstance | None:
    card = state.cards.get(event.changed_objects[0]) if len(event.changed_objects) == 1 else None
    if card is not None and card.zone == destination and card.ref == ref and not card.face_down and not card.phased_out:
        return card
    return None


def project_draw_motion(
    state: GameState, event: Event, receipt: Event | None, principal: str,
    drawn: set[tuple[str | None, str | None]],
) -> DrawMotion | None:
    count = event.details.get("count")
    if event.actor not in state.players or type(count) is not int or not 1 <= count <= 64:
        return None
    motion: DrawMotion = {"v": 1, "kind": "draw", "count": count}
    # The engine records the private receipt immediately after the public draw.
    # Share a ref only with the drawer, and only while that incarnation is in hand.
    if (count == 1 and principal == f"pilot:{event.actor}" and receipt is not None
            and receipt.code == "card.draw.private" and receipt.event_id == event.event_id + 1
            and receipt.actor == event.actor and receipt.revision == event.revision
            and receipt.turn_sequence == event.turn_sequence == state.turn_sequence
            and event.actor in receipt.visibility):
        refs = receipt.details.get("objects")
        card = _movement_card(state, receipt, refs[0], "hand") if isinstance(refs, (tuple, list)) and len(refs) == 1 else None
        if card is not None and card.owner == event.actor and (event.actor, card.logical_object_id) in drawn:
            motion["ref"] = card.ref
    return motion


def project_land_motion(
    state: GameState, event: Event, played: set[tuple[str | None, str | None]],
    public_card: Callable[[CardInstance], bool],
) -> LandMotion | None:
    if event.actor not in state.players or event.turn_sequence != state.turn_sequence:
        return None
    card = _movement_card(state, event, event.details.get("object"), "battlefield")
    if (card is not None and card.controller == event.actor and (event.actor, card.logical_object_id) in played
            and public_card(card)):
        return {"v": 1, "kind": "land", "ref": card.ref}
    return None


class MillMotion(TypedDict):
    v: Literal[1]
    kind: Literal["mill"]
    count: int
    seat: str


class DepartureMotion(TypedDict):
    v: Literal[1]
    kind: Literal["depart"]
    ref: str
    to: NotRequired[Literal["gy", "ex", "cmd"]]
    seat: NotRequired[str]


_MOTION_PUBLIC_PILES: dict[str, Literal["gy", "ex", "cmd"]] = {
    "graveyard": "gy", "exile": "ex", "command": "cmd",
}


_MOTION_TRANSFER_ZONES = {**_MOTION_PUBLIC_PILES, "battlefield": "bf"}


class PublicZonePosition(NamedTuple):
    ref: str
    seat: str
    zone: str
    counter: int


class PublicSpellPosition(NamedTuple):
    object_id: str
    ref: str
    controller: str
    counter: int


def public_spell_positions(
    state: GameState, public_card: Callable[[CardInstance], bool],
) -> dict[str, PublicSpellPosition]:
    """Link an observed public spell row to its physical card on the cursor."""
    return {
        item.ref: PublicSpellPosition(card.object_id, card.ref, item.controller, card.zone_change_counter)
        for item in state.stack if item.kind == "spell"
        and is_public_visibility(item.visibility, state.players)
        and (card := state.cards.get(item.card_object_id)) is not None and card.zone == "stack"
        and card.is_card_object and not card.face_down and public_card(card)
    }


def public_zone_positions(
    state: GameState, public_card: Callable[[CardInstance], bool],
) -> dict[str, PublicZonePosition]:
    """Keep incarnation facts on the delivery cursor, outside the wire snapshot."""
    return {
        object_id: PublicZonePosition(card.ref, seat, zone, card.zone_change_counter)
        for seat, player in state.players.items() if player.in_game
        for zone in _MOTION_TRANSFER_ZONES
        for object_id in player.zones[zone]
        if (card := state.cards.get(object_id)) is not None and card.zone == zone
        and not card.face_down and not card.phased_out and public_card(card)
    }


def _committed_motion_event(state: GameState, row: dict[str, Any]) -> Event | None:
    index = bisect_left(state.events, row["id"], key=lambda event: event.event_id)
    if index == len(state.events):
        return None
    event = state.events[index]
    if event.event_id == row["id"] and event.code == row["c"] and event.revision == state.revision:
        return event
    return None


class EntryHistoryBoundary(NamedTuple):
    turn: int
    length: int
    last: TurnHistoryEvent | None


def entry_history_boundary(state: GameState) -> EntryHistoryBoundary | None:
    history = state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence:
        return None
    return EntryHistoryBoundary(history.turn_sequence, len(history.events), history.events[-1] if history.events else None)


_ENTRY_CUE_EVENTS = {"land.play", "stack.resolve", "zone.move", "token.create"}


def attach_permanent_entries(
    state: GameState, rows: list[dict[str, Any]], previous: EntryHistoryBoundary | None,
    before: Mapping[str, PublicZonePosition], current: Mapping[str, PublicZonePosition],
) -> None:
    """Only newly committed entry history can label a visible battlefield arrival."""
    history = state.turn_history
    if (previous is None or history is None or history.schema_version != 1
            or history.turn_sequence != state.turn_sequence
            or history.turn_sequence not in {previous.turn, previous.turn + 1}):
        return
    entries_row = next((row for row in reversed(rows)
                        if row.get("pub") is True and row["c"] in _ENTRY_CUE_EVENTS
                        and _committed_motion_event(state, row) is not None), None)
    if entries_row is None:
        return
    start = previous.length if history.turn_sequence == previous.turn else 0
    if (start > len(history.events) or len(history.events) - start > 256
            or (start and history.events[start - 1] != previous.last)):
        return
    recent = history.events[start:]
    departed = {fact.object_incarnation for fact in recent if fact.kind == "permanent_left"}
    arrivals: dict[str, dict[str, str]] = {}
    for fact in recent:
        if fact.kind != "permanent_entered" or not fact.object_incarnation:
            continue
        object_id = fact.object_incarnation.rpartition("@")[0]
        live = current.get(object_id)
        if (live is None or live.zone != "battlefield" or fact.actor != live.seat
                or fact.object_incarnation != f"{object_id}@{live.counter}"):
            continue
        old = before.get(object_id)
        if old and old.zone == "battlefield" and (
                old.counter == live.counter or f"{object_id}@{old.counter}" not in departed):
            continue
        arrivals[live.ref] = {"ref": live.ref, "seat": live.seat}
    if 0 < len(arrivals) <= 64:
        entries_row["entry_cues"] = {"v": 1, "cards": list(arrivals.values())}


def attach_stack_arrivals(
    state: GameState, rows: list[dict[str, Any]], previous: Mapping[str, PublicSpellPosition],
    current: Mapping[str, PublicZonePosition],
) -> None:
    for row in rows:
        code = row["c"]
        if row.get("pub") is not True or code not in _STACK_MOTION_REMOVALS:
            continue
        motion = row.get("motion")
        if motion is None or motion["kind"] != "stack":
            continue
        spell = previous.get(motion["ref"])
        event = _committed_motion_event(state, row)
        if (spell is None or event is None or event.details.get("stack") != motion["ref"]
                or (code == "stack.resolve" and event.actor != spell.controller)):
            continue
        destination = current.get(spell.object_id)
        if destination is None or destination.ref != spell.ref:
            continue
        # The engine preserves the cast incarnation on stack-to-battlefield
        # entry. A move to a pile advances it once.
        expected_counter = spell.counter + (destination.zone != "battlefield")
        if destination.counter != expected_counter:
            continue
        motion["arrival"] = {
            "ref": destination.ref, "seat": destination.seat, "zone": _MOTION_TRANSFER_ZONES[destination.zone],
        }


def attach_public_zone_transfers(
    state: GameState, rows: list[dict[str, Any]],
    previous: Mapping[str, PublicZonePosition], current: Mapping[str, PublicZonePosition],
) -> None:
    """Annotate live rows only when exactly one committed public move joins both views."""
    for row in rows:
        code = row["c"]
        if row.get("pub") is not True or "motion" in row or code not in {"zone.move", "state.commander_zone"}:
            continue
        event = _committed_motion_event(state, row)
        if event is None or len(event.changed_objects) != 1:
            continue
        object_id = event.changed_objects[0]
        origin, destination = previous.get(object_id), current.get(object_id)
        if (origin is None or destination is None or origin.zone not in _MOTION_PUBLIC_PILES
                or destination.zone == origin.zone or destination.ref != origin.ref
                or destination.counter != origin.counter + 1):
            continue
        details = event.details
        if code == "state.commander_zone":
            if (details.get("choice") != "command" or details.get("commander") != destination.ref
                    or details.get("origin") != origin.zone or details.get("destination") != "command"
                    or origin.zone not in {"graveyard", "exile"} or destination.zone != "command"
                    or event.actor != origin.seat or event.actor != destination.seat
                    or not state.cards[object_id].is_commander):
                continue
        elif (details.get("object") != destination.ref or details.get("from") != origin.zone
                or details.get("to") != destination.zone):
            continue
        row["motion"] = {
            "v": 1, "kind": "transfer", "ref": destination.ref,
            "from": {"seat": origin.seat, "zone": _MOTION_TRANSFER_ZONES[origin.zone]},
            "to": {"seat": destination.seat, "zone": _MOTION_TRANSFER_ZONES[destination.zone]},
        }


def project_departure_motion(
    state: GameState, event: Event, departed: set[tuple[str | None, str | None]],
    public_card: Callable[[CardInstance], bool],
) -> DepartureMotion | None:
    ref = event.details.get("object")
    destroying = event.code == "permanent.destroyed"
    destination = event.details.get("destination" if destroying else "to")
    if (event.turn_sequence != state.turn_sequence or not isinstance(ref, str) or not ref
            or len(event.changed_objects) != 1 or not isinstance(destination, str)
            or destination == "battlefield" or (not destroying and event.details.get("from") != "battlefield")):
        return None
    object_id = event.changed_objects[0]
    card = state.cards.get(object_id)
    motion: DepartureMotion = {"v": 1, "kind": "depart", "ref": ref}
    if card is None:
        # A ceased token has no current pile or artwork. The committed
        # destruction can still match its previously observed public row.
        return motion if destroying and any(
            incarnation is not None and incarnation.rpartition("@")[0] == object_id for _, incarnation in departed
        ) else None
    if card.ref != ref or card.zone_change_counter < 1:
        return None
    if card.zone == "battlefield":
        # The physical ref can return during the same accepted update.
        # Preserve the public continuity break without a destination.
        returned = any(incarnation is not None and incarnation.rpartition("@")[0] == object_id
                       and incarnation != card.logical_object_id for _, incarnation in departed)
        return motion if returned and not card.face_down and public_card(card) else None
    if card.zone != destination:
        return None
    previous = f"{object_id}@{card.zone_change_counter - 1}"
    if not any(incarnation == previous for _, incarnation in departed):
        return None
    pile = _MOTION_PUBLIC_PILES.get(card.zone)
    if pile is not None and not card.face_down and public_card(card) and card.owner in state.players:
        motion["to"], motion["seat"] = pile, card.owner
        return motion
    return motion if destroying else None


def live_event_tail(
    state: GameState, *, after: int, principal: str, visible_to_viewer: Callable[[Event], bool],
    is_public: Callable[[Event], bool], describe: Callable[[Event, bool], CardEventPresentation],
    public_card: Callable[[CardInstance], bool], stack_commit: Callable[[Event, object], Event | None],
) -> list[dict[str, Any]]:
    """Project live events and their public animation evidence."""
    result = []
    live_stack = {item.ref: item for item in state.stack}
    replaced_moves: set[int] = set()
    drawn: set[tuple[str | None, str | None]] | None = None
    played: set[tuple[str | None, str | None]] | None = None
    departed: set[tuple[str | None, str | None]] | None = None
    following: Event | None = None
    for event in reversed(state.events):
        receipt, following = following, event
        if event.event_id <= after:
            break
        if event.event_id in replaced_moves or not visible_to_viewer(event):
            continue
        if event.importance <= 0 and event.code not in {"decision.response", "action.rejected"}:
            continue
        public = is_public(event)
        row = describe(event, public)
        if not public and row.public_move is not None:
            replaced_moves.add(row.public_move)
        details = event.details
        if event.code == "game.created":
            details = {key: value for key, value in details.items() if key != "seed"}
        motion: (CombatMotion | EffectDamageMotion | StackMotion | DrawMotion | LandMotion |
                 DepartureMotion | MillMotion | None) = None
        if public and row.code == event.code:
            if row.code == "combat.damage":
                motion = public_combat_motion(state, event, public_card)
            elif row.code == "effect.damage":
                motion = public_effect_damage_motion(state, event, public_card)
            elif row.code == "card.draw":
                if drawn is None and principal == f"pilot:{event.actor}":
                    drawn = _motion_incarnations(state, DRAWN_HAND_CARD_EVENT)
                motion = project_draw_motion(state, event, receipt, principal, drawn or set())
            elif row.code == "land.play":
                if played is None:
                    played = _motion_incarnations(state, LAND_PLAY_HISTORY_EVENT)
                motion = project_land_motion(state, event, played, public_card)
            elif row.code == "card.mill":
                seat, count = event.details.get("player"), event.details.get("count")
                if (isinstance(seat, str) and seat in state.players and seat in event.changed_players
                        and type(count) is int and 1 <= count <= (1 << 53) - 1):
                    motion = {"v": 1, "kind": "mill", "count": count, "seat": seat}
            elif row.code == "permanent.destroyed" or row.code == "zone.move" and event.details.get("from") == "battlefield":
                if departed is None:
                    departed = _motion_incarnations(state, "permanent_left")
                motion = project_departure_motion(state, event, departed, public_card)
            else:
                motion = public_stack_motion(state, event, live_stack, stack_commit, public_card)
        result.append({
            "id": event.event_id,
            "c": row.code,
            "a": row.actor,
            "s": row.summary,
            **({"pub": True} if public else {}),
            **({"motion": motion} if motion else {}),
            **({"replaces": row.public_move} if not public and row.public_move is not None else {}),
            **({"d": details} if event.importance >= 3 and row.code == event.code
                and event.code not in {"library.scry", "library.surveil"} else {}),
            **({"cards": list(row.cards)} if row.cards else {}),
            **({"detail": row.detail} if row.detail else {}),
            **({"source": row.source} if row.source else {}),
        })
        if len(result) == 24:
            break
    return result[::-1]

def public_attack_assignments(event: Event) -> list[tuple[str, str]]:
    attacks = event.details.get("attackers")
    return ([(source, target) for source, target in attacks.items()
             if isinstance(source, str) and isinstance(target, str)]
            if isinstance(attacks, Mapping) else [])


_MANA_COLOR_NAMES = dict(zip("WUBRGC", ("white", "blue", "black", "red", "green", "colorless"), strict=True))


def public_mana_summary(event: Event, label_for: Callable[[str], str]) -> str:
    ref = event.details.get("source")
    if not isinstance(ref, str):
        return ""
    source = label_for(ref)
    if source == "an object":
        source = "a mana source"
    if event.code == "mana.undo":
        return f"Undid mana from {source}."
    bundle = event.details.get("bundle")
    if not isinstance(bundle, Mapping):
        return ""
    produced = [f"{amount} {color}" for symbol, color in _MANA_COLOR_NAMES.items()
                if type(amount := bundle.get(symbol)) is int and amount > 0]
    mana = " and ".join(produced) + " mana" if produced else "mana"
    if event.summary.startswith(f"{event.actor} tapped "):
        return f"Tapped {source} for {mana}."
    return f"Activated {source} for {mana}."


def public_block_assignments(event: Event) -> list[tuple[str, str]]:
    blocks = event.details.get("blocks")
    if not isinstance(blocks, Mapping):
        return []
    return [(blocker, attacker) for blocker, attackers in blocks.items() if isinstance(blocker, str)
            for attacker in (attackers if isinstance(attackers, (list, tuple)) else (attackers,))
            if isinstance(attacker, str)]


def public_block_summary(event: Event, label_for: Callable[[str], str]) -> str:
    assignments = public_block_assignments(event)
    if not assignments:
        return "Declared no blockers." if event.details.get("blocks") == {} else ""
    attackers = set(attacker for _, attacker in assignments)
    if len(attackers) != 1:
        return f"Blocked {len(attackers)} attacking creatures."
    target = label_for(assignments[0][1])
    if len(assignments) > 3:
        return f"Blocked {target} with {len(assignments)} creatures."
    names = [label_for(blocker) for blocker, _ in assignments]
    blockers = " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + ", and " + names[-1]
    return f"{blockers[:1].upper()}{blockers[1:]} blocked {target}."


def combat_activity_detail(event: Event, label_for: Callable[[str], str]) -> str:
    if event.code == "combat.attack":
        assignments = public_attack_assignments(event)
        if len(assignments) > 1:
            return "\n".join(f"{label_for(source)} → {label_for(target)}" for source, target in assignments)
    if event.code == "combat.block":
        assignments = public_block_assignments(event)
        if len(assignments) > 3 or len({attacker for _, attacker in assignments}) > 1:
            return "\n".join(f"{label_for(blocker)} blocked {label_for(attacker)}."
                             for blocker, attacker in assignments)
    if event.code == "combat.damage":
        return "\n".join(f"{label_for(source)} dealt {amount} to {label_for(target)}."
                         for source, target, amount in committed_damage_hits(event))
    return ""


def public_attack_summary(event: Event, label_for: Callable[[str], str]) -> str:
    assignments = public_attack_assignments(event)
    if not assignments:
        return ""
    destinations = list(dict.fromkeys(target for _, target in assignments))
    defender = label_for(destinations[0]) if len(destinations) == 1 else f"{len(destinations)} defenders"
    total = len(assignments)
    if total == 1:
        name = label_for(assignments[0][0])
        return f"{name[:1].upper()}{name[1:]} attacked {defender}."
    return f"Attacked {defender} with {total} creatures."


def public_damage_summary(event: Event, label_for: Callable[[str], str]) -> str:
    hits = committed_damage_hits(event)
    if event.code == "combat.damage":
        totals: dict[str, int] = {}
        for _, target, amount in hits:
            totals[target] = totals.get(target, 0) + amount
        recipients = list(totals.items())
        lines = [f"{label_for(target)} took {amount} combat damage" for target, amount in recipients[:4]]
        if len(recipients) > 4:
            extra = recipients[4:]
            lines.append(f"{sum(amount for _, amount in extra)} damage to {len(extra)} other recipients")
    else:
        grouped: dict[tuple[str, int], list[str]] = {}
        for source, target, amount in hits:
            grouped.setdefault((source, amount), []).append(label_for(target))
        lines = []
        for (source, amount), targets in grouped.items():
            recipients = " and ".join(targets) if len(targets) < 3 else ", ".join(targets[:-1]) + ", and " + targets[-1]
            each = " each" if len(targets) > 1 else ""
            lines.append(f"{label_for(source)} dealt {amount} damage{each} to {recipients}")
        if not lines and event.details.get("dealt_amount") == 0:
            return "No damage was dealt."
    return "; ".join(lines) + "." if lines else ""


def life_payment_summary(event: Event, public_source, effective) -> str | None:
    if event.code == "life.pay":
        amount = event.details.get("amount")
        player = event.details.get("player")
        ref = event.details.get("source")
        if type(amount) is int and isinstance(player, str) and isinstance(ref, str):
            source = public_source(ref)
            if source is not None:
                name = effective(source).get("name") or source.printed_name
                return f"{player} paid {amount} life for {name}."
    return None


_STACK_SOURCE_KINDS: dict[str, ActivitySourceKind] = {
    "stack.cast": "spell", "stack.activate": "ability", "stack.copy": "copy", "stack.trigger": "ability",
}
_STACK_END_CODES = {"stack.resolve", "stack.counter", "stack.retarget"}
_EFFECT_REASON_FIELDS = {
    "card.draw": "reason", "counter.add": "placement_reason", "effect.life": "cause",
    "permanent.destroyed": "reason", "stack.counter": "reason", "token.create": "reason",
}
_PUBLIC_MOVE_ZONES = {"battlefield", "command", "exile", "graveyard", "stack"}


class TargetActivity:
    """Index public names and accepted target choices without changing the game journals."""

    def __init__(self) -> None:
        self._events: Sequence[Event] = ()
        self._decisions: Sequence[Mapping] = ()
        self._last_event: Event | None = None
        self._last_decision: Mapping | None = None
        self._event_count = self._decision_count = 0
        self._stacks: dict[str, tuple[Event, str]] = {}
        self._names: dict[str, list[tuple[int, str]]] = {}
        self._choices: dict[str, tuple[str, str, tuple[str, ...]]] = {}

    def refresh(self, events: Sequence[Event], decisions: Sequence[Mapping], cards: Mapping[str, CardInstance],
                *, is_public: Callable[[Event], bool]) -> None:
        if (events is not self._events or len(events) < self._event_count
                or self._event_count and events[self._event_count - 1] is not self._last_event):
            self._event_count = 0
            self._stacks.clear()
            self._names.clear()
        for event in events[self._event_count:]:
            if (event.code in _STACK_SOURCE_KINDS or event.code in {"zone.move", "token.create"}) and is_public(event):
                self._index_event(event, cards)
        self._events, self._event_count = events, len(events)
        self._last_event = events[-1] if events else None
        if (decisions is not self._decisions or len(decisions) < self._decision_count
                or self._decision_count and decisions[self._decision_count - 1] is not self._last_decision):
            self._decision_count = 0
            self._choices.clear()
        for decision in decisions[self._decision_count:]:
            self._index_choice(decision)
        self._decisions, self._decision_count = decisions, len(decisions)
        self._last_decision = decisions[-1] if decisions else None

    def _index_event(self, event: Event, cards: Mapping[str, CardInstance]) -> None:
        details = event.details
        if event.code == "token.create":
            refs = _strings(details.get("objects"))
            name = details.get("base_name")
            for object_id in event.changed_objects:
                card = cards.get(object_id)
                if (card and card.is_token and not card.face_down and card.ref in refs
                        and isinstance(name, str) and card.printed_name == name):
                    self._names.setdefault(card.ref, []).append((event.event_id, name))
            return
        if event.code == "zone.move":
            ref = details.get("object")
            if isinstance(ref, str) and (name := journaled_move_name(event, ref)):
                self._names.setdefault(ref, []).append((event.event_id, name))
            return
        ref = details.get("stack")
        if event.code == "stack.copy":
            ref = details.get("copy_stack")
            origin_ref = details.get("source_stack")
            original = self._stacks.get(origin_ref) if isinstance(origin_ref, str) else None
            label = f"a copy of {original[1]}" if original and original[1] else "a spell or ability copy"
        elif event.code == "stack.cast":
            label = event.summary.partition(f" cast {ref} ")[2].rstrip(".")
        else:
            label = event.summary.partition(f"{ref}: ")[2].rstrip(".")
        if isinstance(ref, str) and ref:
            self._stacks[ref] = event, label

    def stack_commit(self, event: Event, ref: object) -> Event | None:
        # The commit is indexed by its typed reference even if the old record's
        # human-readable summary was omitted.
        row = self._stacks.get(ref) if isinstance(ref, str) else None
        return row[0] if row is not None and row[0].event_id <= event.event_id else None

    def stack_source(self, event: Event, ref: object) -> ActivitySource | None:
        if not isinstance(ref, str) or (commit := self.stack_commit(event, ref)) is None:
            return None
        _, label = self._stacks[ref]
        return _activity_source(_STACK_SOURCE_KINDS[commit.code], label)

    def recorded_effect_source(
        self, event: Event, following_public: Callable[[Event], Iterable[Event]],
    ) -> ActivitySource | None:
        field = _EFFECT_REASON_FIELDS.get(event.code)
        if field is None:
            return None
        if event.code in {"counter.add", "effect.life"}:
            if source := self.stack_source(event, event.details.get("source")):
                return source
        reason = event.details.get(field)
        if not isinstance(reason, str) or not reason:
            return None
        # A recorded effect can name its resolving instruction as the reason.
        # Corroborate it against the first resolution within the same public
        # turn/step/revision and its earlier public stack commit. Never promote
        # a free-form reason, proposed instruction, or hidden card to a label.
        resolution = next((row for row in following_public(event) if row.code == "stack.resolve"), None)
        if (resolution is None or resolution.turn_sequence != event.turn_sequence
                or resolution.step != event.step):
            return None
        ref = resolution.details.get("stack")
        commit = self.stack_commit(event, ref)
        if (commit is None or commit.event_id >= event.event_id or commit.actor != resolution.actor
                or event.code == "stack.counter" and event.actor != resolution.actor
                or resolution.summary != f"Resolved {ref} {reason}."):
            return None
        source = self.stack_source(resolution, ref)
        return source if source and source.get("label") == reason else None

    def _index_choice(self, decision: Mapping) -> None:
        if decision.get("accepted") is not True or (decision.get("kind"), decision.get("action")) != ("semantic.target", "choose"):
            return
        context, payload = decision.get("decision_context"), decision.get("payload")
        if not isinstance(context, Mapping) or not isinstance(payload, Mapping):
            return
        selected = payload.get("targets")
        groups = selected.values() if isinstance(selected, Mapping) else (selected,)
        refs = tuple(ref for group in groups if isinstance(group, (list, tuple))
                     for ref in group if isinstance(ref, str) and ref)
        fields = (decision.get("decision_id"), decision.get("actor"), context.get("stack"))
        if refs and all(isinstance(field, str) and field for field in fields):
            identity, actor, stack = fields
            self._choices[identity] = actor, stack, refs

    def _selection(self, event: Event) -> tuple[str, str, tuple[str, ...]] | None:
        decision_id = event.details.get("decision")
        if event.code != "decision.response" or event.details.get("action") != "choose" or not isinstance(decision_id, str):
            return None
        choice = self._choices.get(decision_id)
        if not choice:
            return None
        actor, stack, refs = choice
        source = self._stacks.get(stack)
        if (actor != event.actor or source is None or not source[1] or source[0].code != "stack.trigger"
                or source[0].actor != actor or source[0].event_id >= event.event_id):
            return None
        return actor, source[1], refs

    def has_selection(self, event: Event) -> bool:
        return self._selection(event) is not None

    def selection(self, event: Event, label_for: Callable[[str], str]) -> CardEventPresentation | None:
        if not (selection := self._selection(event)):
            return None
        actor, source, refs = selection
        names = self.labels(event, refs, label_for)
        target = "the target" if len(refs) == 1 else "targets"
        return CardEventPresentation("stack.targets", actor, f"{actor} chose {names} as {target} for {source}.")

    def targeted_summary(self, event: Event, summary: str, label_for: Callable[[str], str]) -> str:
        refs = event.details.get("targets")
        if isinstance(refs, (list, tuple)):
            names = self.labels(event, [ref for ref in refs if isinstance(ref, str)], label_for)
            if names:
                if event.code == "stack.retarget" and isinstance(stack := event.details.get("stack"), str):
                    subject = self.labels(event, (stack,), label_for)
                    return f"{event.actor} changed the targets of {subject} to {names}."
                summary += f" targeting {names}"
        return summary + "."

    def label(self, event: Event, ref: str, label_for: Callable[[str], str]) -> str:
        current = label_for(ref)
        if current != "an object":
            return current
        stack = self._stacks.get(ref)
        if stack and stack[1] and stack[0].event_id <= event.event_id:
            return stack[1]
        return next((name for number, name in reversed(self._names.get(ref, ()))
                     if number <= event.event_id), current)

    def labels(self, event: Event, refs: Sequence[str], label_for: Callable[[str], str]) -> str:
        return ", ".join(self.label(event, ref, label_for) for ref in refs)

    def ceased_summary(self, event: Event, label_for: Callable[[str], str]) -> str:
        names = []
        for row in event.details.get("objects") or ():
            ref = row.get("object") if isinstance(row, Mapping) else None
            if isinstance(ref, str):
                name = self.label(event, ref, label_for)
                names.append(name if name != "an object" else "a token" if row.get("kind") == "token" else "a copy")
        if not names:
            return event.summary
        text = " and ".join(names) if len(names) == 2 else ", ".join(names)
        return text[0].upper() + text[1:] + " ceased to exist."


def public_activity_target_label(state: GameState, ref: str, public_source: Callable[[str], CardInstance | None]) -> str:
    if ref in state.players:
        return f"Seat {ref}"
    item = next((item for item in state.stack if ref == item.ref), None)
    if item is not None:
        card = state.cards.get(item.card_object_id)
        return "a face-down spell" if card is not None and card.face_down else item.label
    source = public_source(ref)
    return source.printed_name if source is not None else "an object"


def journaled_move_name(event: Event, ref: str) -> str:
    origin = event.details.get("from")
    destination = event.details.get("to")
    ending = f": {origin} \u2192 {destination}."
    prefix = f"{ref} "
    if event.code == "zone.move" and event.summary.startswith(prefix) and event.summary.endswith(ending):
        return event.summary[len(prefix):-len(ending)]
    return ""


def public_activity_identity(state: GameState, card: CardInstance, visible: bool) -> bool:
    if visible:
        return True
    # A departed seat's previously public physical cards remain known in
    # the journal. A concealed departure or vanished token reveals nothing.
    return (card.zone == "outside" and not card.face_down and not card.is_token
            and not card.annotations.get("hidden_after_owner_left")
            and set(state.players).issubset(card.known_to))


def public_activity_cards(
    state: GameState, event: Event, *,
    public_card: Callable[[CardInstance], bool],
    combat_hits_before: Callable[[Event, object], list[tuple[str, int]]],
) -> list[dict]:
    details = event.details
    if event.code in {"combat.damage", "effect.damage"}:
        hits = committed_damage_hits(event)
        refs = [ref for source, target, _ in (hits if event.code == "combat.damage" else hits[:3]) for ref in (source, target)]
    elif event.code in {"combat.attack", "combat.block"}:
        assignments = public_attack_assignments(event) if event.code == "combat.attack" else public_block_assignments(event)
        refs = [ref for pair in assignments for ref in pair]
    elif event.code == "permanent.destroyed":
        refs = [details.get("object"), *(ref for ref, _ in combat_hits_before(event, details.get("object"))[:4])]
    elif event.code in {"state.creatures_died", "choice.sacrifice"}:
        refs = (details.get("objects") or ())[:4]
    elif event.code in {"stack.cast", "stack.activate", "stack.trigger", "zone.move", "land.play", "mana.ability",
                        "counter.add",
                        "mana.produce", "mana.undo",
                        "card.suspend", "state.commander_zone", "cost.sacrifice", "cascade.resolve",
                        "suspend.cast.resolve"}:
        refs = [details.get(key) for key in ("object", "source", "commander", "card", "spell", "candidate")]
        refs += list((details.get("targets") or ())[:4])
    else:
        return []
    ordered = dict.fromkeys(ref for ref in refs if isinstance(ref, str) and ref not in state.players)
    if not ordered:
        return []
    rows = {}
    for card in state.cards.values():
        if card.ref not in ordered:
            continue
        visible = public_activity_identity(state, card, public_card(card))
        named = journaled_move_name(event, card.ref) == card.printed_name
        if visible or named:
            rows[card.ref] = {
                "id": card.ref, "n": card.printed_name, "cid": card.oracle_id[:8],
                **({"printing": card.printing.to_dict()} if visible and card.printing else {}),
                **({"tok": 1} if card.is_token else {}),
            }
    return [rows[ref] for ref in ordered if ref in rows]


def library_placement_presentation(state: GameState, event: Event) -> CardEventPresentation | None:
    """Share placement counts without projecting the looked-at objects or their order."""
    details = event.details
    if event.code == "library.scry":
        player, looked, moved = event.actor, details.get("count"), details.get("bottom_count")
    elif event.code == "library.surveil":
        player, looked, moved = details.get("player", event.actor), details.get("looked_count"), details.get("graveyard_count")
    else:
        return None
    if (not isinstance(player, str) or player not in state.players
            or type(looked) is not int or type(moved) is not int or not 0 <= moved <= looked):
        return None
    top = looked - moved
    if event.code == "library.scry":
        summary = f"Seat {player} scried. Kept {top} on top and put {moved} on the bottom."
    else:
        summary = f"Seat {player} surveilled. Kept {top} on top and chose {moved} for the graveyard."
    return CardEventPresentation(event.code, player, summary)


def _has_explicit_search_reveal(state: GameState, event: Event) -> bool:
    refs = frozenset(_strings(event.details.get("objects")))
    if not refs:
        return False
    end = bisect_left(state.events, event.event_id, key=lambda row: row.event_id)
    for index in range(end - 1, -1, -1):
        prior = state.events[index]
        if prior.revision != event.revision:
            break
        if prior.actor != event.actor:
            continue
        if prior.code == "library.search":
            break
        if (prior.code == "library.search.reveal"
                and refs == frozenset(_strings(prior.details.get("objects")))
                and is_public_visibility(prior.visibility, state.players)):
            return True
    return False


def legacy_resolution_label(following_public: Iterable[Event], expected: str | None = None) -> str:
    """Use the first public spell resolution for older movement rows."""
    for row in following_public:
        if row.code != "stack.resolve":
            if expected is None:
                break
            continue
        words = row.summary.rstrip(".").split(" ", 2)
        if len(words) == 3 and row.details.get("destination") is not None and (expected is None or words[2] == expected):
            return words[2]
        break
    return ""


def public_outcome_summary(
    state: GameState, event: Event, label_for: Callable[[str], str],
) -> str:
    details = event.details
    if event.code == "counter.add":
        ref = details.get("object") or details.get("player")
        counter, count = details.get("counter"), details.get("placed")
        if isinstance(ref, str) and isinstance(counter, str) and counter and type(count) is int and count >= 0:
            subject = label_for(ref)
            if count == 0:
                return f"No {counter} counters were put on {subject}."
            return f"Put {count} {counter} {'counter' if count == 1 else 'counters'} on {subject}."
    if event.code == "effect.life":
        players = details.get("life_players")
        if not isinstance(players, (list, tuple)) or not players:
            return ""
        results = []
        for row in players:
            if not isinstance(row, Mapping):
                return ""
            seat = row.get("player")
            gain, loss = row.get("resolved_gain"), row.get("resolved_loss")
            if (not isinstance(seat, str) or seat not in state.players
                    or any(type(value) is not int or value < 0 for value in (gain, loss))):
                return ""
            changes = " and ".join(f"{verb} {amount} life" for verb, amount in (("gained", gain), ("lost", loss)) if amount)
            if changes:
                results.append(f"Seat {seat} {changes}.")
        return " ".join(results) or "No life changed."
    return ""


def _public_search_result(
    event: Event, state: GameState, card_db, definition,
    public_source: Callable[[str], CardInstance | None],
) -> CardEventPresentation | None:
    details = event.details
    seat = event.actor
    if seat not in state.players:
        return None
    refs = _strings(details.get("objects"))
    count = details.get("count")
    if count is None and type(details.get("tapped")) is bool and isinstance(details.get("object"), str):
        refs, count = (details["object"],), 1
    if type(count) is not int or count == 0 or len(refs) != count:
        return None
    cards = []
    for ref in refs:
        card = public_source(ref)
        if (card is None or card.ref != ref or card.object_id not in event.changed_objects
                or card.zone not in {"battlefield", "graveyard", "exile", "command"}):
            return None
        cards.append(card)
    zones = {card.zone for card in cards}
    if len(zones) != 1:
        return None
    destination = _DESTINATIONS[cards[0].zone]
    shown = tuple(_NamedCard(card.printed_name, card.oracle_id) for card in cards[:4])
    names = ", ".join(card.name for card in shown)
    if count > len(shown):
        remaining = count - len(shown)
        names += f" and {remaining} more {'card' if remaining == 1 else 'cards'}"
    subject = "it" if count == 1 else "them"
    tapped = " tapped" if destination == "onto the battlefield" and details.get("tapped") is True else ""
    summary = f"Seat {seat} found {names} and put {subject} {destination}{tapped}."
    return CardEventPresentation(event.code, seat, summary, _preview_cards(card_db, definition, event, shown))


def present_card_event(
    state: GameState, card_db: CardDatabase | None, event: Event, *,
    public: bool, public_source: Callable[[str], CardInstance | None], definition: Callable[[str], dict],
) -> CardEventPresentation | None:
    if public and event.code == "token.create":
        from .token_creation_events import recorded_token_creation_summary

        if summary := recorded_token_creation_summary(event.details):
            return CardEventPresentation(event.code, event.actor, summary)
    if public and event.code in {"player.protection", "replacement.apply"}:
        return _protection_event(state, card_db, event, definition, public_source)
    if event.code in {"library.scry", "library.surveil"}:
        return library_placement_presentation(state, event)
    if event.code in {"zone.move", "zone.move.private", "card.discard", "card.discard.private"}:
        return _discard(event, state, card_db, definition, public)
    if public and event.code == "library.search" and event.details.get("revealed") is not True:
        return _public_search_result(event, state, card_db, definition, public_source)
    search_reveal = event.code == "library.search" and event.details.get("revealed") is True
    if not search_reveal and event.code not in _REVEAL_EVENTS | {"hand.look", "library.look"}:
        return None
    player = event.details.get("player", event.actor)
    if not isinstance(player, str) or player not in state.players:
        return None
    if not public or event.code == "hand.look":
        return _look(event, state, player) if event.code in {"hand.look", "library.look"} else None
    cards = _revealed_cards(state, event)
    if search_reveal and (not cards or _has_explicit_search_reveal(state, event)):
        return None
    names = ", ".join(card.name for card in cards)
    if event.code == "hand.reveal":
        shown = f"their hand ({names})" if names else "their hand"
    elif event.code == "library.look" and not names:
        shown = "the top of their library"
    else:
        shown = names or "a card"
    summary = f"Seat {player} revealed {shown}"
    cause, spell = _effect_phrase(state, event.details.get("source_event"))
    if spell:
        cards += (spell,)
    ref = event.details.get("source")
    if not cause and isinstance(ref, str) and ref != event.details.get("object") and (source := public_source(ref)):
        cause = f" because of {source.printed_name}"
        cards += (_NamedCard(source.printed_name, source.oracle_id),)
    return CardEventPresentation(event.code, player, summary + cause + ".", _preview_cards(card_db, definition, event, cards))


def _live_cast_label(
    state: GameState, commit: Event, *,
    public_card: Callable[[CardInstance], bool], public_stack: Callable[[StackItem], bool],
) -> str | None:
    ref = commit.details.get("stack")
    item = next((row for row in state.stack if row.ref == ref), None)
    if item is None or item.kind != "spell" or item.controller != commit.actor or not public_stack(item):
        return None
    card = state.cards.get(item.card_object_id)
    if (card is not None and card.object_id in commit.changed_objects and card.ref == commit.details.get("object")
            and card.zone == "stack" and not card.face_down and public_card(card)):
        return item.label
    return None


def _committed_damage_source(
    state: GameState, event: Event, activity: TargetActivity, *,
    following_public: Callable[[Event], Iterable[Event]], public_card: Callable[[CardInstance], bool],
) -> ActivitySource | None:
    details = event.details
    rows = details.get("damage_events", (details.get("damage_event"),))
    if not isinstance(rows, (list, tuple)) or any(not isinstance(row, Mapping) for row in rows):
        return None
    if any(type(row.get("amount")) is not int or row["amount"] < 0 for row in rows):
        return None
    hits = [row for row in rows if row["amount"] > 0]
    if any(not isinstance(row.get("source"), str) or not row["source"]
           or not isinstance(row.get("source_zone"), str) for row in hits):
        return None
    sources = {(row["source"], row["source_zone"]) for row in hits}
    if len(sources) != 1:
        return None
    (ref, zone), = sources
    first = hits[0]
    # A single ref can outlive its battlefield incarnation. Verify the whole
    # batch before naming a dealer, even for damage split across recipients.
    identity = first.get("source_object_id")
    incarnation = first.get("source_logical_object_id")
    consistent = all(isinstance(value, str) and value for value in (identity, incarnation)) and all(
        row.get("source_object_id") == identity and row.get("source_logical_object_id") == incarnation
        for row in hits
    )
    if zone == "battlefield":
        card = _public_damage_permanent(state, first, "source", public_card) if consistent else None
        return _activity_source("permanent", card.printed_name if card is not None else None)
    if zone != "stack":
        return None
    fallback = _activity_source("spell")
    if not consistent or event.code != "effect.damage":
        return fallback
    # The damage dealer can differ from the resolving spell. Require the
    # same public cast, card and object identity before using its label.
    resolution = next((row for row in following_public(event) if row.code == "stack.resolve"), None)
    if resolution is None or resolution.turn_sequence != event.turn_sequence or resolution.step != event.step:
        return fallback
    stack = resolution.details.get("stack")
    commit = activity.stack_commit(event, stack)
    if (commit is None or commit.code != "stack.cast" or commit.details.get("object") != ref
            or identity not in commit.changed_objects or commit.actor != resolution.actor):
        return fallback
    source = activity.stack_source(event, stack)
    if source and "label" in source:
        return source
    card = _activity_commit_card(state, commit, ref, public_card)
    return _activity_source("spell", card.printed_name) if card is not None else fallback


def _activity_commit_card(
    state: GameState, event: Event, ref: object, public_card: Callable[[CardInstance], bool],
) -> CardInstance | None:
    if not isinstance(ref, str) or not ref:
        return None
    for object_id in event.changed_objects:
        card = state.cards.get(object_id)
        if card is not None and card.ref == ref and not card.face_down and public_card(card):
            return card
    return None


def compact_activity_summary(
    state: GameState, event: Event, activity: TargetActivity, *,
    public_card: Callable[[CardInstance], bool], label_for: Callable[[str], str],
) -> str | None:
    """Read older records whose trace omitted the presentation summary."""
    code, details = event.code, event.details
    stack_actions = {
        "stack.cast": ("Cast", "a spell"), "stack.activate": ("Activated", "an ability"),
        "stack.trigger": ("Triggered", "an ability"), "stack.copy": ("Created", "a copy"),
        "stack.resolve": ("Resolved", "a spell or ability"), "stack.counter": ("Countered", "a spell or ability"),
    }
    if code in stack_actions:
        ref = details.get("copy_stack" if code == "stack.copy" else "stack")
        verb, fallback = stack_actions[code]
        source = activity.stack_source(event, ref) or {}
        commit = activity.stack_commit(event, ref)
        label = source.get("label")
        if label is None and commit is not None:
            key = "object" if commit.code == "stack.cast" else "source"
            card = _activity_commit_card(state, commit, commit.details.get(key), public_card)
            label = card.printed_name if card is not None else None
        name = label or fallback
        if code == "stack.counter" and details.get("reason") == "all targets illegal on resolution":
            return f"{name[:1].upper()}{name[1:]} did not resolve because all of its targets became illegal."
        return activity.targeted_summary(event, f"{verb} {name}", label_for)
    if code == "land.play":
        card = _activity_commit_card(state, event, details.get("object"), public_card)
        name = (details.get("face") or card.printed_name) if card is not None else "a land"
        tapped = " tapped" if details.get("tapped") is True else ""
        return f"Played {name}{tapped}."
    count = details.get("count")
    if code in {"card.draw", "card.mill"} and type(count) is int and count > 0:
        seat = details.get("player", event.actor)
        if isinstance(seat, str) and seat in state.players:
            verb = "drew" if code == "card.draw" else "milled"
            return f"Seat {seat} {verb} {count} {'card' if count == 1 else 'cards'}."
    return None


def public_event_source(
    state: GameState, event: Event, activity: TargetActivity, *,
    following_public: Callable[[Event], Iterable[Event]],
    public_card: Callable[[CardInstance], bool], public_stack: Callable[[StackItem], bool],
) -> ActivitySource | None:
    """Project a public attribution without turning a display name into evidence."""
    code, details = event.code, event.details
    discard = details.get("discard") if code in {"zone.move", "card.discard"} else None
    if isinstance(discard, Mapping) and (source := _journal_activity_source(state, discard.get("source"))):
        return source
    if code in _REVEAL_EVENTS and (source := _journal_activity_source(state, details.get("source_event"))):
        return source

    if source := activity.recorded_effect_source(event, following_public):
        return source

    searches = {"library.search", "library.search.prohibited", "library.search.reveal"}
    if code in searches or code in _STACK_SOURCE_KINDS or code in _STACK_END_CODES:
        key = "source" if code in searches else "copy_stack" if code == "stack.copy" else "stack"
        ref = details.get(key)
        source = activity.stack_source(event, ref)
        if source and source["kind"] == "ability" and (commit := activity.stack_commit(event, ref)):
            card = _activity_commit_card(state, commit, commit.details.get("source"), public_card)
            if card is not None:
                return _activity_source("ability", card.printed_name)
        if source and "label" not in source and code == "stack.cast":
            label = _live_cast_label(state, event, public_card=public_card, public_stack=public_stack)
            if label:
                return _activity_source("spell", label)
        return source


    if code in {"combat.damage", "effect.damage"}:
        return _committed_damage_source(state, event, activity, following_public=following_public, public_card=public_card)
    if code in {"mana.ability", "mana.produce"} and isinstance(details.get("source"), str):
        return _activity_source("ability")
    if not isinstance(ref := details.get("object"), str) or not ref:
        return None
    if code == "permanent.destroyed":
        return _activity_source("permanent")
    zones = (details.get("from"), details.get("to"))
    if code == "land.play" or code == "zone.move" and any(
        isinstance(zone, str) and zone in _PUBLIC_MOVE_ZONES for zone in zones
    ):
        kind = "permanent" if code == "land.play" or "battlefield" in zones else "card"
        for object_id in event.changed_objects:
            card = state.cards.get(object_id)
            if card is not None and card.ref == ref and not card.face_down and public_card(card):
                label = details.get("face") if code == "land.play" else None
                return _activity_source(kind, label or card.printed_name)
        return _activity_source(kind)
    return None


def activity_event_page(
    events: Sequence[Event], sequence: int, *,
    visible_to_viewer: Callable[[Event], bool],
    describe: Callable[[Event], CardEventPresentation],
    after: int, limit: int, newest: bool, before: int | None,
) -> dict:
    if after < 0:
        raise ValueError("after must not be negative")
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    if newest:
        end = len(events) if before is None else bisect_left(events, before, key=lambda event: event.event_id)
        indices = range(end - 1, -1, -1)
    else:
        start = bisect_right(events, after, key=lambda event: event.event_id)
        indices = range(start, len(events))
    visible = list(islice((events[index] for index in indices if visible_to_viewer(events[index])), limit + 1))
    page = visible[:limit]
    result = []
    for event in page:
        row = describe(event)
        result.append({
            "id": event.event_id,
            "code": row.code,
            "actor": row.actor,
            "summary": row.summary,
            "importance": event.importance,
            **({"cards": list(row.cards)} if row.cards else {}),
            **({"detail": row.detail} if row.detail else {}),
            **({"source": row.source} if row.source else {}),
        })
    last = page[-1].event_id if page else None
    cursor = {"next_before": last} if newest else {"next_after": sequence if last is None else last}
    return {"events": result, **cursor, "has_more": len(visible) > len(page)}

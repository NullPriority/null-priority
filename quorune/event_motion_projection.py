"""Motion facts derived only from public events and visible card incarnations."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Mapping
from typing import Any, Literal, NamedTuple, NotRequired, TypedDict

from .model import CardInstance, Event, GameState, StackItem
from .permissions import is_public_visibility
from .stack_resolution_authority_model import permanent_entry_counter
from .turn_history_model import TurnHistoryEvent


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
    each_opponent: NotRequired[Literal[True]]


class OpponentLossMotion(TypedDict):
    v: Literal[1]
    kind: Literal["opponent_loss"]
    losses: dict[str, int]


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
    if not hits:
        return None
    motion: EffectDamageMotion = {"v": 1, "kind": "effect_damage", "hits": hits}
    # Only the simultaneous opponent operation records this roster. A split
    # damage spell can hit the very same seats, including in a two-seat game.
    opponents = event.details.get("opponents")
    if (event.actor in state.players and isinstance(opponents, (list, tuple)) and opponents
            and all(isinstance(seat, str) and seat != event.actor and seat in state.players for seat in opponents)
            and len(set(opponents)) == len(opponents)
            and all(hit["recipient"]["kind"] == "seat" and hit["recipient"]["ref"] in opponents for hit in hits)):
        motion["each_opponent"] = True
    return motion


def public_life_cues(state: GameState, event: Event) -> dict[str, Any]:
    """Return only the amounts that happened, separated from payments and damage."""
    if event.code != "effect.life" or not is_public_visibility(event.visibility, state.players):
        return {}
    results = event.details.get("life_players")
    if not isinstance(results, (list, tuple)) or not 1 <= len(results) <= len(state.players):
        return {}
    seen: set[str] = set()
    gains: dict[str, int] = {}
    losses: dict[str, int] = {}
    for row in results:
        if not isinstance(row, Mapping):
            return {}
        player = row.get("player")
        if not isinstance(player, str) or player not in state.players or player in seen:
            return {}
        seen.add(player)
        for key, changes in (("resolved_gain", gains), ("resolved_loss", losses)):
            amount = row.get(key)
            if type(amount) is not int or not 0 <= amount <= (1 << 53) - 1:
                return {}
            if amount:
                if player not in event.changed_players:
                    return {}
                changes[player] = amount
    if not gains and not losses:
        return {}
    return {"life_cues": {"v": 1, "gains": gains, "losses": losses}}


def public_opponent_loss_motion(state: GameState, event: Event) -> OpponentLossMotion | None:
    """Expose actual losses only. An accompanying gain can be replaced or prevented independently."""
    if (event.code != "effect.life" or event.actor not in state.players
            or not is_public_visibility(event.visibility, state.players)):
        return None
    details = event.details
    # Actual-total transfers commit loss before gain. Fixed drains commit the
    # whole batch together and report signed changes, including the controller.
    transfer = "resolved_losses" in details
    seats = details.get("players" if transfer else "opponents")
    changes = details.get("resolved_losses" if transfer else "deltas")
    if (not isinstance(changes, Mapping) or not isinstance(seats, (list, tuple)) or not 1 <= len(seats) <= 32
            or not all(isinstance(seat, str) and seat != event.actor and seat in state.players for seat in seats)
            or len(set(seats)) != len(seats)):
        return None
    losses = {}
    for seat in seats:
        delta = changes.get(seat, 0)
        if type(delta) is not int or abs(delta) > (1 << 53) - 1:
            return None
        amount = delta if transfer else -delta
        if amount > 0 and seat in event.changed_players:
            losses[seat] = amount
    return {"v": 1, "kind": "opponent_loss", "losses": losses} if losses else None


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


class StackMotionSource(StackArrival):
    kind: Literal["spell", "ability"]


class StackMotion(TypedDict):
    v: Literal[1]
    kind: Literal["stack"]
    ref: str
    did_not_resolve: NotRequired[Literal[True]]
    arrival: NotRequired[StackArrival]
    source: NotRequired[StackMotionSource]
    damage_events: NotRequired[list[int]]
    departure_events: NotRequired[list[int]]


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
    copied: bool = False


class ResolutionCredit(NamedTuple):
    """Cursor-local proof. Only the public event numbers cross the wire."""
    source: PublicSpellPosition
    zone: Literal["stack", "battlefield"]
    revision: int
    motion: StackMotion


def public_spell_positions(
    state: GameState, public_card: Callable[[CardInstance], bool],
) -> dict[str, PublicSpellPosition]:
    """Link an observed public spell row to its physical card on the cursor."""
    return {
        item.ref: PublicSpellPosition(card.object_id, card.ref, item.controller, card.zone_change_counter,
                                      item.kind == "spell_copy")
        for item in state.stack if item.kind in {"spell", "spell_copy"}
        and is_public_visibility(item.visibility, state.players)
        and (card := state.cards.get(item.card_object_id)) is not None and card.zone == "stack"
        and ((item.kind == "spell" and card.is_card_object)
             or (item.kind == "spell_copy" and card.is_spell_copy))
        and not card.face_down and public_card(card)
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


def _committed_motion_event(
    state: GameState, row: dict[str, Any], *, revision: int | None = None, since: int | None = None,
) -> Event | None:
    index = bisect_left(state.events, row["id"], key=lambda event: event.event_id)
    if index == len(state.events):
        return None
    event = state.events[index]
    if event.event_id != row["id"] or event.code != row["c"]:
        return None
    if since is not None:
        # A live cursor can aggregate priority passes or multiple resolutions.
        if (since < event.revision <= state.revision and event.turn_sequence == state.turn_sequence
                and is_public_visibility(event.visibility, state.players)):
            return event
        return None
    expected = state.revision if revision is None else revision
    return event if event.revision == expected else None


class EntryHistoryBoundary(NamedTuple):
    turn: int
    length: int
    last: TurnHistoryEvent | None


def entry_history_boundary(state: GameState) -> EntryHistoryBoundary | None:
    history = state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence:
        return None
    return EntryHistoryBoundary(history.turn_sequence, len(history.events), history.events[-1] if history.events else None)


_ENTRY_CUE_EVENTS = {"land.play", "stack.resolve", "zone.move", "token.create", "library.search", "permanent.return_to_owner_hand"}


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
    # Bounces can resolve silently, without an individual zone.move. Only
    # identify the old public object and its owner's seat, never a hand slot.
    returned = []
    for oid, old in before.items():
        if old.zone != "battlefield" or f"{oid}@{old.counter}" not in departed:
            continue
        obj = state.cards.get(oid)
        if (obj and obj.ref == old.ref and obj.is_card_object and obj.zone == "hand"
                and obj.zone_change_counter == old.counter + 1 and obj.owner in state.players
                and oid in state.players[obj.owner].zones["hand"]):
            returned.append({"ref": old.ref, "seat": obj.owner})
    if 0 < len(returned) <= 64:
        entries_row["return_cues"] = {"v": 1, "cards": returned}
    # Link a newly visible permanent to a public library departure only.
    # The chooser's private search list and library order never enter motion.
    library = set()
    for row in rows:
        if row.get("pub") is not True or row["c"] not in {"zone.move", "library.search"}:
            continue
        move = _committed_motion_event(state, row)
        if not move:
            continue
        details = move.details
        for oid in move.changed_objects:
            card = current.get(oid)
            if not card or card.zone != "battlefield" or oid in before:
                continue
            if ((move.code == "zone.move" and details.get("object") == card.ref
                 and details.get("from") == "library" and details.get("to") == "battlefield")
                    or (move.code == "library.search" and not details.get("searched_zones")
                        and (card.ref in (details.get("objects") or ())
                             or (len(move.changed_objects) == 1 and details.get("object") == card.ref)))):
                library.add(oid)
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
        if object_id in library:
            arrivals[live.ref]["from"] = "lib"
    if 0 < len(arrivals) <= 64:
        entries_row["entry_cues"] = {"v": 1, "cards": list(arrivals.values())}


def attach_stack_arrivals(
    state: GameState, rows: list[dict[str, Any]], previous: Mapping[str, PublicSpellPosition],
    current: Mapping[str, PublicZonePosition],
    *, since: int | None = None,
) -> None:
    for row in rows:
        code = row["c"]
        if row.get("pub") is not True or code not in _STACK_MOTION_REMOVALS:
            continue
        motion = row.get("motion")
        if motion is None or motion["kind"] != "stack":
            continue
        spell = previous.get(motion["ref"])
        event = _committed_motion_event(state, row, since=since)
        if (spell is None or spell.copied or event is None or event.details.get("stack") != motion["ref"]
                or (code == "stack.resolve" and event.actor != spell.controller)):
            continue
        destination = current.get(spell.object_id)
        if destination is None or destination.ref != spell.ref:
            continue
        expected_counter = spell.counter + 1
        if destination.zone == "battlefield":
            expected_counter = permanent_entry_counter(spell.counter, state.permanent_entry_identity_version)
        if destination.counter != expected_counter:
            continue
        motion["arrival"] = {
            "ref": destination.ref, "seat": destination.seat, "zone": _MOTION_TRANSFER_ZONES[destination.zone],
        }


def attach_resolved_damage(
    state: GameState, rows: list[dict[str, Any]], before: Mapping[str, PublicZonePosition],
    current: Mapping[str, PublicZonePosition], spells: Mapping[str, PublicSpellPosition],
    *, credits: Mapping[int, ResolutionCredit] | None = None,
) -> None:
    """Join a public damage batch to observed card incarnations on this delta.

    A creature can die before the next view. The hit still belongs to the
    earlier body, never a new incarnation or a hidden destination. No object
    keys, damage source, LKI, or private card identity enter the motion data.
    """
    if not any(row.get("c") in {"effect.damage.fixed_set", "effect.damage"} for row in rows):
        return
    resolutions = {}
    copy_resolutions = {}
    departures = set()
    for row in rows:
        if row.get("pub") is not True:
            continue
        motion = row.get("motion", {})
        arrival = motion.get("arrival")
        ref = motion.get("ref")
        if (row["c"] == "stack.resolve" and motion.get("kind") == "stack" and arrival
                and ref in spells and spells[ref].ref == arrival.get("ref")):
            resolutions[spells[ref].object_id] = spells[ref]
        # A copy ceases to exist. Only link already public event numbers on
        # consecutive projections, never expose its internal object identity.
        if (row["c"] == "stack.resolve" and motion.get("kind") == "stack"
                and ref in spells and spells[ref].copied and not arrival):
            resolved = _committed_motion_event(state, row)
            if (resolved is not None and resolved.details.get("stack") == ref
                    and resolved.actor == spells[ref].controller
                    and is_public_visibility(resolved.visibility, state.players)):
                copy_resolutions[spells[ref].object_id] = motion
                resolutions[spells[ref].object_id] = spells[ref]
        if motion.get("kind") == "depart" and motion.get("to") in {"gy", "ex", "cmd"}:
            departures.add((ref, motion["to"], motion.get("seat")))

    for row in rows:
        if row["c"] not in {"effect.damage.fixed_set", "effect.damage"} or row.get("pub") is not True:
            continue
        credit = credits.get(row["id"]) if credits else None
        event = _committed_motion_event(state, row, revision=credit.revision if credit else None)
        if event is None or not is_public_visibility(event.visibility, state.players):
            continue
        batch = event.details.get("damage_events", (event.details.get("damage_event"),))
        if not isinstance(batch, (tuple, list)) or not 0 < len(batch) <= 32:
            continue
        hits: list[DamageMotionHit] = []
        positive = 0
        sources: set[str] = set()
        for hit in batch:
            if (not isinstance(hit, Mapping) or hit.get("combat") is not False
                    or hit.get("damage_step") is not None or hit.get("first_strike_step") is not False):
                break
            amount = hit.get("amount")
            if type(amount) is not int or not 0 <= amount <= (1 << 53) - 1:
                break
            if not amount:
                continue
            positive += 1
            dealer = hit.get("source_object_id")
            if not isinstance(dealer, str):
                break
            source = credit.source if credit else resolutions.get(dealer)
            if (source is None or source.object_id != dealer or source.ref != hit.get("source")
                    or source.controller != event.actor or hit.get("source_zone") != (credit.zone if credit else "stack")
                    or hit.get("source_logical_object_id") != f"{source.object_id}@{source.counter}"):
                break
            sources.add(source.object_id)
            if hit.get("target_kind") == "player":
                seat = hit.get("target")
                if (isinstance(seat, str) and seat in state.players and seat in event.changed_players
                        and hit.get("player") == seat and hit.get("target_object_id") is None
                        and hit.get("target_logical_object_id") is None):
                    hits.append({"recipient": {"kind": "seat", "ref": seat}, "amount": amount})
                continue
            key = hit.get("target_object_id")
            if (hit.get("target_kind") != "permanent" or not isinstance(key, str)
                    or key not in event.changed_objects):
                continue
            old, new = before.get(key), current.get(key)
            if (old is None or new is None or old.zone != "battlefield"
                    or old.ref != new.ref or old.ref != hit.get("target")
                    or hit.get("target_logical_object_id") != f"{key}@{old.counter}"):
                continue
            same = new.zone == "battlefield" and new.counter == old.counter
            moved = (new.zone in _MOTION_PUBLIC_PILES and new.counter == old.counter + 1
                     and (old.ref, _MOTION_PUBLIC_PILES[new.zone], new.seat) in departures)
            if same or moved:
                hits.append({"recipient": {"kind": "card", "ref": old.ref}, "amount": amount})
        else:
            if hits:
                if not row.get("motion", {}).get("each_opponent"):
                    row["motion"] = {"v": 1, "kind": "effect_damage", "hits": hits}
                if len(sources) == 1 and len(hits) == (positive if credit else len(batch)):
                    resolution = credit.motion if credit else copy_resolutions.get(next(iter(sources)))
                    if resolution is not None and type(row.get("id")) is int:
                        resolution.setdefault("damage_events", []).append(row["id"])


def _attach_departure_set(
    state: GameState, row: dict[str, Any], previous: Mapping[str, PublicZonePosition],
    current: Mapping[str, PublicZonePosition],
) -> None:
    """Recover public moves even when per-card rows were not in the live event tail."""
    event = _committed_motion_event(state, row)
    if event is None or not is_public_visibility(event.visibility, state.players):
        return
    details = event.details
    destroying = event.code == "effect.permanent.destroy_set"
    source = "battlefield" if destroying else details.get("origin")
    if not destroying and (source not in ("battlefield", "graveyard") or details.get("requested_destination") != "exile"):
        return
    ids = event.changed_objects
    if (not ids or type(details.get("affected_count")) is not int
            or details["affected_count"] != len(ids) or len(set(ids)) != len(ids)):
        return
    # A destruction request can fail or be replaced. Only committed
    # destruction events from this batch can establish a destroyed object.
    if destroying:
        count = details.get("destroyed_count")
        if type(count) is not int or not 0 < count <= len(ids):
            return
        slots = set(ids)
        found = set()
        cursor = bisect_left(state.events, event.event_id, key=lambda e: e.event_id)
        for index in range(cursor - 1, -1, -1):
            prior = state.events[index]
            if prior.revision != event.revision or prior.code == event.code:
                break
            if (prior.code == "permanent.destroyed" and len(prior.changed_objects) == 1
                    and prior.changed_objects[0] in slots and prior.details.get("destination") == "graveyard"
                    and prior.details.get("reason") == details.get("reason")
                    and is_public_visibility(prior.visibility, state.players)):
                found.add(prior.changed_objects[0])
        if len(found) != count:
            return
        ids = tuple(oid for oid in ids if oid in found)
    target = "graveyard" if destroying else "exile"
    cards = []
    for oid in ids:
        origin, destination = previous.get(oid), current.get(oid)
        if (not origin or origin.zone != source or not destination or destination.zone != target
                or origin.ref != destination.ref or destination.counter != origin.counter + 1):
            continue
        if source == "graveyard":
            if origin.seat == destination.seat:
                cards.append({"ref": destination.ref, "seat": destination.seat})
        else:
            cards.append({"ref": destination.ref, "seat": destination.seat, "to": _MOTION_PUBLIC_PILES[target]})
    if 0 < len(cards) <= 128:
        if source == "graveyard":
            row["motion"] = {"v": 1, "kind": "transfer_set", "from": "gy", "to": "ex", "cards": cards}
        else:
            row["departure_cues"] = {"v": 1, "cards": cards}


def _attach_library_batch(
    state: GameState, row: dict[str, Any], event: Event,
    previous: Mapping[str, PublicZonePosition], current: Mapping[str, PublicZonePosition],
) -> None:
    count = event.details.get("count")
    if (type(count) is not int or not 0 < count == len(event.changed_objects) <= 128
            or len(set(event.changed_objects)) != count or event.details.get("searched_zones")
            or any(oid in previous for oid in event.changed_objects)):
        return
    if event.code == "library.search" and event.details.get("destination") == "hand":
        if event.actor in state.players and all(
            oid in state.players[event.actor].zones["hand"] for oid in event.changed_objects
        ):
            row["motion"] = {"v": 1, "kind": "pile_move", "seat": event.actor,
                             "from": "lib", "to": "hand", "count": count}
        return
    if event.code == "library.search" and event.details.get("destination") != "exile":
        return
    refs = event.details.get("objects")
    if not isinstance(refs, (tuple, list)) or len(refs) != count:
        return
    seats: dict[str, int] = {}
    for oid in event.changed_objects:
        live = current.get(oid)
        if not live or live.zone != "exile" or live.ref not in refs or live.seat not in event.changed_players:
            return
        seats[live.seat] = seats.get(live.seat, 0) + 1
    # Never correlate a public exile face to a position in the library.
    row["motion"] = {"v": 1, "kind": "library_exile", "counts": dict(sorted(seats.items()))}


def attach_public_zone_transfers(
    state: GameState, rows: list[dict[str, Any]],
    previous: Mapping[str, PublicZonePosition], current: Mapping[str, PublicZonePosition],
) -> None:
    """Annotate live rows only when exactly one committed public move joins both views."""
    for row in rows:
        code = row["c"]
        if row.get("pub") is True and code in {"effect.public_zone_move_set", "effect.permanent.destroy_set"}:
            _attach_departure_set(state, row, previous, current)
            continue
        if row.get("pub") is True and code in {"library.search", "library.opponents_exile_top"} and "motion" not in row:
            if batch := _committed_motion_event(state, row):
                _attach_library_batch(state, row, batch, previous, current)
            continue
        if row.get("pub") is not True or "motion" in row or code not in {
            "zone.move", "card.discard", "state.commander_zone", "control.change",
        }:
            continue
        event = _committed_motion_event(state, row)
        if event is None or len(event.changed_objects) != 1:
            continue
        object_id = event.changed_objects[0]
        origin, destination = previous.get(object_id), current.get(object_id)
        if code == "control.change":
            if (origin and destination and origin.zone == destination.zone == "battlefield"
                    and origin.counter == destination.counter and origin.seat != destination.seat
                    and origin.ref == destination.ref == event.details.get("object")
                    and event.details.get("from") == origin.seat and event.details.get("to") == destination.seat):
                row["motion"] = {"v": 1, "kind": "transfer", "ref": destination.ref,
                                 "from": {"seat": origin.seat, "zone": "bf"},
                                 "to": {"seat": destination.seat, "zone": "bf"}}
            continue
        # A public move can animate a sleeve without associating an event
        # number with a printed card (in particular, the order of a library
        # exiled as an unordered set). Never identify a private hand slot.
        if code in ("zone.move", "card.discard") and origin is None and destination is not None:
            source = event.details.get("from")
            if (source in ("library", "hand") and destination.zone in ("graveyard", "exile")
                    and (source != "library" or destination.zone != "graveyard")
                    and event.details.get("object") == destination.ref
                    and event.details.get("to") == destination.zone):
                row["motion"] = {"v": 1, "kind": "pile_move", "seat": destination.seat,
                                 "from": "lib" if source == "library" else "hand",
                                 "to": _MOTION_TRANSFER_ZONES[destination.zone]}
                continue
        if code == "card.discard":
            continue
        if (code == "zone.move" and destination is None and (card := state.cards.get(object_id))
                and card.owner in state.players and card.owner in event.changed_players
                and card.zone == event.details.get("to") and card.zone in ("library", "hand")
                and object_id in state.players[card.owner].zones[card.zone]):
            if (origin is None and event.details.get("from") == "hand" and card.zone == "library"):
                row["motion"] = {"v": 1, "kind": "pile_move", "seat": card.owner, "from": "hand", "to": "lib"}
            if (origin and origin.zone == "battlefield" and card.zone == "library"
                    and event.details.get("from") == "battlefield" and event.details.get("object") == origin.ref
                    and card.zone_change_counter == origin.counter + 1):
                row["motion"] = {"v": 1, "kind": "tuck", "seat": card.owner, "ref": origin.ref}
            if (origin and origin.zone in _MOTION_PUBLIC_PILES and event.details.get("object") == origin.ref
                    and event.details.get("from") == origin.zone and card.owner == origin.seat
                    and card.zone_change_counter == origin.counter + 1):
                row["motion"] = {"v": 1, "kind": "pile_move", "seat": origin.seat,
                                 "from": _MOTION_TRANSFER_ZONES[origin.zone], "to": "hand" if card.zone == "hand" else "lib"}
            continue
        if (code == "zone.move" and origin is None and destination and event.details.get("from") == "library"
                and event.details.get("object") == destination.ref and event.details.get("to") == "graveyard"
                and destination.zone in {"graveyard", "battlefield"}):
            if destination.zone == "battlefield" and not any(
                other.get("pub") is True and other["c"] == "zone.move" and other["id"] > row["id"]
                and (step := _committed_motion_event(state, other)) is not None
                and tuple(step.changed_objects) == (object_id,) and step.details.get("object") == destination.ref
                and step.details.get("from") == "graveyard" and step.details.get("to") == "battlefield"
                for other in rows
            ):
                continue
            row["motion"] = {"v": 1, "kind": "library_graveyard", "ref": destination.ref,
                             "seat": destination.seat, "to": _MOTION_TRANSFER_ZONES[destination.zone]}
            continue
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
    exiling = event.code == "permanent.exile"
    if exiling and (event.details.get("requested_destination") != "exile"
                    or event.details.get("destination") != "exile"):
        return None
    destination = event.details.get("destination" if destroying or exiling else "to")
    if (event.turn_sequence != state.turn_sequence or not isinstance(ref, str) or not ref
            or len(event.changed_objects) != 1 or not isinstance(destination, str)
            or destination == "battlefield" or (not destroying and not exiling and event.details.get("from") != "battlefield")):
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


_DAMAGE = {"effect.damage", "effect.damage.fixed_set"}
_REMOVAL = {"permanent.destroyed", "permanent.exile"}
_BATCH = {"effect.permanent.destroy_set", "effect.public_zone_move_set"}
_EFFECTS = _DAMAGE | _REMOVAL | _BATCH
_Rows = dict[int, dict[str, Any]]
_Positions = Mapping[str, PublicZonePosition]


def _confirmed_resolution_source(
    state: GameState, resolved: Event, row: dict[str, Any], commit: Event | None, public: _Rows,
    old_stack: Mapping[str, dict[str, Any]], before: _Positions, current: _Positions,
    spells: Mapping[str, PublicSpellPosition],
) -> ResolutionCredit | None:
    motion = row["motion"]
    ref = motion["ref"]
    if (commit is None or commit.code not in {"stack.cast", "stack.activate", "stack.trigger"}
            or commit.actor != resolved.actor or commit.actor not in state.players
            or commit.event_id >= resolved.event_id or commit.details.get("stack") != ref
            or resolved.details.get("stack") != ref or not is_public_visibility(commit.visibility, state.players)):
        return None
    spell = commit.code == "stack.cast"
    kind = "spell" if spell else "ability"
    face = commit.details.get("object" if spell else "source")
    if not isinstance(face, str) or not face:
        return None
    # Start from the public zone index. An absent or concealed source must
    # never be recovered from a private object, a reason or an activity name.
    matches = [(key, current[key]) for key in commit.changed_objects if key in current and current[key].ref == face]
    if len(matches) != 1:
        return None
    key, visible = matches[0]
    old = old_stack.get(ref)
    if old is None:
        # The entire visit happened between two deliveries. Require both
        # public receipts in this very packet and a matching visible face.
        entered = public.get(commit.event_id)
        if (not entered or entered["c"] != commit.code or entered.get("source", {}).get("kind") != kind
                or entered["source"].get("label") != state.cards[key].printed_name):
            return None
    elif old.get("fd") or old.get("phased_out") or old.get("n") in (None, "?") or old.get("ctl") != commit.actor:
        return None
    if spell:
        if resolved.details.get("destination") != visible.zone:
            return None
        if old is not None:
            prior = spells.get(ref)
            if (old.get("kind") != "spell" or prior is None or prior.copied or prior.object_id != key
                    or not motion.get("arrival")):
                return None
            source = prior
        else:
            # Only expose the card where it actually is. A coalesced visit
            # never creates an arrival from a stack slot the viewer didn't see.
            if resolved.revision != state.revision or not state.cards[key].is_card_object:
                return None
            step = permanent_entry_counter(0, state.permanent_entry_identity_version) if visible.zone == "battlefield" else 1
            if visible.counter < step:
                return None
            source = PublicSpellPosition(key, face, commit.actor, visible.counter - step)
    else:
        if visible.zone != "battlefield" or before.get(key) != visible:
            return None
        if old is not None and (old.get("kind") not in {"activated_ability", "triggered_ability"}
                                or old.get("trace", {}).get("source", {}).get("ref") != face):
            return None
        source = PublicSpellPosition(key, face, commit.actor, visible.counter)
    motion["source"] = {"kind": kind, "seat": visible.seat, "zone": _MOTION_TRANSFER_ZONES[visible.zone], "ref": face}
    return ResolutionCredit(source, "stack" if spell else "battlefield", resolved.revision, motion)


def _confirmed_departure(state: GameState, event: Event, row: dict[str, Any], before: _Positions, current: _Positions) -> bool:
    if event.code in _BATCH:
        if not row.get("departure_cues"):
            _attach_departure_set(state, row, before, current)
        return bool(row.get("departure_cues"))
    if len(event.changed_objects) != 1:
        return False
    key, = event.changed_objects
    old, new = before.get(key), current.get(key)
    move = row.get("motion", {})
    return bool(old and new and old.zone == "battlefield" and old.ref == new.ref
                and old.counter + 1 == new.counter and move.get("kind") == "depart"
                and move.get("ref") == new.ref and move.get("seat") == new.seat
                and move.get("to") == _MOTION_TRANSFER_ZONES[new.zone])


def attach_resolution_motion(
    state: GameState, rows: list[dict[str, Any]], before: _Positions, current: _Positions,
    spells: Mapping[str, PublicSpellPosition], snapshot: Mapping[str, Any],
    stack_commit: Callable[[Event, object], Event | None],
) -> None:
    """Preserve exact links when several public stack rows share a delivery."""
    if not any(row["c"] in {"stack.resolve", "stack.counter"} for row in rows):
        return
    attach_stack_arrivals(state, rows, spells, current, since=snapshot["rev"])
    if not any(row["c"] in _EFFECTS for row in rows):
        return
    old_stack = {item["id"]: item for item in snapshot.get("stack", ())}
    public = {row["id"]: row for row in rows if row.get("pub") is True}
    credits: dict[int, ResolutionCredit] = {}
    credit = None
    # The outcome precedes its stack.resolve receipt. Clear the current
    # owner at every resolution boundary, including an unverified one.
    for row in reversed(rows):
        code = row["c"]
        if code == "stack.resolve":
            credit = None
            motion = row.get("motion", {})
            if row.get("pub") is not True or motion.get("kind") != "stack" or motion.get("did_not_resolve"):
                continue
            resolved = _committed_motion_event(state, row, since=snapshot["rev"])
            if resolved:
                credit = _confirmed_resolution_source(state, resolved, row, stack_commit(resolved, motion["ref"]),
                                 public, old_stack, before, current, spells)
            continue
        if not credit or code not in _EFFECTS or row.get("pub") is not True:
            continue
        event = _committed_motion_event(state, row, since=snapshot["rev"])
        if event is None or event.revision != credit.revision or event.actor != credit.source.controller:
            continue
        if code in _DAMAGE:
            # The damage projection also checks each dealer and recipient
            # incarnation before attaching either endpoints or an event ID.
            credits[event.event_id] = credit
        elif (row.get("source", {}).get("kind") == credit.motion["source"]["kind"]
              and row["source"].get("label") == event.details.get("reason")
              and _confirmed_departure(state, event, row, before, current)):
            credit.motion.setdefault("departure_events", []).insert(0, event.event_id)
    attach_resolved_damage(state, rows, before, current, spells, credits=credits)

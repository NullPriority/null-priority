"""Browser narration for the card identities already authorized by a journal event."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import islice
from typing import NamedTuple

from .carddb import CardDatabase
from .model import CardInstance, Event, GameState
from .permissions import is_public_visibility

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


@dataclass(frozen=True, slots=True)
class CardEventPresentation:
    code: str
    actor: str | None
    summary: str
    cards: tuple[dict, ...] = ()
    public_move: int | None = None
    detail: str = ""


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
    if not isinstance(source, Mapping):
        return "", None
    controller = source.get("controller")
    if not isinstance(controller, str) or controller not in state.players:
        return "", None
    name = source.get("name")
    kind = source.get("kind")
    ability = kind in ("activated_ability", "triggered_ability")
    if not isinstance(name, str) or not name:
        name = "an ability" if ability else "a spell"
    elif ability:
        name = f"an ability from {name}"
    elif kind == "spell_copy":
        name = f"a copy of {name}"
    card = source.get("card")
    preview = _named_card(card.get("name"), card.get("oracle_id")) if isinstance(card, Mapping) else None
    return f" because of {name} controlled by Seat {controller}", preview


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


def public_attack_assignments(event: Event) -> list[tuple[str, str]]:
    attacks = event.details.get("attackers")
    return ([(source, target) for source, target in attacks.items()
             if isinstance(source, str) and isinstance(target, str)]
            if isinstance(attacks, Mapping) else [])


def combat_activity_detail(event: Event, label_for: Callable[[str], str]) -> str:
    if event.code == "combat.attack":
        return "\n".join(f"{label_for(source)} → {label_for(target)}"
                         for source, target in public_attack_assignments(event))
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
    return f"Attacked {defender} with {total} {'creature' if total == 1 else 'creatures'}."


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


_STACK_TARGET_EVENT_CODES = {"stack.cast", "stack.activate", "stack.copy", "stack.trigger"}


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
            if (event.code in _STACK_TARGET_EVENT_CODES or event.code in {"zone.move", "token.create"}) and is_public(event):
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
            original = self._stacks.get(details.get("source_stack"))
            label = f"a copy of {original[1]}" if original else "a spell or ability copy"
        elif event.code == "stack.cast":
            label = event.summary.partition(f" cast {ref} ")[2].rstrip(".")
        else:
            label = event.summary.partition(f"{ref}: ")[2].rstrip(".")
        if isinstance(ref, str) and label:
            self._stacks[ref] = event, label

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
        if (actor != event.actor or source is None or source[0].code != "stack.trigger"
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
        if stack and stack[0].event_id <= event.event_id:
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


def present_card_event(
    state: GameState, card_db: CardDatabase | None, event: Event, *,
    public: bool, public_source: Callable[[str], CardInstance | None], definition: Callable[[str], dict],
) -> CardEventPresentation | None:
    if public and event.code in {"player.protection", "replacement.apply"}:
        return _protection_event(state, card_db, event, definition, public_source)
    if event.code in {"library.scry", "library.surveil"}:
        return library_placement_presentation(state, event)
    if event.code in {"zone.move", "zone.move.private", "card.discard", "card.discard.private"}:
        return _discard(event, state, card_db, definition, public)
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
        })
    last = page[-1].event_id if page else None
    cursor = {"next_before": last} if newest else {"next_after": sequence if last is None else last}
    return {"events": result, **cursor, "has_more": len(visible) > len(page)}

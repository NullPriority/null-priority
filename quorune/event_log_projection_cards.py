"""Read-only card identity, preview, reveal, discard, and protection narration helpers."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal, NamedTuple, NotRequired, TypedDict

from .carddb import CardDatabase
from .discard_effect_origin import DiscardEffectOrigin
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


def public_attack_assignments(event: Event) -> list[tuple[str, str]]:
    attacks = event.details.get("attackers")
    return ([(source, target) for source, target in attacks.items()
             if isinstance(source, str) and isinstance(target, str)]
            if isinstance(attacks, Mapping) else [])


def public_block_assignments(event: Event) -> list[tuple[str, str]]:
    blocks = event.details.get("blocks")
    if not isinstance(blocks, Mapping):
        return []
    return [(blocker, attacker) for blocker, attackers in blocks.items() if isinstance(blocker, str)
            for attacker in (attackers if isinstance(attackers, (list, tuple)) else (attackers,))
            if isinstance(attacker, str)]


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
    scry = event.code == "library.scry"
    summary = f"Seat {player} {'scried' if scry else 'surveilled'}."
    if looked:
        parts = [f"kept {top} on top"] if top else []
        if moved:
            parts.append(f"put {moved} on the bottom" if scry else f"chose {moved} for the graveyard")
        summary += " " + " and ".join(parts).capitalize() + "."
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
    if event.code == "effect.damage.fixed_set":
        if not hits:
            return "No damage was dealt."
        counts = {target for _, target, _ in hits}
        sources = {source for source, _, _ in hits}
        amounts = {amount for _, _, amount in hits}
        if len(sources) == 1 and len(counts) == len(hits) and len(counts) > 1:
            subject = label_for(hits[0][0])
            if subject == "an object":
                subject = "A source"
            if len(amounts) == 1:
                return f"{subject} dealt {hits[0][2]} damage each to {len(counts)} recipients."
            return f"{subject} dealt {sum(hit[2] for hit in hits)} damage across {len(counts)} recipients."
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


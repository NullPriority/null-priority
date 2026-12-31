"""Read-only event narration and visibility helper functions for projection."""

from __future__ import annotations

from bisect import bisect_right
from itertools import islice
from typing import Any, Iterable, Mapping

from .commander import commander_damage_source, commander_damage_threshold
from .event_log_projection import (
    compact_activity_summary,
    journaled_move_name,
    legacy_resolution_label,
    life_payment_summary,
    public_attack_summary,
    public_block_summary,
    public_damage_summary,
    public_mana_summary,
    public_outcome_summary,
)
from .model import Event
from .team import TeamLedger


def event_summary(projector: Any, event: Event) -> str:
    if event.summary == event.code and projector._event_visible(event, "spectator"):
        if summary := compact_activity_summary(
            projector.state, event, projector._target_activity,
            public_card=projector._event_card_public, label_for=projector._cast_target_label,
        ):
            return summary
    if payment := life_payment_summary(event, projector._event_public_source, projector._effective):
        return payment
    from .rules.secret_number_choices import REVEAL_EVENT, secret_number_reveal_summary

    if event.code == REVEAL_EVENT:
        return secret_number_reveal_summary(event.details.get("choices")) or event.summary
    if event.code == "card.foretell":
        return ("Foretold a card face down in exile." if event.details.get("destination") == "exile"
                else "Attempted to foretell a card.")
    if event.code == "stack.cast":
        summary = event.summary.rstrip(".")
        origin = event.details.get("from")
        mechanic = None
        if event.details.get("cost_option") == "without_mana_cost":
            follow = projector._subsequent_public_events(event)
            mechanics = {"cascade.resolve": "cascade", "suspend.cast.resolve": "suspend"}
            stack_ref = event.details.get("stack")
            mechanic = next((mechanics[row.code] for row in follow
                             if row.code in mechanics and row.details.get("cast_stack") == stack_ref), None)
        if mechanic:
            summary += f" from {mechanic}"
        elif origin == "exile":
            summary += " from exile"
        return projector._target_activity.targeted_summary(event, summary, projector._cast_target_label)
    if event.code in {"stack.activate", "stack.copy", "stack.trigger", "stack.retarget"} and event.details.get("targets"):
        return projector._target_activity.targeted_summary(event, event.summary.rstrip("."), projector._cast_target_label)
    if event.code == "card.suspend" and type(event.details.get("card")) is str:
        card = projector._cast_target_label(event.details["card"])
        counters = event.details.get("time_counters")
        if type(counters) is int:
            return f"Suspended {card} with {counters} time {'counter' if counters == 1 else 'counters'}."
    if event.code == "target.illegal" and isinstance(ref := event.details.get("target"), str):
        name = projector._target_activity.label(event, ref, projector._cast_target_label)
        return f"{name[:1].upper()}{name[1:]} is no longer a legal target."
    if event.code == "stack.counter" and event.details.get("reason") == "all targets illegal on resolution":
        prefix = f"{event.details.get('stack')} "
        label = event.summary.removeprefix(prefix).removesuffix(" was countered.").rstrip(".")
        return f"{label} did not resolve because all of its targets became illegal."
    if event.code == "stack.trigger" and event.summary.endswith(" — Cascade."):
        source = event.summary.partition(": ")[2].removesuffix(" — Cascade.")
        if source:
            return f"Cascade triggered for {source}."
    if event.code in {"cascade.resolve", "suspend.cast.resolve"} and event.details.get("outcome") == "cast":
        card = event.details.get("candidate")
        if isinstance(card, str):
            mechanic = "cascade" if event.code == "cascade.resolve" else "suspend"
            return f"Cast {projector._cast_target_label(card)} from {mechanic}."
    if event.code == "state.commander_zone" and type(event.details.get("commander")) is str:
        card = projector._cast_target_label(event.details["commander"])
        origin = event.details.get("origin")
        zone = "the graveyard" if origin == "graveyard" else "exile"
        if event.details.get("choice") == "command":
            return f"{card} moved from {zone} to the command zone."
        return f"{card} stayed in {zone}."
    if event.code == "state.objects_ceased":
        return projector._target_activity.ceased_summary(event, projector._cast_target_label)
    if event.code == "permanent.characteristics" and event.summary.startswith("Fixed characteristics changed "):
        refs = [ref for ref in (event.details.get("objects") or ())[:4] if isinstance(ref, str)]
        names = projector._target_activity.labels(event, refs, projector._cast_target_label)
        if names and names != "an object":
            duration = event.summary.removeprefix("Fixed characteristics changed ")
            if duration == "until your next turn." and event.actor in projector.state.players:
                duration = f"until Seat {event.actor}'s next turn."
            return f"{names[:1].upper()}{names[1:]} changed characteristics {duration}"
    if event.code in {"zone.move", "permanent.destroyed", "permanent.exile", "state.creatures_died", "choice.sacrifice", "cost.sacrifice"}:
        return projector._zone_event_summary(event)
    if event.code in {"mana.produce", "mana.undo"}:
        return public_mana_summary(event, projector._cast_target_label) or event.summary
    if event.code == "combat.attack":
        attack = public_attack_summary(event, projector._cast_target_label)
        if attack:
            return attack
    if event.code == "combat.block":
        return public_block_summary(event, projector._cast_target_label) or event.summary
    if event.code in {"combat.damage", "effect.damage", "effect.damage.fixed_set"}:
        return public_damage_summary(event, projector._cast_target_label) or event.summary
    if event.code == "player.eliminated":
        return projector._departure_event_summary(event)
    if event.code in {"counter.add", "effect.life", "replacement.apply"} and projector._event_visible(event, "spectator"):
        return public_outcome_summary(
            projector.state, event, lambda ref: projector._target_activity.label(event, ref, projector._cast_target_label),
        ) or event.summary
    return event.summary


def zone_event_summary(projector: Any, event: Event) -> str:
    details = event.details
    ref = details.get("object")
    name = projector._target_activity.label(event, ref, projector._cast_target_label) if isinstance(ref, str) else "A card"
    zone_names = {"battlefield": "the battlefield", "graveyard": "the graveyard",
                  "library": "the library", "hand": "its owner's hand", "exile": "exile",
                  "command": "the command zone", "stack": "the stack"}
    destination = details.get("destination") or details.get("to")
    zone = zone_names.get(destination)
    if event.code == "permanent.exile":
        if destination != "exile" or details.get("requested_destination") != "exile":
            return event.summary
        return f"{name} was exiled."
    if event.code == "zone.move":
        origin = zone_names.get(details.get("from"))
        if not origin or not zone:
            return event.summary
        # This journal entry can name a card publicly even when the card is
        # no longer visible in the current projection.
        if name == "an object" and isinstance(ref, str):
            name = journaled_move_name(event, ref) or name
        cost = details.get("reason")
        if origin == "the battlefield" and isinstance(cost, str):
            if cost.endswith(" sacrifice cost"):
                return f"{name} was sacrificed as a casting cost and went to {zone}."
            if cost == "activated ability cost":
                return f"{name} moved from {origin} to {zone} to pay for an ability."
        return f"{name} moved from {origin} to {zone}."
    if event.code == "permanent.destroyed":
        reason = details.get("reason")
        cause = ""
        if details.get("cause") == "state_based_action":
            hits = projector._combat_hits_before(event, ref)
            cause = " due to lethal damage or deathtouch"
            if hits:
                damage = ", ".join(
                    f"{amount} from {projector._cast_target_label(source)}"
                    for source, amount in hits[:4]
                )
                if len(hits) > 4:
                    damage += f", and {len(hits) - 4} more assignments"
                cause = f" after taking combat damage ({damage})"
        elif isinstance(reason, str) and legacy_resolution_label(projector._subsequent_public_events(event), reason):
            cause = f" by {reason}"
        moved = f" and went to {zone}" if zone else ""
        return f"{name} was destroyed{cause}{moved}."
    if event.code == "cost.sacrifice":
        source = details.get("spell")
        spell = projector._cast_target_label(source) if isinstance(source, str) else "an object"
        cost = f" to cast {spell}" if spell != "an object" else " as a casting cost"
        return f"Sacrificed {name}{cost}."
    refs = [value for value in details.get("objects") or () if isinstance(value, str)]
    names = [projector._target_activity.label(event, value, projector._cast_target_label) for value in refs[:4]]
    if len(refs) > len(names):
        names.append(f"{len(refs) - len(names)} more permanents")
    if not names:
        return event.summary
    if event.code == "choice.sacrifice":
        source = legacy_resolution_label(projector._subsequent_public_events(event))
        reason = f" while {source} resolved" if source else ""
        return f"Sacrificed {', '.join(names)}{reason}."
    if len(refs) == 1 and refs[0] in (details.get("put_in_graveyard") or ()):
        for next_event in projector._subsequent_public_events(event):
            if next_event.code == "state.objects_ceased" and any(
                isinstance(row, Mapping) and row.get("object") == refs[0] and row.get("zone") == "graveyard"
                for row in next_event.details.get("objects") or ()
            ):
                subject = names[0] if names[0] != "an object" else "A token or copy"
                return f"{subject} went to the graveyard as a state-based action."
    # This aggregate historically reports proposed ordinary moves. Use
    # the per-object destruction event for the cause and actual destination.
    return f"State-based actions applied to {', '.join(names)}."


def subsequent_public_events(projector: Any, event: Event) -> Iterable[Event]:
    index = bisect_right(projector.state.events, event.event_id, key=lambda row: row.event_id)
    for row in islice(projector.state.events, index, index + 32):
        if row.revision != event.revision:
            break
        if projector._event_visible(row, "spectator"):
            yield row


def combat_hits_before(projector: Any, event: Event, target: Any) -> list[tuple[str, int]]:
    index = bisect_right(projector.state.events, event.event_id - 1, key=lambda row: row.event_id)
    for offset in range(index - 1, max(-1, index - 33), -1):
        row = projector.state.events[offset]
        if row.revision != event.revision or row.step != event.step:
            break
        if row.code != "combat.damage" or not projector._event_visible(row, "spectator"):
            continue
        return [(hit["source"], hit["amount"]) for hit in row.details.get("damage_events") or ()
                if isinstance(hit, Mapping) and hit.get("target") == target
                and isinstance(hit.get("source"), str)
                and type(hit.get("amount")) is int and hit["amount"] > 0]
    return []


def departure_event_summary(projector: Any, event: Event) -> str:
    reason = event.details.get("reason")
    if reason == "conceded":
        return "Conceded the game."
    player = projector.state.players.get(event.actor)
    if reason != "state-based loss" or player is None or player.in_game:
        return event.summary
    lost_to = []
    if player.life <= 0:
        lost_to.append(f"reaching {player.life} life")
    if player.poison >= TeamLedger.read(projector.state).poison_threshold(projector.state.config):
        lost_to.append(f"having {player.poison} poison counters")
    if player.attempted_empty_draw:
        lost_to.append("trying to draw from an empty library")
    threshold = commander_damage_threshold(projector.state.config)
    for damage_key, amount in sorted(player.commander_damage_received.items()):
        if threshold is not None and amount >= threshold:
            source = commander_damage_source(projector.state, damage_key)
            name = f" from {source.printed_name}" if source is not None else ""
            lost_to.append(f"taking {amount} commander damage{name}")
    return "Lost the game after " + "; ".join(lost_to) + "." if lost_to else event.summary


def outside_event(event: Any) -> bool:
    # Use historical zones, never today's location of a changed object.
    pending = [event.details if isinstance(event, Event) else getattr(event, "context", None)]
    while pending:
        row = pending.pop()
        if isinstance(row, Mapping):
            if any(row.get(field) in ("outside", "outside_game") for field in (
                "zone", "from", "to", "from_zone", "to_zone", "source_zone", "destination_zone",
                "origin", "destination", "previous_zone", "new_zone", "cast_origin",
            )):
                return True
            pending.extend(row.values())
        elif isinstance(row, (list, tuple)):
            pending.extend(row)
    return False


__all__ = [
    "combat_hits_before",
    "departure_event_summary",
    "event_summary",
    "outside_event",
    "subsequent_public_events",
    "zone_event_summary",
]

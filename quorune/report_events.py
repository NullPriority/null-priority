from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Sequence

from .engine import CommanderEngine
from .model import Event

MEANINGFUL_CODES = {
    "mulligan.keep.private",
    "card.draw.private",
    "land.play",
    "stack.cast",
    "stack.activate",
    "stack.trigger",
    "stack.resolve",
    "stack.counter",
    "library.search",
    "cleanup.discard",
    "combat.attack",
    "combat.block",
    "combat.damage",
    "player.eliminated",
    "game.win",
    "game.draw",
    "action.rejected",
    "state.creatures_died",
    "state.attachments_unattached",
    "state.counters_annihilated",
    "state.objects_ceased",
    "state.world_rule",
    "effect.linked_object_missing",
    "effect.damage",
    "effect.life",
    "effect.energy",
    "token.create",
    "turn.extra.scheduled",
}


def _card_by_ref(engine: CommanderEngine) -> dict[str, Any]:
    return {card.ref: card for card in engine.state.cards.values()}


def _name(engine: CommanderEngine, ref: str) -> str:
    card = _card_by_ref(engine).get(ref)
    return card.printed_name if card else ref


def _oracle_name(engine: CommanderEngine, oracle_id: str) -> str:
    try:
        return engine.card_db.by_oracle_id(oracle_id).name
    except KeyError:
        return oracle_id


def _format_mana(bundle: Mapping[str, Any] | None) -> str:
    values = dict(bundle or {})
    symbols: list[str] = []
    generic = int(values.get("GENERIC", 0))
    if generic:
        symbols.append(f"{{{generic}}}")
    for color in ("W", "U", "B", "R", "G", "C"):
        symbols.extend(f"{{{color}}}" for _ in range(int(values.get(color, 0))))
    return "".join(symbols) or "no mana"


def _format_stack_cast(
    engine: CommanderEngine,
    seat: str,
    details: Mapping[str, Any],
) -> str:
    ref = str(details.get("object") or "")
    payment = details.get("payment") or {}
    sources = details.get("mana_sources") or []
    paid = (
        " using "
        + ", ".join(
            f"{_name(engine, str(item.get('source')))} for "
            f"{_format_mana(item.get('bundle'))}"
            for item in sources
            if item.get("source")
        )
        if sources
        else ""
    )
    tax = (
        f" (commander tax {details.get('commander_tax')})"
        if details.get("commander_tax")
        else ""
    )
    target = (
        f", targeting {', '.join(_name(engine, str(value)) for value in details.get('targets') or [])}"
        if details.get("targets")
        else ""
    )
    modes = (
        f", modes {', '.join(map(str, details.get('modes') or []))}"
        if details.get("modes")
        else ""
    )
    x_value = f", X={details.get('x')}" if details.get("x") is not None else ""
    return (
        f"{seat} cast {_name(engine, ref)} from "
        f"{details.get('from', 'an unknown zone')} for "
        f"{_format_mana(payment)}{paid}{tax}{target}{modes}{x_value}."
    )


def _format_stack_activate(
    engine: CommanderEngine,
    seat: str,
    details: Mapping[str, Any],
) -> str:
    ref = str(details.get("source") or "")
    payment = details.get("payment") or {}
    life_paid = int(details.get("life_paid") or 0)
    if not life_paid:
        source = _card_by_ref(engine).get(ref)
        if source is not None:
            life_paid = next(
                (
                    ability.life_payment
                    for ability in engine._activated_abilities(source)
                    if ability.ability_id == details.get("ability")
                ),
                0,
            )
    costs = [
        _name(engine, str(value))
        for value in details.get("cost_objects") or []
    ]
    suffix = []
    if payment:
        suffix.append(f"paid {_format_mana(payment)}")
    if life_paid:
        suffix.append(f"paid {life_paid} life")
    if costs:
        suffix.append(f"used {', '.join(costs)} as costs")
    if details.get("targets"):
        suffix.append(
            "targeted "
            + ", ".join(
                _name(engine, str(value)) for value in details["targets"]
            )
        )
    if details.get("modes"):
        suffix.append(f"chose modes {', '.join(map(str, details['modes']))}")
    return (
        f"{seat} activated {_name(engine, ref)} "
        f"({details.get('ability')})"
        f"{'; ' + '; '.join(suffix) if suffix else ''}."
    )


def _format_combat_event(
    engine: CommanderEngine,
    seat: str,
    event: Event,
) -> str | None:
    details = event.details
    if event.code == "combat.attack":
        attackers = details.get("attackers") or {}
        if not attackers:
            return f"{seat} declared no attackers."
        values = ", ".join(
            f"{_name(engine, str(ref))} at {defender}"
            for ref, defender in attackers.items()
        )
        return f"{seat} attacked with {values}."
    if event.code == "combat.block":
        blocks = details.get("blocks") or {}
        values = ", ".join(
            f"{_name(engine, str(blocker))} blocked {_name(engine, str(attacker))}"
            for blocker, attacker in blocks.items()
        )
        return f"{seat} declared {values or str(len(blocks)) + ' block(s)'}."
    if event.code == "combat.damage":
        values = ", ".join(
            f"{_name(engine, str(item.get('source')))} dealt {item.get('amount')} to {item.get('target')}"
            for item in details.get("assignments") or []
        )
        return values + "."
    return None


def _format_state_event(engine: CommanderEngine, event: Event) -> str | None:
    details = event.details
    if event.code == "state.creatures_died":
        names = ", ".join(
            _name(engine, str(ref)) for ref in details.get("objects") or []
        )
        return f"{names or 'Permanents'} died or were put into graveyards."
    if event.code == "state.attachments_unattached":
        names = ", ".join(
            _name(engine, str(ref)) for ref in details.get("objects") or []
        )
        return (
            f"{names or 'Permanents'} became unattached due to "
            "state-based actions."
        )
    if event.code == "state.counters_annihilated":
        values = ", ".join(
            (
                f"{_name(engine, str(item.get('object')))} "
                f"({item.get('pairs_removed')} pair(s))"
            )
            for item in details.get("changes") or []
        )
        return (
            "Opposing +1/+1 and -1/-1 counters were removed"
            + (f": {values}." if values else ".")
        )
    if event.code == "state.objects_ceased":
        values = ", ".join(
            (
                f"{_name(engine, str(item.get('object')))} "
                f"from {item.get('zone')}"
            )
            for item in details.get("objects") or []
        )
        return (
            "Token or copy objects ceased to exist"
            + (f": {values}." if values else ".")
        )
    if event.code == "state.world_rule":
        moved = ", ".join(
            _name(engine, str(item.get("object")))
            for item in details.get("moved") or []
        )
        survivors = ", ".join(
            _name(engine, str(ref)) for ref in details.get("survivors") or []
        )
        return (
            "The world rule moved "
            + (moved or "the tied World permanents")
            + " to their owners' graveyards"
            + (f"; {survivors} remained." if survivors else ".")
        )
    if event.code == "effect.linked_object_missing":
        return (
            f"{_name(engine, str(details.get('object')))} was no "
            "longer the object linked by the resolving effect."
        )
    return None


def _event_description(engine: CommanderEngine, event: Event) -> str:
    details = event.details
    seat = event.actor or event.active_player or "System"
    code = event.code
    if code == "mulligan.keep":
        return f"{seat} kept their opening hand."
    if code == "mulligan.keep.private":
        names = ", ".join(_name(engine, str(ref)) for ref in details.get("objects") or [])
        return f"{seat} kept {len(details.get('objects') or [])}: {names}."
    if code == "card.draw.private":
        names = ", ".join(_name(engine, str(ref)) for ref in details.get("objects") or [])
        return f"{seat} drew {names or details.get('count', 1)}."
    if code == "land.play":
        ref = str(details.get("object") or "")
        suffix = " tapped" if details.get("tapped") else " untapped"
        paid = (
            f" after paying {details.get('life_paid')} life"
            if details.get("life_paid")
            else ""
        )
        return f"{seat} played {_name(engine, ref)}{suffix}{paid}."
    if code == "stack.cast":
        return _format_stack_cast(engine, seat, details)
    if code == "stack.activate":
        return _format_stack_activate(engine, seat, details)
    if code == "stack.resolve":
        if details.get("note") == "Automatic vanilla/default resolution":
            return (
                f"Resolved {details.get('stack')} as a permanent spell; "
                "no entry trigger applied."
            )
        return f"Resolved {details.get('stack')} ({details.get('note') or 'registered/default semantics'})."
    if code == "stack.counter":
        return f"{details.get('stack')} was countered ({details.get('reason')})."
    if code == "library.search":
        ref = details.get("object")
        entry = "tapped" if details.get("tapped") else "untapped"
        life_suffix = (
            f" after paying {details.get('life_paid')} life"
            if details.get("life_paid")
            else ""
        )
        return (
            f"{seat} searched for {_name(engine, str(ref))}; it entered "
            f"{entry}{life_suffix}."
            if ref
            else f"{seat} searched and did not find a card."
        )
    if code == "cleanup.discard":
        refs = list(details.get("objects") or [])
        names = ", ".join(_name(engine, str(ref)) for ref in refs)
        return f"{seat} discarded {names or len(refs)} to maximum hand size."
    combat = _format_combat_event(engine, seat, event)
    if combat is not None:
        return combat
    if code == "player.eliminated":
        return f"{seat} was eliminated ({details.get('reason')})."
    if code == "game.win":
        return f"{seat} won the game."
    if code == "game.draw":
        return "The game ended in a draw."
    if code == "action.rejected":
        return f"{seat}'s action was rejected: {details.get('reason') or 'unknown reason'}."
    state_text = _format_state_event(engine, event)
    if state_text is not None:
        return state_text
    if code == "token.create":
        names = ", ".join(
            _name(engine, str(ref)) for ref in details.get("objects") or []
        )
        return f"{seat} created {names or 'token(s)'}."
    if code == "effect.damage":
        return (
            f"{details.get('target')} took {details.get('amount')} damage "
            f"({details.get('reason') or 'effect'})."
        )
    if code == "effect.life":
        return event.summary
    if code == "effect.energy":
        return f"{details.get('player')} changed energy by {details.get('delta')}."
    if code == "turn.extra.scheduled":
        return f"{seat} received an extra turn."
    return event.summary if event.summary != code else code


def _turn_groups(
    events: Sequence[Event],
    engine: CommanderEngine,
) -> list[dict[str, Any]]:
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    active: dict[int, str | None] = {}
    for event in events:
        if event.code not in MEANINGFUL_CODES:
            continue
        if (
            event.code == "card.draw.private"
            and event.details.get("reason") == "opening hand"
        ):
            continue
        if event.code == "combat.damage" and not event.details.get("assignments"):
            continue
        if event.code == "combat.attack" and not event.details.get("attackers"):
            continue
        if event.code == "combat.block" and not event.details.get("blocks"):
            continue
        grouped[event.turn_sequence].append(
            {
                "event_id": event.event_id,
                "phase": event.phase,
                "step": event.step,
                "actor": event.actor,
                "code": event.code,
                "summary": _event_description(engine, event),
                "details": event.details,
            }
        )
        active[event.turn_sequence] = event.active_player
    return [
        {"turn": turn, "active_player": active.get(turn), "events": grouped[turn]}
        for turn in sorted(grouped)
    ]

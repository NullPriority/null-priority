from __future__ import annotations

"""Trigger once per paid mana unit after a qualifying cast becomes committed."""

from collections.abc import Sequence

from ...commander import current_commander_objects
from ...creature_subtypes import CREATURE_SUBTYPES
from ...mana_spend_rules import RedSpellCopyMana, decode_commander_scry_mana, decode_dragon_cast_life_mana
from ...event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT, event_spell_copy_effect
from ..event_spell_copy import capture_event_spell_copy_source
from ...model import StackItem
from ..mana_pool_payment import ManaPoolAllocation
from ..spell_cast_events import SpellCastEvent


def _commander_creature_types(host, controller: str) -> set[str]:
    result = set()
    for card in current_commander_objects(host.state, controller):
        data = host._effective_card_data(card)
        types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
        if types & {"creature", "kindred"}:
            result.update(subtypes & CREATURE_SUBTYPES)
    return result


def _paid_cast_trigger(host, source, *, label, effect) -> StackItem:
    ref = host._next_ref("S")
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=source.controller,
        label=label,
        source_object_id=source.source_object_id,
        visibility=list(host.seats),
        context={
            "event": "spell.cast",
            "source_logical_object_id": source.source_logical_object_id,
            "dynamic_effects": [effect],
        },
    )


def _red_spell_copy_trigger(host, source, event, copy_source):
    ref = host._next_ref("S")
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref), ref=ref, kind="triggered_ability",
        controller=source.controller, label="Copy red spell from mana spent to cast",
        source_object_id=source.source_object_id, visibility=list(host.seats),
        context={"event": "spell.cast", "stack": event.stack_ref,
                 "source_logical_object_id": source.source_logical_object_id,
                 EVENT_SPELL_COPY_CONTEXT: copy_source.to_dict(), "dynamic_effects": [event_spell_copy_effect()]},
    )


def spent_mana_cast_triggers(
    host,
    event: SpellCastEvent,
    payments: Sequence[ManaPoolAllocation],
) -> list[StackItem]:
    """Read effective commanders and the actual spell once the cast is committed."""
    spell_types = set(event.subtypes) & CREATURE_SUBTYPES if "creature" in event.types else set()
    red_spell = "R" in (event.colors or ()) and bool({"instant", "sorcery"}.intersection(event.types))
    if not spell_types and not red_spell:
        return []
    copy_source = None
    shared_by_controller = {}
    triggers = []
    for payment in payments:
        for unit, count in payment.units:
            copy_rider = RedSpellCopyMana.decode(unit.restriction) if red_spell else None
            if copy_rider is not None:
                if unit.color != "R" or copy_rider.controller != event.controller:
                    raise ValueError("Copy-triggering mana requires its original red payment by the caster")
                if copy_source is None:
                    target = next((spell for spell in host.state.stack if spell.ref == event.stack_ref), None)
                    if (
                        target is None or target.kind != "spell" or target.controller != event.controller
                        or target.card_object_id != event.object_id
                    ):
                        raise ValueError("Copy-triggering mana lost its committed spell")
                    copy_source = capture_event_spell_copy_source(host, target)
                    if copy_source.logical_object_id != event.logical_object_id:
                        raise ValueError("Copy-triggering mana changed its spell incarnation")
                triggers.extend(_red_spell_copy_trigger(host, copy_rider, event, copy_source) for _ in range(count))
                continue
            if not spell_types:
                continue
            rider = decode_dragon_cast_life_mana(unit.restriction)
            if rider is not None:
                if rider.controller == event.controller and "dragon" in spell_types:
                    triggers.extend(_paid_cast_trigger(
                        host, rider, label="Gain 2 life from mana spent to cast",
                        effect={"op": "life", "player": "$controller", "delta": 2},
                    ) for _ in range(count))
                continue
            rider = decode_commander_scry_mana(unit.restriction)
            if rider is None:
                continue
            if rider.controller not in shared_by_controller:
                shared_by_controller[rider.controller] = bool(
                    spell_types & _commander_creature_types(host, rider.controller)
                )
            if shared_by_controller[rider.controller]:
                triggers.extend(_paid_cast_trigger(
                    host, rider, label="Scry 1 from mana spent to cast",
                    effect={"op": "scry", "player": "$controller", "count": 1},
                ) for _ in range(count))
    return triggers

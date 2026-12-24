from __future__ import annotations

"""Trigger once per paid mana unit after a qualifying cast becomes committed."""

from collections.abc import Sequence

from ...commander import owned_commander_characteristics
from ...creature_subtypes import CREATURE_SUBTYPES
from ...mana_spend_rules import (
    BarracksGnomeTriggerMana,
    CommanderScryMana,
    CommanderSpendScryMana,
    DragonLifeGainMana,
    decode_source_bound_cast_mana,
)
from ...model import StackItem
from ..mana_pool_payment import ManaPoolAllocation
from ..spell_cast_events import SpellCastEvent


def _commander_creature_types(host, controller: str) -> set[str]:
    result = set()
    for data in owned_commander_characteristics(host, controller):
        types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
        if types & {"creature", "kindred"}:
            result.update(subtypes & CREATURE_SUBTYPES)
    return result


def _paid_mana_trigger(host, source, *, label, effect) -> StackItem:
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


COMMANDER_SPEND_FIELD = "commander_spend_scry_v1"


def bind_commander_spend_scry(state, item, effect):
    """Read the paid commander's history on resolution, even if it has left the stack."""
    from ...commander_cast_counts import commander_cast_count

    oracle_id = item.context[COMMANDER_SPEND_FIELD]
    if (item.kind != "triggered_ability" or item.context.get("event") != "spell.cast"
            or type(oracle_id) is not str or not oracle_id
            or effect != {"op": "scry", "player": "$controller", "count": COMMANDER_SPEND_FIELD}):
        raise ValueError("Invalid commander spend Scry binding")
    count = commander_cast_count(state, item.controller, oracle_id)
    return {**effect, "count": count}


def spent_mana_cast_triggers(
    host,
    event: SpellCastEvent,
    payments: Sequence[ManaPoolAllocation],
) -> list[StackItem]:
    """Read effective commanders and the actual spell once the cast is committed."""
    spell_types = set(event.subtypes) & CREATURE_SUBTYPES if "creature" in event.types else set()
    shared_by_controller = {}
    triggered_barracks: set[tuple[str, str, str]] = set()
    triggers = []
    for payment in payments:
        for unit, count in payment.units:
            rider = decode_source_bound_cast_mana(unit.restriction)
            if isinstance(rider, CommanderSpendScryMana):
                from ...native_rules import native

                card = host.state.cards[event.object_id]
                occurrences = native.commander_spend_scry(
                    rider.controller, event.controller, card.owner, card.is_commander, count,
                )
                for _ in range(occurrences):
                    trigger = _paid_mana_trigger(
                        host, rider, label="Scry X from mana spent to cast your commander",
                        effect={"op": "scry", "player": "$controller", "count": COMMANDER_SPEND_FIELD},
                    )
                    trigger.context[COMMANDER_SPEND_FIELD] = card.oracle_id
                    triggers.append(trigger)
            elif isinstance(rider, CommanderScryMana) and spell_types:
                if rider.controller not in shared_by_controller:
                    shared_by_controller[rider.controller] = bool(
                        spell_types & _commander_creature_types(host, rider.controller)
                    )
                if shared_by_controller[rider.controller]:
                    triggers.extend(_paid_mana_trigger(
                        host, rider, label="Scry 1 from mana spent to cast",
                        effect={"op": "scry", "player": "$controller", "count": 1},
                    ) for _ in range(count))
            elif isinstance(rider, DragonLifeGainMana) and "dragon" in spell_types and event.controller == rider.controller:
                triggers.extend(_paid_mana_trigger(
                    host, rider, label="Gain 2 life from mana spent to cast a Dragon",
                    effect={"op": "life", "player": "$controller", "delta": 2},
                ) for _ in range(count))
            elif isinstance(rider, BarracksGnomeTriggerMana):
                if event.controller != rider.controller or not (set(event.types) & {"artifact", "creature"}):
                    continue
                from ..thousand_moons_smithy import (
                    BACK_FACE,
                    barracks_trigger_effect_spec,
                    is_barracks_of_the_thousand,
                )

                source_card = host.state.cards.get(rider.source_object_id)
                if (
                    source_card is None
                    or source_card.logical_object_id != rider.source_logical_object_id
                    or source_card.controller != rider.controller
                    or not is_barracks_of_the_thousand(source_card, host=host)
                ):
                    continue
                source_key = (rider.controller, rider.source_object_id, rider.source_logical_object_id)
                if source_key in triggered_barracks:
                    continue
                triggered_barracks.add(source_key)
                triggers.append(_paid_mana_trigger(
                    host,
                    rider,
                    label=f"{BACK_FACE}: create Gnome Soldier token",
                    effect=barracks_trigger_effect_spec(),
                ))
    return triggers

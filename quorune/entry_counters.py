from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Iterable, Literal, Mapping, Protocol, Sequence

from .team import TeamLedger
from .type_subtype_vocabulary import correlated_subtypes

from .characteristic_evaluation import type_parts
from .replacement import (
    AddAffectedObjectCounter,
    CreateAffectedObjectCounter,
    ReplacementClass,
    ReplacementEffect,
)
from .entry_counter_model import (
    DynamicEntryCounterAmountSpec,
    DynamicEntryCounterValueSource,
    PUBLIC_MAXIMUM_ENTRY_COUNTER_NAMES,
    ENTRY_CREATURE_VALUE_SOURCES,
    EntryCounterError,
    EffectEntryCounter,
    IntrinsicEntryCounter,
    intrinsic_entry_counters,
)
from .turn_history import current_turn_history_events


class EntryCharacteristicsQuery(Protocol):
    state: Any

    def _effective_card_data(
        self,
        card: Any,
        *,
        printed_entry_characteristics: bool = False,
    ) -> Mapping[str, Any]: ...


def _current_history_entry_value(host: Any, source: DynamicEntryCounterValueSource, controller: str) -> int:
    if source is DynamicEntryCounterValueSource.CONTROLLER_INSTANT_SORCERY_CASTS:
        from .public_history_query_model import PublicHistoryQuerySpec, public_history_query_value

        query = PublicHistoryQuerySpec("spell_cast", types_any=("instant", "sorcery"))
        value = public_history_query_value(host.state, controller, query)
        if value is None:
            raise EntryCounterError("Entry loyalty requires the current turn's typed cast history")
        return value
    if source is DynamicEntryCounterValueSource.CONTROLLER_COMMANDER_CAST_COUNT:
        from .commander_cast_counts import controller_commander_cast_count

        return controller_commander_cast_count(host.state, controller)
    history = host.state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != host.state.turn_sequence:
        raise EntryCounterError("Entry turn history is unavailable")
    kinds = {
        DynamicEntryCounterValueSource.CONTROLLER_PERMANENTS_LEFT: "permanent_left",
        DynamicEntryCounterValueSource.CONTROLLER_LIFE_GAINED: "player_gained_life",
        DynamicEntryCounterValueSource.CONTROLLER_CREATURES_DIED: "creature_died",
    }
    if source is DynamicEntryCounterValueSource.CONTROLLER_PERMANENTS_LEFT and history.departure_history_version != 1:
        raise EntryCounterError("Entry departure history is unavailable")
    events = current_turn_history_events(history, turn_sequence=host.state.turn_sequence, kind=kinds[source])
    if source is DynamicEntryCounterValueSource.CONTROLLER_LIFE_GAINED:
        return sum(event.amount for event in events if event.target == controller)
    return sum(event.actor == controller for event in events)


def _public_maximum_entry_value(host, card, destination_controller, source):
    if source is DynamicEntryCounterValueSource.MAX_OPPONENT_DRAWS:
        from .drawing.restrictions import drawn_this_turn

        return max((drawn_this_turn(host, seat) for seat in host.active_seats
                    if seat != destination_controller), default=0)

    from .characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from .dynamic_characteristics import query_characteristic_count
    from .object_predicate import ObjectQuerySpec

    quantity = CharacteristicQuantitySpec(
        CharacteristicQuantityScope.CONTROLLER_ZONE,
        ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    )
    perspective = copy.copy(card)
    counts = []
    for seat in host.active_seats:
        perspective.controller = seat
        counts.append(query_characteristic_count(host, perspective, quantity))
    return max(counts, default=0)


def _current_creature_entry_value(host, entering_card, controller, source):
    """Measure current public creatures before moving any object in the entry."""
    from .counter_snapshot import permanent_counter_snapshot
    from .object_query import exact_numeric_characteristic

    player = host.state.players.get(controller)
    if player is None or not player.in_game:
        raise EntryCounterError("The entering controller is unavailable")
    include_graveyard = source is DynamicEntryCounterValueSource.MAX_CONTROLLED_POWER_AND_GRAVEYARD
    zones = ("battlefield", "graveyard") if include_graveyard else ("battlefield",)
    creatures = []
    for zone in zones:
        for object_id in player.zones[zone]:
            card = host.state.cards[object_id]
            if card.zone != zone:
                raise EntryCounterError("A public entry-quantity object changed zones")
            if zone == "battlefield" and (
                card.phased_out or card.controller != controller or object_id == entering_card.object_id
            ):
                continue
            if zone == "graveyard" and (card.owner != controller or card.object_kind != "card"):
                continue
            data = host._effective_card_data(card)
            types, _, _ = host._type_parts(str(data.get("type_line") or ""))
            if "creature" in types:
                creatures.append((card, data))
    if source is DynamicEntryCounterValueSource.TOTAL_OTHER_CONTROLLED_PLUS_COUNTERS:
        return sum(permanent_counter_snapshot(card.counters).get("+1/+1", 0) for card, _ in creatures)
    if source is DynamicEntryCounterValueSource.OTHER_CONTROLLED_RED_AND_GREEN_COUNTS:
        return sum(color in data["colors"] for _, data in creatures for color in ("R", "G"))
    use_sum = source is DynamicEntryCounterValueSource.TOTAL_OTHER_CONTROLLED_TOUGHNESS
    statistic = "toughness" if use_sum else "power"
    values = [exact_numeric_characteristic(card, data, statistic) for card, data in creatures]
    if any(value is None for value in values):
        raise EntryCounterError("A matched creature statistic is unavailable")
    return max(0, sum(values) if use_sum else max(values, default=0))


def maximum_exiled_card_mana_value(host: EntryCharacteristicsQuery) -> int:
    """Measure face-up cards in current exile before the entering card moves."""
    maximum = 0
    for card in host.state.cards.values():
        if card.zone != "exile" or not card.is_card_object or card.face_down:
            continue
        mana_value = host._effective_card_data(card).get("mana_value")
        if type(mana_value) not in {int, float} or not 0 <= mana_value < float("inf") or mana_value % 1:
            raise EntryCounterError("A face-up exiled card has no supported mana value")
        maximum = max(maximum, int(mana_value))
    return maximum


def _turn_history_entry_counter_value(
    host: Any,
    card: Any,
    destination_controller: str,
    source: DynamicEntryCounterValueSource,
    *,
    was_cast: bool,
) -> int:
    events = {
        kind: current_turn_history_events(
            host.state.turn_history,
            turn_sequence=host.state.turn_sequence,
            kind=kind,
        )
        for kind in (
            "creature_attacked",
            "creature_died",
            "player_lost_life",
            "spell_cast",
        )
    }
    if source is DynamicEntryCounterValueSource.CONTROLLER_ATTACKED:
        return int(
            any(
                event.actor == destination_controller
                for event in events["creature_attacked"]
            )
        )
    if source is DynamicEntryCounterValueSource.CONTROLLER_OTHER_SPELLS_CAST:
        current_incarnation = card.logical_object_id if was_cast else None
        return sum(
            event.actor == destination_controller
            and event.object_incarnation != current_incarnation
            for event in events["spell_cast"]
        )
    if source is DynamicEntryCounterValueSource.CONTROLLER_SPELLS_CAST:
        return sum(
            event.actor == destination_controller
            for event in events["spell_cast"]
        )
    if source is DynamicEntryCounterValueSource.CREATURES_DIED:
        return len(events["creature_died"])
    if source is DynamicEntryCounterValueSource.OTHER_SPELLS_CAST:
        current_incarnation = card.logical_object_id if was_cast else None
        return sum(
            event.object_incarnation != current_incarnation
            for event in events["spell_cast"]
        )
    if source is DynamicEntryCounterValueSource.OPPONENTS_LIFE_LOST:
        opponents = set(host.active_seats) - {destination_controller}
        return sum(
            event.amount
            for event in events["player_lost_life"]
            if event.target in opponents
        )
    raise EntryCounterError(
        "Dynamic entry counter value source is unsupported"
    )


def dynamic_entry_counter_amount(
    host: Any,
    *,
    card: Any,
    destination_controller: str,
    amount_spec: DynamicEntryCounterAmountSpec,
    mana_colors_spent: Sequence[str] = (),
) -> int:
    """Resolve one dynamic entry amount before replacement ordering."""

    if not destination_controller:
        raise EntryCounterError(
            "Dynamic entry counter amounts require a destination controller"
        )
    from .rules.stack_controller_payment_cost import live_spell_for_card
    from .rules.entry_cast_information import resolving_spell_payment

    # Use the same live incarnation for every price and X reader. A card
    # elsewhere cannot inherit a stale stack row, even by physical ID.
    try:
        cards = getattr(host.state, "cards", None)
        current = cards.get(card.object_id) if cards is not None else None
        target = (current if current is not None and current is not card
                  and current.zone == card.zone and current.logical_object_id == card.logical_object_id
                  and getattr(current, "ref", None) == getattr(card, "ref", None)
                  and getattr(current, "owner", None) == getattr(card, "owner", None)
                  else card)
        item = live_spell_for_card(host, target, entry=True) if card.zone == "stack" else None
        payment = resolving_spell_payment(target, item)
    except (AttributeError, ValueError) as exc:
        raise EntryCounterError("Invalid resolving spell or payment identity") from exc
    was_cast = item is not None and item.kind == "spell"
    source = amount_spec.value_source
    if source is DynamicEntryCounterValueSource.CAST_X:
        # A nonstack entry cannot inherit a stale announcement. Copies
        # carry X even though they were not themselves cast.
        from .rules.casting_additional_costs import announced_cost_x

        try:
            value = announced_cost_x(item.x_value) if item is not None else 0
        except ValueError as exc:
            raise EntryCounterError("Invalid resolving spell X") from exc
    elif source is DynamicEntryCounterValueSource.MANA_COLORS_SPENT:
        if payment is not None:
            value = sum(payment.count_for(card, color) > 0 for color in "WUBRG")
        elif was_cast:
            colors = tuple(mana_colors_spent)
            if any(color not in tuple("WUBRG") for color in colors) or len(set(colors)) != len(colors):
                raise EntryCounterError("Expected distinct colors spent on this cast")
            value = len(colors)
        else:
            value = 0
    elif source is DynamicEntryCounterValueSource.MANA_OF_COLOR_SPENT:
        if was_cast and payment is None:
            raise EntryCounterError('Paid-color entry requires actual mana-unit payment provenance')
        value = payment.count_for(card, amount_spec.mana_color) if payment is not None else 0
    elif source is DynamicEntryCounterValueSource.CONTROLLER_LIFE_TOTAL:
        player = host.state.players.get(destination_controller)
        if player is None or type(player.life) is not int:
            raise EntryCounterError("The entering controller's life total is unavailable")
        value = max(0, player.life)
    elif source is DynamicEntryCounterValueSource.MAX_EXILED_CARD_MANA_VALUE:
        value = maximum_exiled_card_mana_value(host)
    elif source in PUBLIC_MAXIMUM_ENTRY_COUNTER_NAMES:
        value = _public_maximum_entry_value(host, card, destination_controller, source)
    elif source in ENTRY_CREATURE_VALUE_SOURCES:
        value = _current_creature_entry_value(host, card, destination_controller, source)
    elif source is DynamicEntryCounterValueSource.CAST_BY_ENTRY_CONTROLLER:
        from .rules.entry_cast_information import capture_stack_cast_receipt

        receipt = capture_stack_cast_receipt(host, card) if was_cast else None
        value = int(receipt is not None and receipt.caster == destination_controller)
    elif source is DynamicEntryCounterValueSource.CAST_FROM_HAND:
        value = int(
            was_cast and item.context.get("cast_origin") == "hand"
        )
    elif source is DynamicEntryCounterValueSource.ESCAPED:
        from .rules.entry_cast_information import stack_spell_used_escape

        escaped = stack_spell_used_escape(item, card=card)
        value = int(card.zone == "stack" and was_cast and escaped)
    elif source is DynamicEntryCounterValueSource.MANA_WAS_SPENT:
        raw = item.context.get("mana_spent_total", 0) if was_cast else 0
        if type(raw) is not int or raw < 0:
            raise EntryCounterError(
                "Dynamic entry mana-spent provenance is malformed"
            )
        value = int((payment.total_for(card) if payment is not None else raw) > 0)
    elif source is DynamicEntryCounterValueSource.MANA_SPENT_TOTAL:
        raw = item.context.get("mana_spent_total", 0) if was_cast else 0
        if type(raw) is not int or raw < 0:
            raise EntryCounterError(
                "Dynamic entry mana-spent provenance is malformed"
            )
        value = payment.total_for(card) if payment is not None else raw
    elif source is DynamicEntryCounterValueSource.PUBLIC_QUERY:
        from .dynamic_characteristics import query_characteristic_count

        assert amount_spec.quantity is not None
        prospective_source = copy.copy(card)
        prospective_source.controller = destination_controller
        value = query_characteristic_count(
            host,
            prospective_source,
            amount_spec.quantity,
        )
    elif source in {
        DynamicEntryCounterValueSource.CONTROLLER_COMMANDER_CAST_COUNT,
        DynamicEntryCounterValueSource.CONTROLLER_INSTANT_SORCERY_CASTS,
        DynamicEntryCounterValueSource.CONTROLLER_PERMANENTS_LEFT,
        DynamicEntryCounterValueSource.CONTROLLER_LIFE_GAINED,
        DynamicEntryCounterValueSource.CONTROLLER_CREATURES_DIED,
    }:
        value = _current_history_entry_value(host, source, destination_controller)
    else:
        value = _turn_history_entry_counter_value(
            host, card, destination_controller, source, was_cast=was_cast,
        )
    return amount_spec.amount(value)


def capture_prospective_entry_characteristics(
    host: EntryCharacteristicsQuery,
    *,
    card: Any,
    enter_face: str | None,
    battlefield_entry: bool = True,
) -> tuple[Mapping[str, Any], str]:
    """Snapshot printed entry characteristics before replacement ordering."""

    prospective_card = copy.deepcopy(card)
    from .shared_type_doors import shared_type_doors_enabled, shared_type_entry_doors
    if battlefield_entry and shared_type_doors_enabled(getattr(host, "state", None)):
        prospective_card.shared_type_doors = shared_type_entry_doors(
            host.state, card, host.card_record(card), enter_face=enter_face,
        )
    if enter_face is not None:
        prospective_card.active_face = enter_face
        if battlefield_entry:
            # Keep a selected modal face on the isolated preview while the physical card is still in hand.
            prospective_card.annotations["prospective_cast_face"] = True
    characteristics = host._effective_card_data(
        prospective_card,
        printed_entry_characteristics=True,
    )
    return characteristics, str(characteristics.get("type_line") or "")


def intrinsic_entry_counter_effects(
    *,
    object_ref: str,
    destination_controller: str,
    counters: Sequence[IntrinsicEntryCounter],
) -> tuple[ReplacementEffect, ...]:
    """Lower intrinsic instructions to mandatory self-replacement effects."""

    if not object_ref or not destination_controller:
        raise EntryCounterError(
            "Entry counter effects require object and controller identity"
        )
    effects: list[ReplacementEffect] = []
    for sequence, counter in enumerate(counters):
        if not isinstance(counter, IntrinsicEntryCounter):
            raise EntryCounterError(
                "Entry counter effects require typed counter instructions"
            )
        if counter.amount == 0:
            continue
        source_ref = f"rule:{counter.rule_id}:{object_ref}"
        identity = f"{object_ref}:{counter.counter_name}:{counter.rule_id}"
        conditions = {"destination": {"eq": "battlefield"}, "object_ref": {"eq": object_ref}}
        if counter.required_type is None:
            source_ref += f":{sequence}"
            identity += f":{sequence}"
        else:
            conditions["object_types"] = {"contains": counter.required_type}
        effects.append(
            ReplacementEffect(
                effect_id=f"replacement.intrinsic-entry-counter:{identity}",
                source_id=source_ref,
                event_kind="zone.change",
                replacement_class=ReplacementClass.SELF_REPLACEMENT,
                conditions=conditions,
                operations=(
                    CreateAffectedObjectCounter(
                        counter_name=counter.counter_name,
                        amount=counter.amount,
                        placing_player=destination_controller,
                        source_ref=source_ref,
                        sequence=sequence,
                    ),
                ),
                label=(
                    f"{object_ref}: enter with {counter.amount} "
                    f"{counter.counter_name} counter(s)"
                ),
            )
        )
    return tuple(effects)


def effect_entry_counter_effects(
    *,
    object_ref: str,
    counters: Sequence[EffectEntryCounter],
) -> tuple[ReplacementEffect, ...]:
    """Lower effect-generated entry counters into the same event tree."""

    if type(object_ref) is not str or not object_ref:
        raise EntryCounterError(
            "Effect entry counter effects require object identity"
        )
    effects: list[ReplacementEffect] = []
    for sequence, counter in enumerate(counters):
        if not isinstance(counter, EffectEntryCounter):
            raise EntryCounterError(
                "Effect entry counters require typed instructions"
            )
        conditions = {
            "destination": {"eq": counter.destination},
            "object_ref": {"eq": object_ref},
        }
        if counter.required_entry_type is not None:
            conditions["object_types"] = {"contains": counter.required_entry_type}
        operation = AddAffectedObjectCounter if counter.additional else CreateAffectedObjectCounter
        effects.append(
            ReplacementEffect(
                effect_id=(
                    "replacement.effect-entry-counter:"
                    f"{object_ref}:{counter.source_ref}:{sequence}:"
                    f"{counter.counter_name}:{counter.rule_id}"
                ),
                source_id=counter.source_ref,
                event_kind="zone.change",
                replacement_class=ReplacementClass.SELF_REPLACEMENT,
                conditions=conditions,
                operations=(
                    operation(
                        counter_name=counter.counter_name,
                        amount=counter.amount,
                        placing_player=counter.placing_player,
                        source_ref=counter.source_ref,
                        sequence=sequence,
                        exile_only=counter.destination == "exile",
                    ),
                ),
                label=(
                    f"{object_ref}: enter with {counter.amount} "
                    f"{counter.counter_name} counter(s)"
                ),
            )
        )
    return tuple(effects)


@dataclass(frozen=True)
class BattleProtectorPlan:
    action: Literal["skip", "automatic", "choose", "graveyard"]
    candidates: tuple[str, ...] = ()


def battle_protector_plan(
    *,
    card_types: Iterable[str],
    subtypes: Iterable[str],
    controller: str,
    protector: str | None,
    active_seats: Sequence[str],
    state: Any = None,
    entry: bool,
    attacked: bool = False,
) -> BattleProtectorPlan:
    """CR 310.9a, 310.11 and 310.12a using the current team topology."""
    types = {value.casefold() for value in card_types}
    if "battle" not in types:
        return BattleProtectorPlan("skip")
    terms = {value.casefold() for value in subtypes}
    # A Battle Creature can have creature types. Reject unrecognized terms
    # even alongside Siege, so a new battle type cannot silently pass.
    unknown = terms - correlated_subtypes(terms, types)
    battle_types = correlated_subtypes(terms, {"battle"})
    unsupported = unknown | (battle_types - {"siege"})
    if unsupported:
        raise EntryCounterError(
            "The protector predicate for Battle type(s) "
            f"{sorted(unsupported)} is not compiled"
        )
    if controller not in active_seats:
        raise EntryCounterError("A Battle requires an active controller")
    siege = "siege" in battle_types
    candidates = (controller,)
    if siege:
        try:
            teams = TeamLedger.read(state)
            candidates = tuple(
                seat for seat in active_seats if teams.are_opponents(controller, seat)
            )
        except ValueError as exc:
            raise EntryCounterError("Invalid Siege team topology") from exc
    if not entry:
        # CR 704.5x waits only for absence. A live, ineligible protector
        # must be replaced under 704.5y even while the battle is attacked.
        if protector in candidates or (attacked and protector not in active_seats):
            return BattleProtectorPlan("skip")
    if not candidates:
        if entry:
            raise EntryCounterError("No opponent is available to protect this Siege")
        return BattleProtectorPlan("graveyard")
    return BattleProtectorPlan("choose" if siege else "automatic", candidates)


def validate_battle_entry_protector(
    *,
    card_types: Sequence[str],
    subtypes: Sequence[str],
    controller: str,
    supplied_protector: str | None,
    active_seats: Sequence[str],
    state: Any = None,
) -> str | None:
    """Validate the represented ordinary Battle protector assignment."""

    plan = battle_protector_plan(
        card_types=card_types,
        subtypes=subtypes,
        controller=controller,
        protector=supplied_protector,
        active_seats=active_seats, state=state,
        entry=True,
    )
    if plan.action == "skip":
        return None
    if plan.action == "automatic":
        return controller
    if supplied_protector not in plan.candidates:
        raise EntryCounterError(
            "A Siege must enter protected by one of its controller's opponents"
        )
    return supplied_protector


def prospective_battle_entry_protector(
    *,
    destination: str,
    entry_characteristics: Mapping[str, Any],
    controller: str,
    supplied_protector: str | None,
    active_seats: Sequence[str],
    state: Any = None,
    error_type: type[Exception],
) -> str | None:
    """Validate the Battle protector against prospective entry data."""

    if destination != "battlefield":
        return None
    card_types, subtypes, _ = type_parts(
        str(entry_characteristics.get("type_line") or "")
    )
    try:
        return validate_battle_entry_protector(
            card_types=tuple(sorted(card_types)),
            subtypes=tuple(sorted(subtypes)),
            controller=controller,
            supplied_protector=supplied_protector,
            active_seats=active_seats, state=state,
        )
    except EntryCounterError as exc:
        raise error_type(str(exc)) from exc


def mark_intrinsic_entry_counters_initialized(
    card: Any,
    *,
    destination: str,
    destination_type_line: str,
) -> None:
    """Retain zero-loyalty SBA eligibility after entry counters leave."""

    if destination != "battlefield":
        return
    card_types, _subtypes, _supertypes = type_parts(destination_type_line)
    if "planeswalker" in card_types:
        card.annotations["loyalty_initialized"] = True


__all__ = [
    "BattleProtectorPlan",
    "battle_protector_plan",
    "capture_prospective_entry_characteristics",
    "dynamic_entry_counter_amount",
    "EntryCounterError",
    "EntryCharacteristicsQuery",
    "EffectEntryCounter",
    "IntrinsicEntryCounter",
    "effect_entry_counter_effects",
    "intrinsic_entry_counter_effects",
    "intrinsic_entry_counters",
    "mark_intrinsic_entry_counters_initialized",
    "prospective_battle_entry_protector",
    "validate_battle_entry_protector",
]

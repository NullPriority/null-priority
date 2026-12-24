from __future__ import annotations

"""Native zone and Undying preflight for a closed nonlethal loop segment."""

from copy import copy, deepcopy
from dataclasses import dataclass, replace
from typing import Any

from .characteristic_read_frames import CharacteristicReadHost, characteristic_read_frame
from .death_return import DeathReturnSpec
from .entry_copy import copiable_oracle_id
from .entry_counters import effect_entry_counter_effects
from .loop_grant_closure import LoopUndyingGrant
from .replacement_effects import ReplacementEffect
from .semantic_choices.context import SemanticChoiceContext
from .semantic_choices.death_return import DeathReturnWithCounterHandler
from .semantic_runtime.entry_state import EntryStateReplacementHandler
from .semantic_runtime.zone_replacement_model import PreparedZoneChange
from .semantic_runtime.zone_replacements import prepare_zone_change_replacement
from .semantic_runtime.zone_move_intent import ZoneMoveIntent
from .zone_object_state import reset_card_after_zone_change
from .zone_transition_model import (
    ZoneTransitionKind, prepare_move_entry_characteristics, sacrifice_transition_is_prohibited,
)


@dataclass(frozen=True, slots=True)
class LoopZoneCycle:
    departure: PreparedZoneChange
    return_to_battlefield: PreparedZoneChange


def _possible_irrelevant_zone_effects(host: Any, moving: Any) -> tuple[ReplacementEffect, ...]:
    entry_state = EntryStateReplacementHandler()
    effects: dict[str, ReplacementEffect] = {}
    for source in host.state.cards.values():
        if source.zone != "battlefield" or source.controller not in host.active_seats:
            continue
        for oracle in dict.fromkeys((source.oracle_id, copiable_oracle_id(source))):
            for program in host.semantics.runtime_handler_programs_for_oracle(
                oracle, active_zone="battlefield", event="zone.change",
            ):
                for index, descriptor in enumerate(program.handlers):
                    if descriptor.get("handler_id") != entry_state.handler_id:
                        raise ValueError("A potential zone replacement is outside the proved loop domain.")
                    node = entry_state.validate(descriptor)
                    if node.source_relation == "affected_object" and source.object_id != moving.object_id:
                        continue
                    if node.source_relation != "controller" or "land" not in node.subject_types:
                        raise ValueError("A potential zone replacement is outside the proved loop domain.")
                    effect = entry_state.source_replacement_effect(
                        descriptor, source_ref=source.ref, source_controller=source.controller,
                        component_id=f"{program.key}:{index}",
                    )
                    effects.setdefault(effect.effect_id, effect)
    return tuple(effects.values())


def _graveyard_view(host: Any, departed: Any) -> tuple[Any, Any]:
    card = deepcopy(departed)
    reset_card_after_zone_change(card, destination="graveyard", stack_to_battlefield=False)
    card.zone = "graveyard"
    card.zone_change_counter += 1
    card.zone_timestamp = host.state.timestamp_sequence + 1
    player = host.state.players[card.owner]
    zones = {
        **player.zones,
        "battlefield": [object_id for object_id in player.zones["battlefield"] if object_id != card.object_id],
        "graveyard": [*player.zones["graveyard"], card.object_id],
    }
    state = copy(host.state)
    state.cards = {**host.state.cards, card.object_id: card}
    state.players = {**host.state.players, card.owner: replace(player, zones=zones)}
    state.timestamp_sequence = card.zone_timestamp
    return CharacteristicReadHost(host, state), card


def _quiet_move(prepared: PreparedZoneChange, destination: str) -> bool:
    return (
        prepared.destination == destination and not prepared.entry_tapped
        and prepared.entry_life_payment == 0 and not prepared.entry_prohibited
        and not prepared.keyword_grants and not prepared.devour_sacrifices
        and not prepared.graveyard_copy_exiles and prepared.entry_land_discard is None
        and prepared.entry_basic_land_sacrifice is None
        and prepared.replacement_life is None and prepared.entry_face_id == "front"
        and all(value is None for value in (
            prepared.read_ahead_chapter, prepared.entry_chosen_color,
            prepared.entry_chosen_creature_type, prepared.entry_chosen_card_name,
        ))
    )


def _fixed_counter_increase(effect) -> bool:
    # The replacement registry has already authenticated these continuous
    # providers. Own-recipient additions depend only on the fixed controller,
    # placing player, recipient type, and a positive amount.
    wire = effect.to_dict()
    conditions = wire["conditions"]
    return (
        effect.event_kind == "counter.place" and effect.optional is False
        and set(conditions) == {"placing_player", "target_controller", "counter_recipient_types_v1", "amount"}
        and conditions["placing_player"] == conditions["target_controller"]
        and set(conditions["placing_player"]) == {"eq"}
        and conditions["amount"] == {"gte": 1}
        and conditions["counter_recipient_types_v1"] == {"contains_any": ["creature", "planeswalker", "player"]}
        and wire["operations"] == [{"op": "add", "field": "amount", "amount": 1}]
    )


def certify_loop_zone_cycle(
    host: Any, ballista: Any, grant: LoopUndyingGrant, *, return_counters: int = 1,
) -> LoopZoneCycle:
    """Preflight the exact sacrificed incarnation and its owner's one-counter return.

    The grant and fixed-source domain are caller-owned. Trigger choices,
    observers, state-based actions, and allocation of live replay identities
    remain separate obligations of the compact executor.
    """
    irrelevant = _possible_irrelevant_zone_effects(host, ballista)
    has_fixed_counter_increase = return_counters > 1
    stopped = replace(ballista, counters={}, keyword_counter_timestamps={})
    kind = ZoneTransitionKind.SACRIFICE
    if (ballista.unearthed or sacrifice_transition_is_prohibited(host.state, stopped, kind)
            or host.state.cards.get(grant.provider_object_id) is None):
        raise ValueError("The loop source cannot perform its ordinary sacrifice.")
    departure_state = copy(host.state)
    departure_state.cards = {**host.state.cards, ballista.object_id: stopped}
    departure_host = CharacteristicReadHost(host, departure_state)
    departure = prepare_zone_change_replacement(departure_host, stopped, "graveyard", transition_kind=kind)
    if (not _quiet_move(departure, "graveyard") or departure.journal or departure.counter_events
            or any(effect not in irrelevant and not (has_fixed_counter_increase and _fixed_counter_increase(effect))
                   for effect in departure.effects)):
        raise ValueError("The sacrifice has a different destination or an unsupported replacement.")

    returning_host, returning = _graveyard_view(host, stopped)
    old = returning.owner
    stack_ref = "closed-loop-undying-proof"
    program = host.semantics.get(grant.trigger_key)
    undying = DeathReturnSpec.for_keyword("undying")
    if program is None or tuple(program.effects) != (undying.effect_descriptor(),):
        raise ValueError("The loop source no longer has the verified Undying instruction.")
    effect = {
        **program.effects[0], "player": old, "card": returning.ref,
        "expected_zone_change_counter": returning.zone_change_counter,
        "departure_counters": stopped.counters, "source": stack_ref,
    }
    with characteristic_read_frame(returning_host):
        query = returning_host._semantic_choice_query(old, effect=effect, source_ref=returning.ref)
        choice = DeathReturnWithCounterHandler().prepare(effect, SemanticChoiceContext(
            actor=old, stack_ref=stack_ref, stack_controller=old, stack_label="Undying",
            source_ref=returning.ref, card_ref=returning.ref, semantic_program_id=program.key,
            semantic_program_version=program.version, query=query,
        ))
        if choice.request is not None or len(choice.preparation_intents) != 1:
            raise ValueError("The Undying instruction has no automatic current-incarnation return.")
        move = choice.preparation_intents[0]
        if (not isinstance(move, ZoneMoveIntent) or move.expected_zone_change_counter != returning.zone_change_counter
                or move.destination != "battlefield" or move.new_controller != old
                or move.object_ref != returning.ref or len(move.effect_entry_counters) != 1):
            raise ValueError("The Undying instruction no longer binds the same owner and incarnation.")
        characteristics, _ = prepare_move_entry_characteristics(
            returning_host, returning, None, False, "battlefield", cloaked=False, meld_entry=None,
        )
        if "land" in returning_host._type_parts(str(characteristics.get("type_line") or ""))[0]:
            raise ValueError("Land-entry rules could affect the returning object.")
        expected_effect, = effect_entry_counter_effects(
            object_ref=returning.ref, counters=move.effect_entry_counters,
        )
        arrival = prepare_zone_change_replacement(
            returning_host, returning, "battlefield", destination_controller=old,
            entry_characteristics=characteristics, effect_entry_counters=move.effect_entry_counters,
        )
    additions = {effect.effect_id for effect in arrival.effects
                 if has_fixed_counter_increase and _fixed_counter_increase(effect)}
    if (not _quiet_move(arrival, "battlefield") or arrival.resolved_destination_controller != old
            or len(arrival.counter_events) != 1 or len(arrival.journal) != return_counters
            or expected_effect not in arrival.effects
            or any(effect != expected_effect and effect not in irrelevant and effect.effect_id not in additions
                   for effect in arrival.effects)
            or arrival.journal[0].effect_id != expected_effect.effect_id
            or any(selection.effect_id not in additions or tuple(selection.path) != (0,)
                   for selection in arrival.journal[1:])):
        raise ValueError("The return would require an unsupported entry replacement or consequence.")
    counter = arrival.counter_events[0]
    if (counter.kind != "counter.place" or counter.affected_object is None
            or counter.affected_object.object_id != ballista.object_id
            or counter.payload.get("counter_name") != "+1/+1" or counter.payload.get("amount") != return_counters
            or counter.payload.get("placing_player") != old):
        raise ValueError("The Undying return has a different counter event.")
    return LoopZoneCycle(departure, arrival)

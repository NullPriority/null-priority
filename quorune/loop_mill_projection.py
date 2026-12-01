"""Project a closed mill interval between two native witnesses."""

from dataclasses import replace
from typing import TYPE_CHECKING

from .loop_mill_outcome import MillCycleOutcome, mill_choice_boundary
from .record_checkpoint import authoritative_state_hash
from .rules.permanent_event_state import current_zone_event_characteristics
from .zone_object_state import reset_card_after_zone_change
from .zone_trigger_events import sealed_public_characteristic_facts

if TYPE_CHECKING:
    from .model import GameState
    from .session import CommanderSession


def project_closed_mills(session: "CommanderSession", before: "GameState", outcome: MillCycleOutcome, extra: int, holds) -> bool:
    engine, state = session.engine, session.state
    seat, target = state.active_player, outcome.target
    at_choice = seat is not None and mill_choice_boundary(state, seat)
    if (extra < 1 or seat is None or (state.priority_player != seat and not at_choice) or extra > outcome.safe_repeats(state)
            or state.turn_history is None or before.turn_history is None or len(state.stack) < 2):
        return False
    counters = state.ref_counters
    deltas = {key: value - before.ref_counters.get(key, 0) for key, value in counters.items()}
    changed = {key for key, delta in deltas.items() if delta}
    event_step = state.event_sequence - before.event_sequence
    priority_step = state.priority_epoch - before.priority_epoch
    revision_step = state.revision - before.revision
    if (not before.ref_counters.keys() <= counters.keys() or any(delta < 0 for delta in deltas.values())
            or changed - {"S", "TB", "decision", "yield_change:stack", "yield_change:public"}
            or deltas.get("S") != 3 or deltas.get("TB") != 2 or deltas.get("decision", 0) <= 0
            or min(event_step, priority_step, revision_step) <= 0):
        return False

    player = state.players[target]
    initial_cards = [state.cards[oid] for oid in reversed(before.players[target].zones["library"][-2:])]
    index_by_ref = {card.ref: index for index, card in enumerate(initial_cards)}
    facts = state.turn_history.events[len(before.turn_history.events):]
    identities = [card.logical_object_id for card in initial_cards]
    if (len(facts) != 6 or [fact.kind for fact in facts] != [
        "player_lost_life", "player_gained_life", "card_arrived_graveyard", "card_arrived_graveyard",
        "card_milled_graveyard", "card_milled_graveyard",
    ] or [fact.object_incarnation for fact in facts[2:]] != identities * 2):
        return False
    templates = state.stack[-2:]
    if ({item.context.get("card") for item in templates} != set(index_by_ref)
            or {item.ref for item in templates} != {f"S{counters['S'] - 1}", f"S{counters['S']}"}
            or any(item.stack_id != engine._stable_runtime_id("stack", item.ref) for item in templates)):
        return False
    typed_history = state.turn_history.graveyard_type_history_version == 1
    example_facts = [sealed_public_characteristic_facts(current_zone_event_characteristics(engine, card))
                     for card in initial_cards]
    for item in templates:
        index = index_by_ref[item.context["card"]]
        if (any(item.context.get(key) != value for key, value in example_facts[index].items())
                or facts[index + 2].types != (tuple(example_facts[index]["types"]) if typed_history else ())):
            return False

    revealed = []
    for offset in range(1, extra + 1):
        batch = [state.cards[player.zones["library"].pop()] for _ in range(2)]
        state.timestamp_sequence += 1
        for card, example in zip(batch, initial_cards, strict=True):
            card.zone_change_counter += 1
            card.zone_timestamp = state.timestamp_sequence
            reset_card_after_zone_change(card, destination="graveyard", stack_to_battlefield=False)
            card.zone = "graveyard"
            card.known_to = list(example.known_to)
            card.revealed_to = list(example.revealed_to)
            player.zones["graveyard"].append(card.object_id)
            revealed.append(card.ref)
        state.turn_history.events.extend(facts[:2])
        characteristics = [sealed_public_characteristic_facts(current_zone_event_characteristics(engine, card))
                           for card in batch]
        state.turn_history.events.extend(replace(
            facts[index + 2], object_incarnation=card.logical_object_id,
            types=tuple(characteristics[index]["types"]) if typed_history else (),
        ) for index, card in enumerate(batch))
        state.turn_history.events.extend(replace(facts[index + 4], object_incarnation=card.logical_object_id)
                                         for index, card in enumerate(batch))
        state.stack.pop()
        for item in templates:
            index = index_by_ref[item.context["card"]]
            card = batch[index]
            ref = f"S{int(item.ref[1:]) + deltas['S'] * offset}"
            context = {**item.context, **characteristics[index], "card": card.ref, "card_object_identity": card.logical_object_id,
                       "card_zone_change_counter": card.zone_change_counter}
            state.stack.append(replace(item, ref=ref, stack_id=engine._stable_runtime_id("stack", ref), context=context))

    player.life -= outcome.loss * extra
    state.players[seat].life += outcome.gain * extra
    state.ref_counters = {key: value + deltas[key] * extra for key, value in counters.items()}
    state.ref_counters["decision"] -= 1
    state.priority_epoch += priority_step * extra - 1
    state.revision += revision_step * extra
    state.event_sequence += event_step * extra - 1
    if at_choice:
        # Reopen this trigger through native priority. Its choice continuation
        # must bind the new stack object and the latest revealed card.
        state.stack[-1].context.pop("currently_resolving", None)
    engine.permissions.invalidate_current()
    state.pending_decision = None
    settled = authoritative_state_hash(state)
    if engine._stabilize() or authoritative_state_hash(state) != settled:
        return False
    engine._log(seat, "card.mill", f"Milled {len(revealed)} cards in {extra} approved repeats.",
                {"player": target, "count": len(revealed), "objects": revealed, "repeats": extra},
                changed_players=[seat, target])
    priority = engine.turn_priority
    previous_holds = priority.window_holds
    priority.window_holds = holds
    try:
        priority.grant_stabilized_priority(seat)
        engine.pump()
    finally:
        priority.window_holds = previous_holds
    if at_choice:
        return mill_choice_boundary(state, seat)
    return state.priority_player == seat and state.pending_decision is not None and state.pending_decision.kind == "priority"

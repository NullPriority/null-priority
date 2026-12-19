from __future__ import annotations

"""Project the rules-state changes of a certified loop segment."""

from copy import copy
from dataclasses import replace
from typing import TYPE_CHECKING

from .characteristic_read_frames import CharacteristicReadHost
from .counter_placement import validate_counter_placement_commit
from .counter_state import CounterChange, apply_counter_changes, commit_counter_changes, plan_counter_changes
from .damage import DamageProposal, damage_proposal
from .engine import CommanderEngine
from .life_state import _LifeAdapter, validate_life_changes
from .loop_observer_closure import certify_loop_observers
from .loop_sba_closure import certify_loop_state_based_actions
from .loop_turn_fact_program import LoopTurnFactBindings
from .turn_history_model import TurnHistoryEvent
from .state_planner import apply_state_plan
from .zone_transitions import ZoneTransitionOwner

if TYPE_CHECKING:
    from .loop_resource_plan import NativeLoopResourcePlan
    from .loop_turn_fact_program import LoopTurnFactProgram
    from .model import CardInstance, GameState


def _adjust_one_counter(engine: CommanderEngine, card: CardInstance, delta: int) -> None:
    change = CounterChange(
        "permanent", card.object_id, "+1/+1", delta,
        expected_zone="battlefield", expected_logical_object_id=card.logical_object_id,
    )
    commit_counter_changes(engine, plan_counter_changes(engine, (change,)))


def project_compiled_loop_segment(
    host: CommanderEngine, resources: NativeLoopResourcePlan, history: LoopTurnFactProgram,
    *, moving_id: str, feeder_id: str,
) -> GameState:
    return _project_compiled_loop_segment(host, resources, history, moving_id=moving_id, feeder_id=feeder_id)[0]


def project_terminal_loop_span(
    host: CommanderEngine, resources: NativeLoopResourcePlan, history: LoopTurnFactProgram,
    *, moving_id: str, feeder_id: str,
) -> tuple[GameState, DamageProposal]:
    if not resources.native_lethal or not resources.nonlethal_repetitions:
        raise ValueError("A combined terminal span requires a nonlethal prefix.")
    state, proposal = _project_compiled_loop_segment(
        host, resources, history, moving_id=moving_id, feeder_id=feeder_id, capture_terminal=True,
    )
    assert proposal is not None
    return state, proposal


def _project_compiled_loop_segment(
    host: CommanderEngine, resources: NativeLoopResourcePlan, history: LoopTurnFactProgram,
    *, moving_id: str, feeder_id: str, capture_terminal: bool = False,
) -> tuple[GameState, DamageProposal | None]:
    """Return a detached checkpoint with the native physical and rules journal result.

    A lethal outcome is left for the native damage owner. No priority
    decisions or presentation receipts are minted here. Those
    must be issued separately by the actor before a compact command can own
    a durable mutation. The input game is never changed.
    """
    engine = CommanderEngine(host.card_db, host.state.transaction_snapshot(), host.semantics)
    state = engine.state
    moving = state.cards[moving_id]
    feeder = state.cards[feeder_id]
    if (
        resources.zones.departure.object_id != moving_id
        or resources.zones.departure.state_revision != state.revision
        or resources.zones.departure.event_sequence != state.event_sequence
        or resources.zones.departure.logical_object_id != moving.logical_object_id
        or resources.zones.return_to_battlefield.resolved_destination_controller != moving.owner
        or history.bindings.departing.rpartition("@")[0] != moving.object_id
        or history.witness[13].object_incarnation != feeder.logical_object_id
        or history.witness[-1].actor != moving.controller
        or state.turn_history is None or state.turn_history.turn_sequence != state.turn_sequence
    ):
        raise ValueError("The compiled loop bindings do not match the current physical sources and turn.")
    if len(resources.counter_placements.rows) != resources.repetitions or any(
        row.subject_id != feeder_id or row.counter_name != "+1/+1" or row.amount != 1
        for row in resources.counter_placements.rows
    ):
        raise ValueError("The compiled loop counter placements do not match their receiver.")
    validate_counter_placement_commit(engine, resources.counter_placements)
    validate_life_changes(engine, resources.sequence_of_life_losses)
    certify_loop_observers(engine, resources, moving, feeder)
    certify_loop_state_based_actions(engine, resources, moving, feeder)

    owner = ZoneTransitionOwner(engine)
    known_seats = list(engine.seats)
    facts = []
    terminal_proposal = None
    for index in range(resources.repetitions):
        terminal = resources.native_lethal and index + 1 == resources.repetitions
        if terminal and capture_terminal:
            terminal_proposal = _capture_terminal_damage(engine, resources, moving, feeder, facts, index)
        first_stack = engine._next_ref("S")
        engine._next_ref("S")  # Feeder activation.
        engine._next_ref("S")  # Undying trigger.
        engine._next_ref("TB")
        departing = moving.logical_object_id
        _adjust_one_counter(engine, moving, -1)

        owner.remove_from_zone(moving)
        owner.reset_zone_change(moving, "graveyard")
        moving.zone = "graveyard"
        state.players[moving.owner].zones["graveyard"].append(moving.object_id)
        graveyard = moving.logical_object_id

        owner.remove_from_zone(moving)
        owner.reset_zone_change(moving, "battlefield")
        moving.zone = "battlefield"
        owner._enter_battlefield(moving, controller=moving.owner, tapped=False, battle_protector=None)
        moving.known_to = list(known_seats)
        moving.revealed_to = list(known_seats)
        _adjust_one_counter(engine, moving, 1)

        occurrence = history.bind(LoopTurnFactBindings(
            engine._stable_runtime_id("stack", first_stack), resources.target,
            departing, graveyard, moving.logical_object_id,
        ))
        facts.extend(occurrence[:-2] if terminal else occurrence)

    apply_counter_changes(engine, resources.counter_placements.state_plan)
    if resources.nonlethal_repetitions:
        apply_state_plan(engine, resources.sequence_of_life_losses.transitions, _LifeAdapter(engine, resources.sequence_of_life_losses))
    state.turn_history.events.extend(facts)
    engine._assert_invariants()
    return state, terminal_proposal


def _capture_terminal_damage(
    engine: CommanderEngine, resources: NativeLoopResourcePlan, moving: CardInstance, feeder: CardInstance,
    facts: list[TurnHistoryEvent], completed: int,
) -> DamageProposal:
    state = engine.state
    assert state.turn_history is not None
    paid = copy(state)
    paid.cards = {
        **state.cards,
        moving.object_id: replace(moving, counters={}, keyword_counter_timestamps={}),
        feeder.object_id: replace(feeder, counters={**feeder.counters, "+1/+1": feeder.counters.get("+1/+1", 0) + completed}),
    }
    paid.players = {**state.players, resources.target: replace(state.players[resources.target], life=1)}
    paid.turn_history = replace(state.turn_history, events=[*state.turn_history.events, *facts])
    paid.revision += 2 * completed
    return damage_proposal(
        CharacteristicReadHost(engine, paid), proposal_id=f"loop-terminal-ping:{paid.revision}",
        actor=moving.controller, source_ref=moving.ref, target=resources.target,
        amount=1, combat=False, reason=moving.printed_name,
    )

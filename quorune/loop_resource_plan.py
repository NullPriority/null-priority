from __future__ import annotations

"""Native typed resource preparation for a compiled loop phase.

This planner does not authorize or commit a shortcut. Before a caller can use
it, the shortcut compiler must prove event and physical-instance closure.
"""

from dataclasses import dataclass, replace
from typing import Any

from .characteristic_read_frames import characteristic_read_frame
from .counter_placement import (
    CounterPlacementCommitPlan,
    CounterPlacementRequest,
    plan_prepared_counter_placement_commit,
    prepare_counter_placements,
)
from .damage import PreparedDamageBatch, damage_proposal, prepare_damage_batch
from .life_state import LifeChange, LifeStatePlan, plan_life_changes
from .loop_damage_event_closure import require_unmodified_noncombat_player_damage
from .loop_damage_result_closure import certify_unit_life_loss_range, potential_life_result_effects
from .loop_grant_closure import LoopUndyingGrant, certify_loop_undying_grant
from .loop_zone_closure import LoopZoneCycle, certify_loop_zone_cycle


@dataclass(frozen=True, slots=True)
class NativeLoopResourcePlan:
    """Evidence that native replacement/result owners accept the resource span."""

    target: str
    repetitions: int
    native_lethal: bool
    damage: PreparedDamageBatch
    undying: LoopUndyingGrant
    zones: LoopZoneCycle
    counter_placements: CounterPlacementCommitPlan
    sequence_of_life_losses: LifeStatePlan

    @property
    def nonlethal_repetitions(self) -> int:
        return self.repetitions - int(self.native_lethal)


def prepare_nonlethal_resources(
    host: Any, *, seat: str, target: str, ballista_object: str, feeder_object: str, repetitions: int,
) -> NativeLoopResourcePlan:
    return _prepare_loop_resources(
        host, seat=seat, target=target, ballista_object=ballista_object, feeder_object=feeder_object,
        repetitions=repetitions, native_lethal=False,
    )


def prepare_native_lethal_resources(
    host: Any, *, seat: str, target: str, ballista_object: str, feeder_object: str,
) -> NativeLoopResourcePlan:
    return _prepare_loop_resources(
        host, seat=seat, target=target, ballista_object=ballista_object, feeder_object=feeder_object,
        repetitions=1, native_lethal=True,
    )


def prepare_terminal_span_resources(
    host: Any, *, seat: str, target: str, ballista_object: str, feeder_object: str, repetitions: int,
) -> NativeLoopResourcePlan:
    return _prepare_loop_resources(
        host, seat=seat, target=target, ballista_object=ballista_object, feeder_object=feeder_object,
        repetitions=repetitions, native_lethal=True,
    )


def _prepare_loop_resources(
    host: Any, *, seat: str, target: str, ballista_object: str,
    feeder_object: str, repetitions: int, native_lethal: bool,
) -> NativeLoopResourcePlan:
    """Prepare the physical span, keeping any lethal damage under native ownership."""
    state = host.state
    if (type(repetitions) is not int or repetitions < 1 or seat == target
            or seat not in state.active_seats() or target not in state.active_seats()):
        raise ValueError("A native loop span requires living, distinct participants and a positive count.")
    life_before = state.players[target].life
    if native_lethal:
        if repetitions != life_before:
            raise ValueError("A compiled lethal span must end at exactly the native lethal hit.")
    elif repetitions >= life_before:
        raise ValueError("This resource planner does not include a lethal boundary.")
    ballista = state.cards.get(ballista_object)
    feeder = state.cards.get(feeder_object)
    if any(card is None or card.zone != "battlefield" or card.controller != seat or card.phased_out
           for card in (ballista, feeder)):
        raise ValueError("The loop source and counter recipient must still be controlled permanents.")

    prefix = f"loop-prepare:{state.revision}:{state.event_sequence}"
    with characteristic_read_frame(host):
        undying = certify_loop_undying_grant(host, ballista)
        zones = certify_loop_zone_cycle(host, ballista, undying)
        require_unmodified_noncombat_player_damage(host, target)
        original = damage_proposal(
            host, proposal_id=f"{prefix}:damage:0", actor=seat, source_ref=ballista.ref,
            target=target, amount=1, combat=False, reason="Agreed loop shortcut",
        )
        damage = prepare_damage_batch(host, (original,))
        nonlethal = repetitions - int(native_lethal)
        if nonlethal:
            certify_unit_life_loss_range(
                damage, target=target, life_before=life_before, repetitions=nonlethal,
                additional_effects=potential_life_result_effects(host, target),
            )
        request = CounterPlacementRequest("permanent", feeder.object_id, "+1/+1", 1, seat, feeder.ref)
        counter_events = prepare_counter_placements(
            host, (request,) * repetitions,
            event_ids=tuple(f"{prefix}:counter:{index}" for index in range(repetitions)),
        )
        counter_plan = plan_prepared_counter_placement_commit(host, counter_events)

    if counter_events.journal or len(counter_plan.rows) != repetitions or any(
        row.subject_id != feeder.object_id or row.counter_name != "+1/+1" or row.amount != 1 for row in counter_plan.rows
    ):
        raise ValueError("Native counters no longer give the approved fixed placement.")
    # Preserve the individual native life-history building blocks rather than
    # replacing the approved loss sequence with one unexplained subtraction.
    life = plan_life_changes(host, (LifeChange(target, -1),) * nonlethal)
    return NativeLoopResourcePlan(target, repetitions, native_lethal, damage, undying, zones, counter_plan, life)

"""Versioned command payloads for compact observed priority cycles."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from .card_programs.binding import deck_component_binding_snapshot
from .characteristic_read_frames import pinned_engine_program_reads
from .loop_shortcut import (
    _MAX_PLAN_REPEATS, _ObservedReplay, _ObservedStep, _Proposal, _RollbackBoundary, _replay_observed_priority_cycle,
)
from .loop_trigger_order import PublicTriggerBatchOrder
from .record_checkpoint import authoritative_state_hash


if TYPE_CHECKING:
    from .model import GameState
    from .session import CommanderSession
    from .turn_priority_model import PriorityWindowHolds


def apply_observed_projection(
    session: CommanderSession,
    native_repeat: Callable[[], _ObservedReplay | None],
    project_middle: Callable[[GameState], bool],
    *,
    pin_deck_bindings: bool = False,
    first_repeat: Callable[[_RollbackBoundary], _ObservedReplay | None] | None = None,
    close_on_projection: bool = False,
) -> bool:
    """Commit a witnessed projection, also verifying its tail unless it is closed."""
    initial = _RollbackBoundary.capture(session)
    accepted = False
    binding_scope = deck_component_binding_snapshot() if pin_deck_bindings else nullcontext()
    try:
        with pinned_engine_program_reads(session.engine), binding_scope:
            first = native_repeat() if first_repeat is None else first_repeat(initial)
            if first is None or first.interrupted or not project_middle(initial.state):
                return False
            if close_on_projection:
                accepted = True
                return True
            last = native_repeat()
            accepted = last is not None and not last.interrupted
            return accepted
    except ValueError:
        return False
    finally:
        if not accepted:
            initial.restore(session)


def apply_observed_priority_projection(
    session: CommanderSession, steps: tuple[_ObservedStep, ...], holds: Mapping[str, PriorityWindowHolds],
    project_middle: Callable[[GameState], bool], *, consented: Collection[str] | Callable[[], Collection[str]],
    verify: Callable[[GameState, GameState], bool], pin_deck_bindings: bool = False,
    prepared_witness=None, close_on_projection: bool = False, **replay_options: Any,
) -> bool:
    """Run both native witnesses, lending the first checkpoint for closed repeats."""
    def replay(boundary=None):
        seats = consented() if callable(consented) else consented
        return _replay_observed_priority_cycle(
            session, steps, holds, consented=frozenset(seats), verify=verify,
            _outer_boundary=boundary, **replay_options,
        )

    def begin(boundary):
        if (prepared_witness is not None and prepared_witness.matches(session)
                and verify(boundary.state, prepared_witness.reference.state)):
            prepared_witness.install(session)
            return _ObservedReplay(boundary, False)
        return replay(boundary)

    # Knowledge-changing or intervention replays have their own interruption
    # lifecycle. Keep that boundary independent of an outer projection.
    first_repeat = None if any(replay_options.get(name) is not None for name in (
        "known_top_turn", "draw_outcome", "mill_outcome", "at_window",
    )) else begin
    return apply_observed_projection(
        session, replay, project_middle, pin_deck_bindings=pin_deck_bindings, first_repeat=first_repeat,
        close_on_projection=close_on_projection,
    )


def prepare_first_priority_witness(session, reference, steps, verify, **replay_options):
    """Keep an executed witness when recognition and compaction use the same route."""
    from .loop_native_forecast import ObservedRepeatWitness, catalog_checkpoint_identity

    catalog = catalog_checkpoint_identity(reference.card_db)
    anchor = authoritative_state_hash(reference.state)
    command_prefix = len(session.commands)
    reference.commands = list(session.commands)
    reference.decisions = list(session.decisions)
    reference.plans = deepcopy(session.plans)
    reference.cursors = dict(session.cursors)
    options = {"batch_pass_rounds": True, "batch_announcements": False, "approved_interval": True, **replay_options}
    replay = _replay_observed_priority_cycle(
        reference, steps, {}, consented=frozenset(reference.state.active_seats()), verify=verify,
        allow_candidate_growth=True, before_hash=anchor, **options,
    )
    if replay is None or replay.interrupted or len(reference.commands) <= command_prefix:
        return None
    return ObservedRepeatWitness.capture(session, anchor, catalog, reference)



def commit_observed_projection(
    session: CommanderSession, proposal: _Proposal, record: ObservedLoopRecord,
    apply: Callable[[], bool],
) -> bool:
    """Replace only this authorized span's native commands after it succeeds."""
    from .loop_replay_command import replace_with_compact_row

    start = len(session.commands)
    if not apply():
        return False
    replace_with_compact_row(
        session, start, session.commands[start:], payload=record.encode(),
        targets=[], after_hash=authoritative_state_hash(session.state),
    )
    proposal.completed_repeats = record.prior_repeats + record.repeats
    return True


@dataclass(frozen=True, slots=True)
class ObservedLoopRecord:
    proposal_id: str
    proposer: str
    object_id: str
    steps: tuple[_ObservedStep, ...]
    total: int
    ballots: tuple[tuple[str, int], ...]
    version: int = 8
    trigger_witness: tuple[tuple[str, str], ...] = ()
    committed_repeats: int | None = None
    prior_repeats: int = 0

    @property
    def repeats(self) -> int:
        return (self.committed_repeats if self.committed_repeats is not None
                else min(count for _, count in self.ballots) - self.prior_repeats)

    def encode(self) -> dict[str, Any]:
        return {
            "version": self.version, "proposal_id": self.proposal_id, "proposer": self.proposer, "object_id": self.object_id,
            "steps": [
                {"seat": step.seat, "action_id": step.action_id, "offer": deepcopy(step.offer),
                 "choices": deepcopy(step.choices), "kind": step.kind,
                 "trigger_order": [list(identity) for identity in step.trigger_order],
                 **({"combat_step": step.combat_step} if self.version == 10 else {}),
                 **({"batch_order": _encode_batch_order(step.batch_order)} if self.version == 11 else {}),
                 **({"automatic_passes_after": list(step.automatic_passes_after)} if self.version in {30, 31, 32} else {}),
                 **({"turn_clock": list(step.turn_clock), "automatic": step.automatic} if self.version == 22 else {})}
                for step in self.steps
            ],
            **({"trigger_witness": [list(entry) for entry in self.trigger_witness]} if self.version in {9, 16} else {}),
            **({"committed_repeats": self.committed_repeats} if self.committed_repeats is not None else {}),
            **({"prior_repeats": self.prior_repeats} if self.prior_repeats else {}),
            "total": self.total,
            "ballots": [{"seat": seat, "pass_repeats": count} for seat, count in self.ballots],
        }

    @classmethod
    def decode(cls, value: Any) -> ObservedLoopRecord:
        if not isinstance(value, dict) or type(value.get("version")) is not int or value["version"] not in {8, 9, 10, 11, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32}:
            raise ValueError("Malformed compact observed loop")
        version = value["version"]
        fields = {"version", "proposal_id", "proposer", "object_id", "steps", "total", "ballots"}
        if version in {9, 16}:
            fields.add("trigger_witness")
        if version in {11, 16} and "committed_repeats" in value:
            fields.add("committed_repeats")
        if version in {11, 16, 22} and "prior_repeats" in value:
            fields.add("prior_repeats")
        if (set(value) != fields
                or any(type(value[key]) is not str or not value[key] for key in ("proposal_id", "proposer", "object_id"))
                or type(value["total"]) is not int or not 2 <= value["total"] <= _MAX_PLAN_REPEATS
                or not isinstance(value["ballots"], list) or not value["ballots"]
                or not isinstance(value["steps"], list) or not 1 <= len(value["steps"]) <= 64):
            raise ValueError("Malformed compact observed loop")
        witness = value.get("trigger_witness", [])
        if (version in {9, 16} and (not isinstance(witness, list) or len(witness) != 2
                or any(not isinstance(entry, list) or len(entry) != 2
                       or any(type(part) is not str or not part for part in entry) for entry in witness))):
            raise ValueError("Malformed compact trigger witness")
        ballots = []
        for row in value["ballots"]:
            if (not isinstance(row, dict) or set(row) != {"seat", "pass_repeats"} or type(row["seat"]) is not str
                    or not row["seat"] or type(row["pass_repeats"]) is not int
                    or not 2 <= row["pass_repeats"] <= value["total"]):
                raise ValueError("Malformed compact observed ballot")
            ballots.append((row["seat"], row["pass_repeats"]))
        committed = value.get("committed_repeats")
        prior = value.get("prior_repeats", 0)
        minimum = min(count for _, count in ballots)
        if "prior_repeats" in value and (type(prior) is not int or not 1 <= prior <= minimum - 3):
            raise ValueError("Malformed prior loop repeat count")
        if "committed_repeats" in value and (type(committed) is not int or not 3 <= committed < minimum - prior):
            raise ValueError("Malformed committed loop prefix")
        steps = []
        actions = {"priority": {"activate", "pass"}, "trigger.order": {"order"}, "semantic.choice": {"choose"}}
        step_fields = {"seat", "action_id", "offer", "choices", "kind", "trigger_order"}
        if version in {9, 24}:
            actions["semantic.target"] = {"choose"}
        if version in {14, 15}:
            actions = {"priority": {"activate", "pass"}, "semantic.target": {"choose"}}
        if version in {16, 20, 21}:
            actions = {"priority": {"pass"}, "semantic.target": {"choose"}, "semantic.choice": {"choose"}}
        if version in {26, 27, 28, 29, 30, 31}:
            actions = {"priority": {"activate", "pass"}}
        if version == 25:
            actions = {"priority": {"activate", "cast", "pass"}}
        if version in {18, 22}:
            actions = {"priority": {"activate", "cast", "pass"}, "semantic.target": {"choose"}}
        if version == 22:
            actions.update({"trigger.order": {"order"}, "semantic.choice": {"choose"}})
            step_fields.update(("turn_clock", "automatic"))
        if version in {17, 19}:
            actions = {"priority": {"activate", "pass"}, "semantic.choice": {"choose"}}
        if version == 10:
            actions = {"priority": {"activate", "pass"}, "combat.attackers": {"attack"}, "semantic.choice": {"choose"}}
            step_fields.add("combat_step")
        if version == 11:
            actions["priority"] = {"pass"}
            step_fields.add("batch_order")
        if version in {30, 31, 32}:
            step_fields.add("automatic_passes_after")
        for row in value["steps"]:
            if (not isinstance(row, dict) or set(row) != step_fields
                    or any(type(row[key]) is not str or not row[key] for key in ("seat", "action_id", "kind"))
                    or not isinstance(row["offer"], dict) or not isinstance(row["choices"], dict)
                    or row["offer"].get("id") != row["action_id"] or type(row["offer"].get("action")) is not str
                    or row["offer"]["action"] not in actions.get(row["kind"], ())
                    or not isinstance(row["trigger_order"], list)
                    or any(not isinstance(identity, list) or len(identity) != 3
                           or any(type(part) is not str or not part for part in identity)
                           for identity in row["trigger_order"])):
                raise ValueError("Malformed compact observed step")
            order = tuple(tuple(identity) for identity in row["trigger_order"])
            if (bool(order) != (row["kind"] == "trigger.order" and version != 11) or len(set(order)) != len(order)):
                raise ValueError("Malformed compact observed trigger order")
            combat_step = row.get("combat_step")
            if version == 10 and combat_step not in (
                "beginning_combat", "declare_attackers", "declare_blockers", "combat_damage", "end_combat",
            ):
                raise ValueError("Malformed compact combat step")
            batch = _decode_batch_order(row.get("batch_order"))
            if version == 11 and (row["kind"] == "trigger.order") != (batch is not None):
                raise ValueError("Malformed compact mill order")
            clock = row.get("turn_clock")
            automatic = row.get("automatic", False)
            automatic_after = row.get("automatic_passes_after", [])
            if version in {30, 31, 32} and (
                not isinstance(automatic_after, list)
                or any(type(seat) is not str or seat == row["seat"] or seat not in {value["proposer"], *(name for name, _ in ballots)}
                       for seat in automatic_after)
                or len(automatic_after) != len(set(automatic_after))
                or (automatic_after and (row["action_id"], row["choices"]) != ("pass", {}))
            ):
                raise ValueError("Malformed observed automatic pass round")
            if version == 22 and (
                type(automatic) is not bool or not isinstance(clock, list) or len(clock) != 3
                or type(clock[0]) is not int or clock[0] not in (0, 1)
                or any(type(value) is not str or not value for value in clock[1:])
                or (automatic and (row["kind"], row["action_id"], row["choices"]) != ("priority", "pass", {}))
            ):
                raise ValueError("Malformed observed turn clock")
            steps.append(_ObservedStep(
                row["seat"], row["action_id"], row["offer"], row["choices"], row["kind"], order, combat_step, batch,
                tuple(clock) if clock is not None else None, automatic, tuple(automatic_after),
            ))
        return cls(value["proposal_id"], value["proposer"], value["object_id"], tuple(steps), value["total"], tuple(ballots),
                   version, tuple(tuple(entry) for entry in witness), committed, prior)


def _encode_batch_order(batch: PublicTriggerBatchOrder | None) -> dict[str, Any] | None:
    if batch is None:
        return None
    return {"offered": [list(identity) for identity in batch.offered], "positions": list(batch.positions)}


def _decode_batch_order(value: Any) -> PublicTriggerBatchOrder | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"offered", "positions"}:
        raise ValueError("Malformed public trigger permutation")
    offered, positions = value["offered"], value["positions"]
    if (not isinstance(offered, list) or len(offered) != 2 or offered[0] != offered[1]
            or not isinstance(offered[0], list) or len(offered[0]) != 3
            or any(type(part) is not str or not part for part in offered[0])
            or not isinstance(positions, list) or any(type(index) is not int for index in positions)
            or sorted(positions) != [0, 1]):
        raise ValueError("Malformed public trigger permutation")
    return PublicTriggerBatchOrder(tuple(tuple(identity) for identity in offered), tuple(positions))

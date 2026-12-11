"""Prepare a verified public compact prefix while the table reviews a shortcut."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .loop_execution import execute_loop_prefix
from .loop_native_forecast import NativeForecastBoundary, catalog_checkpoint_identity, install_forecast_state
from .loop_replay_command import LOOP_RECORD_ACTION
from .loop_shortcut import LoopShortcut, _BlinkCycle, _CounterTokenCycle, _DeferredDamageCycle, _LifeCycle, _Proposal
from .record_checkpoint import authoritative_state_hash
from .rules.evidence import _capability_validation_snapshot

if TYPE_CHECKING:
    from .session import CommanderSession


def planned_interval(proposal):
    """Only prepare a public, unchanged prefix with a currently possible ballot."""
    if (proposal.stage != "consent" or not proposal.interval_requested
            or proposal.interval_voters != set(proposal.responses) or proposal.library_interventions
            or proposal.repeat_count is None or not proposal.opponents
            or not isinstance(proposal.pattern, (_DeferredDamageCycle, _BlinkCycle, _CounterTokenCycle, _LifeCycle))):
        return None
    votes = {seat: proposal.responses.get(seat, proposal.repeat_count) for seat in proposal.opponents}
    if min(votes.values()) < 3:
        return None
    return replace(
        proposal, stage="executing", responses=votes, interval_voters=set(proposal.opponents),
        wants_hold=set(), hold_steps={}, library_interventions={},
    )


@dataclass(frozen=True, slots=True)
class CompactLoopPreparation:
    boundary: NativeForecastBoundary
    proposal: _Proposal
    catalog_files: tuple
    result: CommanderSession
    initial_plans: dict

    @classmethod
    @_capability_validation_snapshot()
    def prepare(cls, detached, proposal):
        catalog = catalog_checkpoint_identity(detached.card_db)
        boundary = NativeForecastBoundary.capture(detached, proposal)
        plans = deepcopy(detached.plans)
        candidate = replace(proposal)
        execute_loop_prefix(LoopShortcut(), detached, candidate, {}, compact_only=True)
        commands = detached.commands[boundary.command_length:]
        if (candidate.stage != "finished" or candidate.reason or detached.state.game_over
                or candidate.completed_repeats != min(proposal.responses.values())
                or len(commands) != 1 or commands[0]["action"] != LOOP_RECORD_ACTION
                or commands[0]["before_state_hash"] != boundary.state_hash
                or commands[0]["after_state_hash"] != authoritative_state_hash(detached.state)
                or catalog_checkpoint_identity(detached.card_db) != catalog):
            return None
        return cls(boundary, proposal, catalog, detached, plans)

    def install(self, session, proposal):
        planned, result, boundary = self.proposal, self.result, self.boundary
        if (proposal.id != planned.id or proposal.stage != "executing"
                or proposal.pattern != planned.pattern or proposal.repeat_count != planned.repeat_count
                or proposal.responses != planned.responses or proposal.opponents != planned.opponents
                or not proposal.interval_requested or proposal.interval_voters != set(proposal.opponents)
                or proposal.completed_repeats or proposal.library_interventions or proposal.reason
                or proposal.revision != session.state.revision
                or proposal.boundary != planned.boundary
                or session.record_status not in {"created", "in_progress"}
                or session.plans != self.initial_plans
                or catalog_checkpoint_identity(session.card_db) != self.catalog_files
                or NativeForecastBoundary.capture(session, proposal) != boundary):
            return False
        install_forecast_state(
            session, result.state, deepcopy(result.commands[boundary.command_length:]),
            deepcopy(result.decisions[boundary.decision_length:]), result.plans,
        )
        session.record_status = result.record_status
        session.pause_reason = deepcopy(result.pause_reason)
        proposal.completed_repeats = min(proposal.responses.values())
        return True

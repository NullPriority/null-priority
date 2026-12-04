"""Capture the immutable location of a live, pilot-authorized decision."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .session import CommanderSession


class DecisionBookmarkDenied(PermissionError):
    """The authenticated seat has no live decision authority."""


class DecisionBookmarkConflict(ValueError):
    """The requested game or decision moved past this bookmark boundary."""


@dataclass(frozen=True, slots=True)
class DecisionBookmarkRequest:
    seat: str
    decision_id: str
    revision: int


@dataclass(frozen=True, slots=True)
class DecisionBookmarkBoundary:
    game_id: str
    seat: str
    decision_id: str
    state_revision: int
    command_count: int
    event_sequence: int


def capture_decision_bookmark(
    session: CommanderSession, request: DecisionBookmarkRequest,
) -> DecisionBookmarkBoundary:
    state = session.state
    player = state.players.get(request.seat)
    if player is None or not player.in_game:
        raise DecisionBookmarkDenied("Only an active seated player can bookmark a decision.")
    if state.game_over or session.record_status not in {"created", "in_progress"}:
        raise DecisionBookmarkConflict("This game has no active decision to bookmark.")
    decision = state.pending_decision
    grant = session.engine.permissions.capability_for(f"pilot:{request.seat}")
    if decision is None or grant is None or grant.role != "pilot":
        raise DecisionBookmarkDenied("You do not have an active decision to bookmark.")
    if decision.decision_id != request.decision_id or state.revision != request.revision:
        raise DecisionBookmarkConflict("The current decision changed. Check the table and try again.")
    return DecisionBookmarkBoundary(
        state.game_id, request.seat, decision.decision_id, state.revision,
        len(session.commands), state.event_sequence,
    )

"""Measure a pilot's server-ready command window without modifying game state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from .session import CommanderSession


ResponseTimeOrigin = Literal["decision", "resumed", "recovered"]

# The record's normalized verb is used only to select a fixed display category.
# No raw action ID, choice, card reference, or decision token leaves the actor.
_ACTIONS = frozenset({
    "activate", "assign_damage", "attack", "block", "bottom", "cast", "choose",
    "concede", "keep", "mulligan", "order", "pass", "play_land", "resolve",
})


@dataclass(frozen=True, slots=True)
class GameResponseTime:
    game_id: str
    seat: str
    command_sequence: int
    state_revision: int
    turn_sequence: int
    action: str
    elapsed_ms: int
    origin: ResponseTimeOrigin


@dataclass(frozen=True, slots=True)
class _ReadyWindow:
    decision_id: str
    turn_sequence: int
    actor: str | None
    ready_at_ns: int
    origin: ResponseTimeOrigin


@dataclass(frozen=True, slots=True)
class ReceivedResponse:
    window: _ReadyWindow
    principal: str
    command_count: int
    received_at_ns: int


class GameResponseWindowClock:
    """Keep the current process's uninterrupted, actionable windows in memory."""

    def __init__(self, now: Callable[[], int]) -> None:
        self.now = now
        self._windows: dict[str, _ReadyWindow] = {}

    def clear(self) -> None:
        self._windows.clear()

    def refresh(
        self, session: CommanderSession, *, active: bool, origin: ResponseTimeOrigin,
    ) -> None:
        decision = session.state.pending_decision
        if not active or decision is None:
            self.clear()
            return
        turn = session.state.turn_sequence
        now = self.now()
        windows: dict[str, _ReadyWindow] = {}
        for capability in session.engine.permissions.pending_capabilities():
            principal = capability.principal
            if (capability.role != "pilot" or not principal.startswith("pilot:")
                    or not capability.allowed_actions or principal in windows):
                continue
            previous = self._windows.get(principal)
            if previous and (previous.decision_id, previous.turn_sequence, previous.actor) == (
                decision.decision_id, turn, capability.actor,
            ):
                windows[principal] = previous
            else:
                windows[principal] = _ReadyWindow(decision.decision_id, turn, capability.actor, now, origin)
        self._windows = windows

    def receive(
        self, principal: str, decision_id: str, received_at_ns: int, command_count: int,
    ) -> ReceivedResponse | None:
        window = self._windows.get(principal)
        if window is None or window.decision_id != decision_id or received_at_ns < window.ready_at_ns:
            return None
        return ReceivedResponse(window, principal, command_count, received_at_ns)

    def accepted(
        self, session: CommanderSession, received: ReceivedResponse, state_revision: int,
    ) -> GameResponseTime | None:
        if len(session.commands) != received.command_count + 1:
            return None
        command = session.commands[-1]
        if (
            command.get("sequence") != len(session.commands)
            or command.get("execution") != "external_decision"
            or command.get("principal") != received.principal
            or command.get("decision_id") != received.window.decision_id
            or command.get("actor") != received.window.actor
        ):
            return None
        action = command["action"]
        return GameResponseTime(
            session.state.game_id, received.principal.removeprefix("pilot:"), len(session.commands),
            state_revision, received.window.turn_sequence, action if action in _ACTIONS else "other",
            (received.received_at_ns - received.window.ready_at_ns) // 1_000_000, received.window.origin,
        )

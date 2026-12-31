from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import time
from typing import TYPE_CHECKING, Any, Callable, Literal, Mapping, Protocol

if TYPE_CHECKING:
    from .decision_bookmark_boundary import DecisionBookmarkRequest
    from .loop_compact_preparation import CompactLoopPreparation
    from .loop_consent import PassRequest
    from .loop_native_forecast import NativeLoopForecast
    from .loop_shortcut import LoopIntervention, LoopShortcut, _Proposal
    from .priority_hold_sync import PriorityPolicyEdit
    from .service import CommandEnvelope, GameService
    from .session import CommanderSession
    from .turn_priority_model import PriorityWindowHolds


class PreparedLoopSource(Protocol):
    def preferred_targets(
        self, session: CommanderSession, view: Mapping[str, Any]
    ) -> tuple[str, ...]: ...

    def forecast_for(
        self,
        session: CommanderSession,
        proposal: _Proposal,
        holds: Mapping[str, PriorityWindowHolds],
    ) -> NativeLoopForecast | None: ...


class GameActorClosed(RuntimeError):
    pass


class GameActorUnavailable(RuntimeError):
    """Raised after an actor can no longer promise durable acknowledgements."""


class GameLifecycleConflict(ValueError):
    """Raised when an administrative lifecycle transition is not allowed."""


GamePauseKind = Literal["administrative_stop", "codex_call_budget"]
_CODEX_PILOT_PAUSE_KIND = "codex_pilot"
BROWSER_RESUMABLE_PAUSE_KINDS = frozenset({
    "administrative_stop",
    "codex_call_budget",
    _CODEX_PILOT_PAUSE_KIND,
})


class GamePersistence(Protocol):
    def save(self, service: GameService) -> Mapping[str, float] | None: ...


@dataclass(frozen=True, slots=True)
class GameTurnBoundary:
    game_id: str
    state_revision: int
    turn_sequence: int
    active_player: str | None
    status: str
    committed: bool


@dataclass(frozen=True, slots=True)
class _LoopDiscovery:
    boundary: tuple[int, int, str | None]
    shortcut: LoopShortcut
    holds: Mapping[str, PriorityWindowHolds]
    task: asyncio.Task[None]


@dataclass(frozen=True, slots=True)
class _LoopPreparation:
    proposal: _Proposal
    task: asyncio.Task[CompactLoopPreparation | None]


@dataclass(frozen=True, slots=True)
class PilotPriorityWindow:
    """Ephemeral admission guard. Never serialized into a projection or command."""

    seat: str
    revision: int
    events: int
    policy_epoch: object
    loop_version: int


@dataclass(slots=True)
class _ActorMessage:
    kind: Literal[
        "observe",
        "consult",
        "take_consultations",
        "pilot_decision_is_current",
        "spectator_delay_capture",
        "public_events",
        "artwork_subject",
        "hand_display",
        "loop_shortcut",
        "cache_loop_forecast",
        "execute_loop_shortcut",
        "decision_bookmark",
        "priority_holds",
        "drop_cursor",
        "command",
        "poll",
        "inspect",
        "pause",
        "resume",
        "abort",
        "stop",
    ]
    future: asyncio.Future[Any]
    principal: str | None = None
    full: bool = False
    cursor_key: str | None = None
    include_lifecycle: bool = False
    include_token_art: bool = False
    include_print_faces: bool = False
    include_pilot_priority: bool = False
    envelope: CommandEnvelope | None = None
    reason: str | None = None
    pause_kind: GamePauseKind = "administrative_stop"
    codex_pause_boundary: tuple[str, int, str | None] | None = None
    pilot_decision_boundary: tuple[int, str, str, str] | None = None
    after_event: int = 0
    limit: int = 100
    newest: bool = False
    before: int | None = None
    artwork_ref: str = ""
    artwork_face: int = 0
    consultation: str = field(default="", repr=False)
    display_seat: str = ""
    pass_request: PassRequest | None = None
    loop_response: Mapping[str, Any] | None = None
    loop_intervention: LoopIntervention | None = None
    loop_forecast: NativeLoopForecast | None = None
    loop_discovery: _LoopDiscovery | None = None
    bookmark_request: DecisionBookmarkRequest | None = None
    holds: PriorityWindowHolds | None = None
    priority_owner: str | None = None
    priority_edit: PriorityPolicyEdit | None = None
    save_priority_holds: Callable[[PriorityWindowHolds], None] | None = None
    restore_priority_holds: Callable[[], PriorityWindowHolds | None] | None = None
    enqueued_at: float = field(default_factory=time.perf_counter)
    response_received_ns: int | None = None
    response_guest_id: str | None = None
    response_tab_id: str | None = None
    browser_timing: tuple[bool, int, int | None] | None = None
    request_intake_ms: int | None = None
    admit: Callable[[], object] | None = None

from __future__ import annotations

"""Immutable transition values for the turn/priority decision state machine."""

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Literal, Mapping, Protocol, Sequence

from .turn_skip_model import TurnBoundary
from quorune.native_rules import translated_wire as _generated_decode


if TYPE_CHECKING:
    from .model import GameState


PRIORITY_CONCESSION_STABILIZATION_VERSION_FIELD = "priority_concession_stabilization_version"
PRIORITY_CONCESSION_RESUME_FIELD = "priority_concession_resume_from"
ELIMINATION_EVENT_VERSION_FIELD = "elimination_event_publication_version"
POST_RESOLUTION_PRIORITY_VERSION_FIELD = "post_resolution_priority_version"
POST_RESOLUTION_PRIORITY_SEAT_FIELD = "post_resolution_priority_seat"
PRIORITY_WINDOW_HOLDS_FIELD = "priority_window_holds"
PRIORITY_STOP_IDS = (
    "upkeep", "draw", "precombat_main", "combat", "beginning_combat",
    "declare_attackers", "declare_blockers", "first_strike_damage",
    "combat_damage", "end_combat", "postcombat_main", "end_step", "before_my_turn", "cleanup",
)
TURN_CONTROL_LIFETIME_VERSION_FIELD = "turn_control_lifetime_version"
FIXED_NEXT_TURN_CONTROL_MECHANIC = "fixed-control-target-players-next-turn"
FIXED_NEXT_TURN_CONTROL_CAPABILITY = "turn.control.target_players_next_turn"
NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD = "next_turn_control_lifetime_version"


def read_turn_control_lifetime_version(
    fields: Mapping[str, Any], field: str = TURN_CONTROL_LIFETIME_VERSION_FIELD,
) -> int | None:
    """Version one retains the grant until the next actual turn begins."""
    if field not in fields:
        return None
    version = fields[field]
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported turn-control lifetime version")
    return version


def read_priority_concession_stabilization_version(value: Mapping[str, Any]) -> int | None:
    if PRIORITY_CONCESSION_STABILIZATION_VERSION_FIELD not in value:
        return None
    version = value[PRIORITY_CONCESSION_STABILIZATION_VERSION_FIELD]
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported priority concession stabilization version")
    return version


def read_elimination_event_version(value: Mapping[str, Any]) -> int | None:
    if ELIMINATION_EVENT_VERSION_FIELD not in value:
        return None
    version = value[ELIMINATION_EVENT_VERSION_FIELD]
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported elimination event publication version")
    return version


def read_priority_concession_resume(value: Mapping[str, Any]) -> str | None:
    if PRIORITY_CONCESSION_RESUME_FIELD not in value:
        return None
    anchor = value[PRIORITY_CONCESSION_RESUME_FIELD]
    players = value.get("players")
    if (
        read_priority_concession_stabilization_version(value) != 1
        or type(anchor) is not str or anchor not in value.get("turn_order", ())
        or not isinstance(players, Mapping) or not isinstance(players.get(anchor), Mapping)
        or players[anchor].get("in_game") is not False
    ):
        raise ValueError("Concession priority resumption requires the recorded departed seat")
    return anchor


def read_post_resolution_priority_version(value: Mapping[str, Any]) -> int | None:
    if POST_RESOLUTION_PRIORITY_VERSION_FIELD not in value:
        return None
    version = value[POST_RESOLUTION_PRIORITY_VERSION_FIELD]
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported post-resolution priority version")
    return version


def read_post_resolution_priority_seat(value: Mapping[str, Any]) -> str | None:
    if POST_RESOLUTION_PRIORITY_SEAT_FIELD not in value:
        return None
    seat = value[POST_RESOLUTION_PRIORITY_SEAT_FIELD]
    if (
        read_post_resolution_priority_version(value) != 1
        or type(seat) is not str or seat not in value.get("turn_order", ())
    ):
        raise ValueError("Post-resolution priority requires a known physical seat")
    return seat


def apnap_participants(
    turn_order: Sequence[str], participants: Sequence[str], turn_anchor: str | None,
) -> tuple[str, ...]:
    """Rotate physical seats before omitting departed decision participants."""
    seats = tuple(turn_order)
    live = tuple(participants)
    if (not seats or any(type(seat) is not str or not seat for seat in seats)
            or len(seats) != len(set(seats))
            or any(type(seat) is not str or seat not in seats for seat in live)
            or live != tuple(seat for seat in seats if seat in live)):
        raise ValueError('APNAP participants require unique known seats in turn order')
    if turn_anchor is not None and (type(turn_anchor) is not str or turn_anchor not in seats):
        raise ValueError('APNAP turn anchor must identify a known physical seat')
    if not live:
        return ()
    start = seats.index(turn_anchor) if turn_anchor is not None else 0
    return tuple(seat for seat in (*seats[start:], *seats[:start]) if seat in live)


YieldInvalidationReason = Literal[
    "none",
    "phase",
    "draw",
    "action_change",
    "stack",
    "public_change",
]


def upcoming_turn_player(state: GameState) -> str | None:
    """Read the currently scheduled next player without consuming turns or skips."""
    skips = {
        grant.player: grant.spec.count for grant in state.scheduled_turn_skips
        if grant.applies(grant.player, TurnBoundary.TURN, state.turn_sequence)
    }
    for entry in state.extra_turns:
        if not state.players[entry.player].in_game:
            continue
        if entry.skip_steps:
            return None
        if not skips.get(entry.player):
            return entry.player
        skips[entry.player] -= 1

    order = tuple(state.turn_order)
    if not order:
        return None
    anchor = order.index(state.last_normal_turn_player or order[0])
    rotation = (*order[anchor + 1:], *order[:anchor + 1])
    active = [seat for seat in rotation if state.players[seat].in_game]
    # Each normal cycle uses one of a player's remaining whole-turn skips.
    return min(active, key=lambda seat: skips.get(seat, 0), default=None)


@dataclass(frozen=True, slots=True)
class PriorityWindowHolds:
    """Seat preferences that preserve ordinary priority decisions in fast mode."""

    steps: tuple[str, ...]
    preserve_empty: bool

    def __post_init__(self) -> None:
        if type(self.preserve_empty) is not bool or type(self.steps) is not tuple or any(
            type(step) is not str or step not in PRIORITY_STOP_IDS for step in self.steps
        ) or len(set(self.steps)) != len(self.steps):
            raise ValueError("Priority holds require distinct known steps and a boolean empty-window preference")

    def matches(self, state: GameState, seat: str | None = None) -> bool:
        step = state.step
        if step == "combat_damage" and state.combat.first_strike_step and state.combat.damage_step_index == 0:
            step = "first_strike_damage"
        if self.preserve_empty or step in self.steps or state.phase in self.steps:
            return True
        return (
            seat is not None and step == "end_step" and "before_my_turn" in self.steps
            and upcoming_turn_player(state) == seat
        )

    def to_dict(self) -> dict[str, Any]:
        return {"steps": list(self.steps), "preserve_empty": self.preserve_empty}

    @classmethod
    def from_dict(cls, value: Any) -> PriorityWindowHolds:
        if not isinstance(value, Mapping) or set(value) != {"steps", "preserve_empty"} or not isinstance(value["steps"], list):
            raise ValueError("Priority window settings are malformed")
        return cls(tuple(value["steps"]), value["preserve_empty"])


def priority_window_holds_from_record(value: Any, seats: Sequence[str]) -> dict[str, PriorityWindowHolds]:
    if not isinstance(value, Mapping) or any(seat not in seats for seat in value):
        raise ValueError("Recorded priority holds identify an unknown seat")
    return {seat: PriorityWindowHolds.from_dict(holds) for seat, holds in value.items()}


class TurnPriorityHost(Protocol):
    """Narrow orchestration/query port consumed by the mutation owner."""

    state: GameState
    permissions: Any

    @property
    def active_seats(self) -> list[str]: ...

    def _stabilize(self) -> bool: ...

    def _active_cleanup_frame(self) -> dict[str, Any] | None: ...

    def _next_active_after(self, seat: str) -> str: ...

    def _priority_action_hints(self, seat: str) -> dict[str, Any]: ...

    def _prepare_stack_resolution(self) -> None: ...

    def _advance_step(self) -> None: ...

    def _play_land(self, seat: str, response: Mapping[str, Any]) -> None: ...

    def _turn_face_up(self, seat: str, response: Mapping[str, Any]) -> None: ...

    def _eliminate_players(
        self, seats: Sequence[str], *, reason: str
    ) -> None: ...

    def _semantic_pause_annotation(self) -> dict[str, Any] | None: ...

    def _enter_step(self) -> None: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> Any: ...


@dataclass(frozen=True, slots=True)
class PriorityGrantPlan:
    """One validated priority grant, independent of mutable engine state."""

    seat: str
    priority_epoch: int
    cleanup_frame: bool = False

    def __post_init__(self) -> None:
        if type(self.seat) is not str or not self.seat:
            raise ValueError("Priority grant seat must be a nonempty string")
        if type(self.priority_epoch) is not int or self.priority_epoch < 1:
            raise ValueError("Priority epoch must be a positive exact integer")
        if type(self.cleanup_frame) is not bool:
            raise ValueError("Cleanup-frame state must be boolean")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PriorityGrantPlan":
        if cls is PriorityGrantPlan:
            native = _generated_decode("decode_priority_grant_plan", data)
            if native is not None:
                return cls(**native)
        expected = {"seat", "priority_epoch", "cleanup_frame"}
        if set(data) != expected:
            raise ValueError("Priority grant plan has an invalid shape")
        return cls(
            seat=data["seat"],
            priority_epoch=data["priority_epoch"],
            cleanup_frame=data["cleanup_frame"],
        )


@dataclass(frozen=True, slots=True)
class PriorityPassPlan:
    """Validated result of one seat passing priority."""

    seat: str
    passes: tuple[str, ...]
    next_seat: str | None
    round_complete: bool
    stack_waiting: bool

    def __post_init__(self) -> None:
        if type(self.seat) is not str or not self.seat:
            raise ValueError("Priority pass seat must be a nonempty string")
        if any(type(value) is not str or not value for value in self.passes):
            raise ValueError("Priority passes must be nonempty seat strings")
        if len(set(self.passes)) != len(self.passes):
            raise ValueError("Priority passes must be unique")
        if self.next_seat is not None and (
            type(self.next_seat) is not str or not self.next_seat
        ):
            raise ValueError("Next priority seat must be a nonempty string")
        if type(self.round_complete) is not bool:
            raise ValueError("Round-complete state must be boolean")
        if type(self.stack_waiting) is not bool:
            raise ValueError("Stack-waiting state must be boolean")
        if self.round_complete != (self.next_seat is None):
            raise ValueError(
                "A completed priority round cannot name a next seat"
            )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["passes"] = list(self.passes)
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PriorityPassPlan":
        expected = {
            "seat",
            "passes",
            "next_seat",
            "round_complete",
            "stack_waiting",
        }
        if set(data) != expected:
            raise ValueError("Priority pass plan has an invalid shape")
        passes = data["passes"]
        if not isinstance(passes, (list, tuple)):
            raise ValueError("Priority pass plan passes must be a sequence")
        return cls(
            seat=data["seat"],
            passes=tuple(passes),
            next_seat=data["next_seat"],
            round_complete=data["round_complete"],
            stack_waiting=data["stack_waiting"],
        )

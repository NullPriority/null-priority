from __future__ import annotations

"""Immutable transition values for the turn/priority decision state machine."""

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Literal, Mapping, Protocol, Sequence

from .turn_skip_model import TurnBoundary
from .native_rules import native as _native_codecs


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


def read_priority_checkpoint_fields(data: Mapping[str, Any]) -> dict[str, Any]:
    """Decode the priority and elimination checkpoint in historical validation order."""
    return {
        PRIORITY_CONCESSION_STABILIZATION_VERSION_FIELD: read_priority_concession_stabilization_version(data),
        PRIORITY_CONCESSION_RESUME_FIELD: read_priority_concession_resume(data),
        ELIMINATION_EVENT_VERSION_FIELD: read_elimination_event_version(data),
        POST_RESOLUTION_PRIORITY_VERSION_FIELD: read_post_resolution_priority_version(data),
        POST_RESOLUTION_PRIORITY_SEAT_FIELD: read_post_resolution_priority_seat(data),
    }


def upkeep_completion_version(value: bool | None) -> int | None:
    if value is not None and type(value) is not bool:
        raise ValueError("Upkeep completion must be a Boolean")
    return None if value is None else 1


def read_upkeep_completion(data: dict[str, Any]) -> bool | None:
    if "upkeep_completed" not in data:
        return None
    value = data["upkeep_completed"]
    if type(value) is not bool:
        raise ValueError("A recorded upkeep completion must be a Boolean")
    return value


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
    skips: dict[str, int] = {}
    for grant in state.scheduled_turn_skips:
        if grant.applies(grant.player, TurnBoundary.TURN, state.turn_sequence):
            skips[grant.player] = skips.get(grant.player, 0) + grant.spec.count
    for entry in state.extra_turns:
        if not state.players[entry.player].in_game:
            continue
        if entry.skip_steps:
            return None
        if not skips.get(entry.player):
            return entry.player
        skips[entry.player] -= 1

    from .turn_direction import directed_roster

    order = directed_roster(state)
    if not order:
        return None
    anchor = order.index(state.last_normal_turn_player or order[0])
    rotation = (*order[anchor + 1:], *order[:anchor + 1])
    active = [seat for seat in rotation if state.players[seat].in_game]
    config = getattr(state, "config", None)
    if getattr(config, "giant_teams", None) or getattr(config, "archenemy_seat", None):
        from .rules.team_combat import TeamCombat

        current = TeamCombat.turn_members(state, order[anchor])
        groups = dict.fromkeys(TeamCombat.turn_members(state, seat)[0] for seat in active)
        if current and current[0] in groups:
            # The next turn crosses a team boundary before returning to this team.
            del groups[current[0]]
            groups[current[0]] = None
        active = list(groups)
    # Each normal cycle uses one of a player's remaining whole-turn skips.
    return min(active, key=lambda seat: skips.get(seat, 0), default=None)


@dataclass(frozen=True, slots=True)
class PriorityWindowHolds:
    """Seat preferences that preserve ordinary priority decisions in fast mode."""

    steps: tuple[str, ...]
    preserve_empty: bool
    resume_turn_after: int | None = None
    activation_waiver_turn: int | None = None
    activation_waivers: tuple[str, ...] = ()
    concede_on_return: bool = False
    seat_steps: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def __post_init__(self) -> None:
        if type(self.preserve_empty) is not bool or type(self.steps) is not tuple or any(
            type(step) is not str or step not in PRIORITY_STOP_IDS for step in self.steps
        ) or len(set(self.steps)) != len(self.steps):
            raise ValueError("Priority holds require distinct known steps and a boolean empty-window preference")
        if self.resume_turn_after is not None and (
            type(self.resume_turn_after) is not int or self.resume_turn_after < 1
        ):
            raise ValueError("Pass turn requires a positive starting turn")
        if self.activation_waiver_turn is not None and (
            self.resume_turn_after is None or type(self.activation_waiver_turn) is not int
            or self.activation_waiver_turn < self.resume_turn_after or not self.activation_waivers
        ):
            raise ValueError("Activation waivers require their Pass Turn and current turn")
        if (type(self.activation_waivers) is not tuple or len(self.activation_waivers) > 64
                or any(type(ref) is not str or len(ref) != 64 or any(c not in "0123456789abcdef" for c in ref)
                       for ref in self.activation_waivers)
                or len(set(self.activation_waivers)) != len(self.activation_waivers)
                or bool(self.activation_waivers) != (self.activation_waiver_turn is not None)):
            raise ValueError("Activation waivers require distinct offer digests")
        if (type(self.seat_steps) is not tuple or any(
            type(entry) is not tuple or len(entry) != 2 or type(entry[0]) is not str
            or entry[0] not in ("A", "B", "C", "D") or type(entry[1]) is not tuple
            or any(type(step) is not str or step not in PRIORITY_STOP_IDS or step == "before_my_turn"
                   for step in entry[1])
            or len(entry[1]) != len(set(entry[1]))
            for entry in self.seat_steps
        ) or len({seat for seat, _ in self.seat_steps}) != len(self.seat_steps)):
            raise ValueError("Seat-specific priority holds require distinct known seats and steps")
        if type(self.concede_on_return) is not bool or self.concede_on_return and self.resume_turn_after is None:
            raise ValueError("Deferred concession requires a Pass Turn scope")

    def returned_turn(self, state: GameState, seat: str | None) -> bool:
        return (self.resume_turn_after is not None and seat in priority_members(state, state.active_player)
                and state.turn_sequence > self.resume_turn_after)

    def matches(self, state: GameState, seat: str | None = None) -> bool:
        step = state.step
        if step == "combat_damage" and state.combat.first_strike_step and state.combat.damage_step_index == 0:
            step = "first_strike_damage"
        if self.preserve_empty or step in self.steps or state.phase in self.steps:
            return True
        if any(active in priority_members(state, state.active_player) and (step in steps or state.phase in steps)
               for active, steps in self.seat_steps):
            return True
        if self.returned_turn(state, seat):
            return True
        return (
            seat is not None and step == "end_step" and "before_my_turn" in self.steps
            and seat in priority_members(state, upcoming_turn_player(state))
        )

    def to_dict(self) -> dict[str, Any]:
        return {"steps": list(self.steps), "preserve_empty": self.preserve_empty,
                **({"resume_turn_after": self.resume_turn_after} if self.resume_turn_after is not None else {}),
                **({"activation_waiver_turn": self.activation_waiver_turn, "activation_waivers": list(self.activation_waivers)}
                   if self.activation_waiver_turn is not None else {}),
                **({"concede_on_return": True} if self.concede_on_return else {}),
                **({"seat_steps": {seat: list(steps) for seat, steps in self.seat_steps}} if self.seat_steps else {})}

    @classmethod
    def from_dict(cls, value: Any) -> PriorityWindowHolds:
        required = {"steps", "preserve_empty"}
        optional_turns = {"resume_turn_after", "activation_waiver_turn"}
        if (not isinstance(value, Mapping) or not required <= value.keys()
                or set(value) - required - optional_turns - {"activation_waivers", "concede_on_return", "seat_steps"}
                or not isinstance(value["steps"], list)
                or any(type(value[key]) is not int for key in optional_turns & value.keys())
                or ("activation_waivers" in value and not isinstance(value["activation_waivers"], list))):
            raise ValueError("Priority window settings are malformed")
        seat_steps = value.get("seat_steps", {})
        if not isinstance(seat_steps, Mapping) or any(not isinstance(steps, list) for steps in seat_steps.values()):
            raise ValueError("Seat-specific priority holds are malformed")
        return cls(tuple(value["steps"]), value["preserve_empty"], value.get("resume_turn_after"),
                   value.get("activation_waiver_turn"), tuple(value.get("activation_waivers", ())),
                   value.get("concede_on_return", False), tuple((seat, tuple(steps)) for seat, steps in seat_steps.items()))


def priority_members(state: GameState, seat: str | None) -> tuple[str, ...]:
    """The scalar holder anchors one live team. Keep its seat first for replay."""
    if seat is None:
        return ()
    from .rules.team_combat import TeamCombat
    group = TeamCombat.turn_members(state, seat)
    if seat not in group:
        return ()
    return (seat, *(other for other in group if other != seat))


@dataclass(frozen=True)
class PriorityRotation:
    """Present one representative per turn group to the native pass planner."""

    active_seats: tuple[str, ...]

    @classmethod
    def read(cls, state: GameState, live: Sequence[str], seat: str) -> PriorityRotation:
        seen = set()
        anchors = []
        for candidate in live:
            if candidate in seen:
                continue
            members = priority_members(state, candidate)
            if not members or seen.intersection(members):
                raise ValueError("Invalid priority group")
            seen.update(members)
            anchors.append(seat if seat in members else candidate)
        if seen != set(live) or seat not in anchors:
            raise ValueError("Invalid priority seating")
        from .turn_direction import directed_cycle

        return cls(directed_cycle(anchors, getattr(state, "turn_reversal_count", 0)))

    def _next_active_after(self, seat: str) -> str:
        return self.active_seats[(self.active_seats.index(seat) + 1) % len(self.active_seats)]


def manual_main_priority(state: GameState, seat: str | None) -> bool:
    """The active player's configured main-phase decision requires their input."""
    return bool(
        state.config.manual_active_main_phase
        and seat is not None
        and seat in priority_members(state, state.active_player)
        and not state.stack
        and state.phase in {"precombat_main", "postcombat_main"}
        and state.step == "main"
    )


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
        fields = _native_codecs.decode_priority_grant_plan(data)
        if fields is None:
            raise ValueError('Priority grant plan has an invalid shape')
        return cls(**fields)


@dataclass(frozen=True, slots=True)
class PriorityPassPlan:
    """Validated result of one seat passing priority."""

    seat: str
    passes: tuple[str, ...]
    next_seat: str | None
    round_complete: bool
    stack_waiting: bool
    turn_reversal_count: int = 0

    def __post_init__(self) -> None:
        from .turn_direction import checked_count

        checked_count(self.turn_reversal_count)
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
        if not payload["turn_reversal_count"]:
            del payload["turn_reversal_count"]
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
        if "turn_reversal_count" in data and data["turn_reversal_count"]:
            expected.add("turn_reversal_count")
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
            turn_reversal_count=data.get("turn_reversal_count", 0),
        )

from __future__ import annotations
from .value_codec import record_to_dict as _value_record_to_dict

"""Closed instructions and recorded grants for CR 614.10."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping


TURN_SKIP_OPERATION = "schedule_turn_skip"
TURN_SKIP_MECHANIC = "fixed-scheduled-turn-skip"
TURN_SKIP_CAPABILITY = "turn.boundary.scheduled_skip"
TARGET_PLAYER_UNTAP_SKIP_TAP_CAPABILITY = "turn.boundary.target_player_untap_skip_and_tap"
TARGET_PLAYER_UNTAP_SKIP_TAP_MECHANIC = "target-player-untap-skip-and-tap"
SKIP_TAP_PLAYER = "$target_group.target_0.0"
SKIP_TAP_PERMANENTS = "$target_group.target_1"
TURN_BOUNDARY_SKIP_RESUME = "turn_boundary_skip"
TURN_START_SKIP_RESUME = "turn_start_skip"
TURN_BOUNDARY_SKIP_EVENT = "turn.boundary.skip"
MAX_PRINTED_SKIP_COUNT = 10


def turn_skip_rider_id(grant_id: str) -> str:
    """Stable CR 616 identity for one rider inside a whole-turn count."""
    return f"{grant_id}:then-lose-life"


class TurnBoundary(StrEnum):
    TURN = "turn"
    COMBAT = "combat"
    MAIN = "main"
    UNTAP = "untap"
    UPKEEP = "upkeep"
    DRAW = "draw"


class TurnSkipScope(StrEnum):
    NEXT = "next"
    THIS_TURN = "this_turn"
    ALL_OF_NEXT_TURN = "all_of_next_turn"
    ALL_OF_THIS_TURN = "all_of_this_turn"

    @property
    def binds_current_turn(self) -> bool:
        return self in (TurnSkipScope.THIS_TURN, TurnSkipScope.ALL_OF_THIS_TURN)

    @property
    def repeats(self) -> bool:
        return self in (TurnSkipScope.ALL_OF_THIS_TURN, TurnSkipScope.ALL_OF_NEXT_TURN)


UPKEEP_SKIP_BOUNDARIES = (TurnBoundary.DRAW, TurnBoundary.MAIN, TurnBoundary.COMBAT)
UPKEEP_SKIP_CAPABILITY = "trigger.upkeep.opponent_choose_skip_phase_or_step"
UPKEEP_SKIP_FIELD = "upkeep_skip_choice"


def upkeep_skip_choice() -> dict[str, Any]:
    """Closed event-player choice. Only stack preparation can supply the continuations."""
    return {
        "op": "choose_option", "player": "$context.player", UPKEEP_SKIP_FIELD: 1,
        "options": [
            {"id": boundary.value, "label": label}
            for boundary, label in zip(UPKEEP_SKIP_BOUNDARIES, ("Draw step", "Main phase", "Combat phase"), strict=True)
        ],
    }


@dataclass(frozen=True, slots=True)
class TurnSkipSpec:
    boundary: TurnBoundary
    scope: TurnSkipScope = TurnSkipScope.NEXT
    count: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.boundary, TurnBoundary) or not isinstance(self.scope, TurnSkipScope):
            raise ValueError("Scheduled skip requires a typed boundary and scope")
        if type(self.count) is not int or self.count < 1:
            raise ValueError("Scheduled skip count must be a positive integer")
        if self.boundary is not TurnBoundary.TURN and self.count != 1:
            raise ValueError("Only whole-turn skips represent multiple occurrences")
        if self.scope is TurnSkipScope.ALL_OF_THIS_TURN:
            if self.boundary not in UPKEEP_SKIP_BOUNDARIES:
                raise ValueError("An upkeep choice can only skip draw, main or combat")
        elif self.boundary is TurnBoundary.MAIN:
            raise ValueError("Main phases require a turn-wide choice")
        elif self.scope is not TurnSkipScope.NEXT and self.boundary is not TurnBoundary.COMBAT:
            raise ValueError("Turn-scoped skips require combat phases")

    def to_dict(self) -> dict[str, Any]:
        return {"boundary": self.boundary.value, "scope": self.scope.value, "count": self.count}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> TurnSkipSpec:
        if not isinstance(value, Mapping) or set(value) != {"boundary", "scope", "count"}:
            raise ValueError("Scheduled skip instruction has a closed schema")
        return cls(TurnBoundary(value["boundary"]), TurnSkipScope(value["scope"]), value["count"])


@dataclass(frozen=True, slots=True)
class SkipThenLoseLifeSpec(TurnSkipSpec):
    """Transient resolving instruction. The scheduler persists the rider separately."""
    amount: int = 0

    def __post_init__(self) -> None:
        TurnSkipSpec.__post_init__(self)
        if (self.scope is not TurnSkipScope.NEXT or self.count != 1
                or type(self.amount) is not int or self.amount <= 0):
            raise ValueError("A life rider requires one next occurrence and positive life loss")

    def to_dict(self):
        raise ValueError("A skip rider must be lowered to a grant and annotation before storage")


@dataclass(frozen=True, slots=True)
class ScheduledTurnSkip:
    grant_id: str
    player: str
    spec: TurnSkipSpec
    turn_sequence: int | None = None

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (self.grant_id, self.player)):
            raise ValueError("Scheduled skip grant requires an identity and player")
        if type(self.spec) is not TurnSkipSpec:
            raise ValueError("Scheduled skip grant requires a typed instruction")
        sequence = self.turn_sequence
        if sequence is not None and (type(sequence) is not int or sequence < 0):
            raise ValueError("Scheduled skip grant has an invalid turn binding")
        if (
            self.spec.scope is TurnSkipScope.NEXT and sequence is not None
            or self.spec.scope.binds_current_turn and sequence is None
        ):
            raise ValueError("Scheduled skip grant has an incompatible turn binding")

    def applies(self, player: str, boundary: TurnBoundary, turn_sequence: int) -> bool:
        return (
            self.player == player and self.spec.boundary is boundary
            and (self.spec.scope is TurnSkipScope.NEXT or self.turn_sequence == turn_sequence)
        )

    def to_dict(self) -> dict[str, Any]:
        return _value_record_to_dict(self, __class__, convert={'spec': 'record'})

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ScheduledTurnSkip:
        if not isinstance(value, Mapping) or set(value) != {"grant_id", "player", "spec", "turn_sequence"}:
            raise ValueError("Scheduled skip grant has a closed schema")
        return cls(value["grant_id"], value["player"], TurnSkipSpec.from_dict(value["spec"]), value["turn_sequence"])


@dataclass(frozen=True, slots=True)
class ScheduleTurnSkipIntent:
    actor: str
    players: tuple[str, ...]
    spec: TurnSkipSpec
    opponents: bool = False

    def recipients(self, state: Any) -> tuple[str, ...]:
        """Resolve one effect in APNAP order without combining separate grants."""
        from .team import TeamLedger
        from .rules.team_combat import TeamCombat

        if not self.opponents:
            return self.players
        ledger = TeamLedger.read(state)
        live = {seat for seat, player in state.players.items() if player.in_game}
        if self.actor not in live or set(self.players) != live - {self.actor}:
            raise ValueError("Stale skip recipients")
        seen: set[str] = set()
        recipients = []
        for seat in self.players:
            if seat not in seen and ledger.are_opponents(self.actor, seat):
                members = TeamCombat.turn_members(state, seat)
                if seat not in members:
                    raise ValueError("Invalid skip turn group")
                seen.update(members)
                recipients.append(seat)
        return tuple(recipients)

    def __post_init__(self) -> None:
        if type(self.opponents) is not bool or self.opponents and (
            type(self.spec) is not TurnSkipSpec or self.actor in self.players
        ):
            raise ValueError("Invalid opponent skip selector")
        if type(self.actor) is not str or not self.actor or not isinstance(self.spec, TurnSkipSpec):
            raise ValueError("Scheduled skip requires a resolving controller and typed instruction")
        if not isinstance(self.players, tuple) or any(type(seat) is not str or not seat for seat in self.players):
            raise ValueError("Scheduled skip requires an ordered seat set")
        if len(self.players) != len(set(self.players)):
            raise ValueError("Scheduled skip recipients must be distinct")


@dataclass(frozen=True, slots=True)
class TargetPlayerUntapSkipTapSpec:
    maximum_targets: int

    def __post_init__(self) -> None:
        if type(self.maximum_targets) is not int or not 1 <= self.maximum_targets <= 6:
            raise ValueError("Untap skip with tap requires at most six optional permanents")

    def target_schema(self) -> dict[str, Any]:
        return {
            "groups": [
                {"id": "target_0", "zones": ["player"], "categories": ["player"],
                 "count": 1, "player_relation": "any"},
                {"id": "target_1", "zones": ["battlefield"], "categories": ["permanent"],
                 "up_to": self.maximum_targets},
            ],
            "same_player_groups": [["target_0", "target_1"]],
        }

    def effects(self) -> tuple[dict[str, Any], dict[str, Any]]:
        return (
            {"op": TURN_SKIP_OPERATION, "player": SKIP_TAP_PLAYER, "spec": TurnSkipSpec(TurnBoundary.UNTAP).to_dict()},
            {"op": "tap_targets", "cards": SKIP_TAP_PERMANENTS, "maximum_targets": self.maximum_targets},
        )


def decode_scheduled_turn_skips(
    value: Any, players: Mapping[str, Any], *, active_player: str | None, turn_sequence: int
) -> list[ScheduledTurnSkip]:
    if not isinstance(value, (list, tuple)):
        raise ValueError("Scheduled skip grants must be an array")
    grants = [ScheduledTurnSkip.from_dict(item) for item in value]
    if len(grants) != len({grant.grant_id for grant in grants}):
        raise ValueError("Scheduled skip grant identities must be unique")
    if any(grant.player not in players for grant in grants):
        raise ValueError("Scheduled skip grant names an unknown seat")
    if any(
        grant.turn_sequence is not None and (grant.turn_sequence != turn_sequence or grant.player != active_player)
        for grant in grants
    ):
        raise ValueError("Scheduled skip grant names a stale turn")
    if len([grant for grant in grants if grant.spec.boundary is TurnBoundary.TURN]) != len({
        grant.player for grant in grants if grant.spec.boundary is TurnBoundary.TURN
    }):
        raise ValueError("Whole-turn skip occurrences must be combined for each seat")
    return grants


def decode_resolving_turn_skip(value: Mapping[str, Any]) -> TurnSkipSpec:
    """Only resolving instructions can carry a follow-up, never admission descriptors."""
    if "then_lose_life" not in value:
        return decode_turn_skip_instruction(value)
    plain = dict(value)
    amount = plain.pop("then_lose_life")
    if "players" in plain:
        raise ValueError("Skip life riders require one recipient")
    base = decode_turn_skip_instruction(plain)
    return SkipThenLoseLifeSpec(base.boundary, base.scope, base.count, amount)


def decode_turn_skip_instruction(value: Mapping[str, Any]) -> TurnSkipSpec:
    keys = set(value)
    if (
        value.get("op") != TURN_SKIP_OPERATION
        or keys not in ({"op", "spec", "player"}, {"op", "spec", "players"})
        or ("players" in value and value["players"] != "opponents")
        or ("player" in value and (type(value["player"]) is not str or not value["player"]))
    ):
        raise ValueError("Scheduled skip requires one closed recipient")
    spec = TurnSkipSpec.from_dict(value["spec"])
    if spec.scope is TurnSkipScope.ALL_OF_THIS_TURN:
        raise ValueError("An all-occurrences skip requires the original upkeep choice")
    if spec.count > MAX_PRINTED_SKIP_COUNT:
        raise ValueError("Scheduled skip exceeds the fixed instruction count limit")
    return spec

from __future__ import annotations
from .value_codec import record_to_dict as _value_record_to_dict

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping, Protocol, Sequence
from .native_rules import native as _native_codecs



CAST_PERMISSION_ACTIVE_ZONE = "playable"
CAST_PERMISSION_EVENT = "cast.permission"
COMMANDER_TARGET_FLASH_HANDLER = "permission.cast.commander-target-flash.v1"
COMMANDER_TARGET_FLASH_CAPABILITY = "timing.cast.commander_target_flash"
COMMANDER_TARGET_FLASH_SCOPE = "commander_target_this_face"
PRINTED_FLASH_CAPABILITY = "timing.cast.printed_flash"
CLASSIC_FLASH_CAPABILITY = "casting.permission.classic_flash_cleanup"
CLASSIC_FLASH_HANDLER = "permission.cast.classic-flash-cleanup.v1"
CLASSIC_FLASH_MARK = "classic_flash_cleanup"
SURCHARGE_FLASH_HANDLER = "permission.cast.mana-surcharge-flash.v1"
SURCHARGE_FLASH_CAPABILITY = "timing.cast.mana_surcharge_flash"
SURCHARGE_FLASH_OPTION_FIELD = "mana_surcharge_flash"
PRINTED_FLASH_MECHANIC = PRINTED_FLASH_CAPABILITY.rsplit(".", 1)[1].removeprefix(
    "printed_"
)


class CastTimingPermissionError(ValueError):
    """A compiled cast-timing permission is malformed or unsupported."""


class CombatTurn(StrEnum):
    ANY = "any"
    OPPONENT = "opponent"


@dataclass(frozen=True, slots=True)
class CombatCastWindow:
    turn: CombatTurn

    def __post_init__(self):
        if not isinstance(self.turn, CombatTurn):
            raise CastTimingPermissionError("Expected a closed combat turn restriction")

    def to_dict(self):
        return {"kind": "combat_window", "turn": self.turn.value, "schema_version": 1}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"kind", "turn", "schema_version"}
                or value["kind"] != "combat_window" or type(value["turn"]) is not str
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise CastTimingPermissionError("Combat cast window fields are closed")
        return cls(CombatTurn(value["turn"]))

    def permits(self, state, actor: str) -> bool:
        from .native_rules import native

        caster = state.players.get(actor)
        active = state.players.get(state.active_player)
        return native.combat_cast_window(
            self.turn.value, state.phase, actor == state.active_player,
            caster is not None and caster.in_game, active is not None and active.in_game,
        )


class OpponentUpkeepWindow(StrEnum):
    TURN = "entire_turn"
    DURING = "during_upkeep"
    AFTER = "after_upkeep"


@dataclass(frozen=True, slots=True)
class OpponentUpkeepCastWindow:
    window: OpponentUpkeepWindow
    schema_version: int = 1

    def __post_init__(self):
        if (not isinstance(self.window, OpponentUpkeepWindow)
                or type(self.schema_version) is not int or self.schema_version != 1):
            raise CastTimingPermissionError("Opponent upkeep casting requires an exact version-one window")

    def to_dict(self):
        return {"kind": "opponent_upkeep_window", "window": self.window.value, "schema_version": self.schema_version}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"kind", "window", "schema_version"}
                or value["kind"] != "opponent_upkeep_window" or type(value["window"]) is not str):
            raise CastTimingPermissionError("Opponent upkeep cast window fields are closed")
        return cls(OpponentUpkeepWindow(value["window"]), value["schema_version"])

    def permits(self, state, actor: str) -> bool:
        active = state.active_player
        if (active == actor or active not in state.players or actor not in state.players
                or not state.players[active].in_game or not state.players[actor].in_game):
            return False
        if self.window is OpponentUpkeepWindow.TURN:
            return True
        if self.window is OpponentUpkeepWindow.DURING:
            return (state.phase, state.step) == ("beginning", "upkeep")
        return state.upkeep_completed is True


@dataclass(frozen=True, slots=True)
class AfterFirstThreeOwnTurns:
    """A prohibition on the caster's own first three turns, including extra turns."""

    def to_dict(self):
        return {"kind": "exclude_first_three_own_turns", "schema_version": 1}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
                or dict(value) != cls().to_dict()):
            raise CastTimingPermissionError("The early-turn prohibition has a fixed three-turn window")
        return cls()

    def permits(self, state, actor):
        player = state.players.get(actor)
        if player is None or not player.in_game:
            return False
        if state.active_player != actor:
            return True
        return type(player.turns_begun) is int and player.turns_begun > 3


@dataclass(frozen=True, slots=True)
class ControllerCombatCastWindow:
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise CastTimingPermissionError("Own-combat casting requires the exact version-one window")

    def to_dict(self):
        return {"kind":"controller_combat_window", "schema_version":self.schema_version}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"kind","schema_version"}
                or value["kind"] != "controller_combat_window"):
            raise CastTimingPermissionError("Own-combat cast window fields are closed")
        return cls(value["schema_version"])

    def permits(self, state, actor: str) -> bool:
        player = state.players.get(actor)
        return (state.phase == "combat" and state.active_player == actor
                and player is not None and player.in_game)


@dataclass(frozen=True, slots=True)
class ManaSurchargeFlashSpec:
    """One fixed additional generic price for this face's timing permission."""

    generic: int
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise CastTimingPermissionError('Unsupported mana-surcharge timing version')
        if type(self.generic) is not int or self.generic <= 0:
            raise CastTimingPermissionError('Instant-timing surcharge must be positive fixed generic mana')

    def to_dict(self):
        return {'schema_version':self.schema_version,'generic':self.generic}

    @classmethod
    def from_dict(cls,value):
        fields = _native_codecs.decode_mana_surcharge_flash_spec(value)
        if fields is None:
            raise CastTimingPermissionError('Mana-surcharge timing fields are closed')
        return cls(**fields)


@dataclass(frozen=True, slots=True)
class CastTimingPermission:
    """One immutable permission that changes this face's casting timing."""

    timing: str = "instant"
    scope: str = "this_face"
    schema_version: int = 1

    def __post_init__(self) -> None:
        supported = {"this_face": 1, COMMANDER_TARGET_FLASH_SCOPE: 2}
        if (type(self.scope) is not str or type(self.schema_version) is not int
                or supported.get(self.scope) != self.schema_version):
            raise CastTimingPermissionError("Unsupported cast-timing permission scope or version")
        if self.timing != "instant":
            raise CastTimingPermissionError(
                "Only the closed instant-timing permission is represented"
            )

    def to_dict(self) -> dict[str, Any]:
        return _value_record_to_dict(self, __class__, order=('schema_version', 'timing', 'scope'))

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "CastTimingPermission":
        expected = {"schema_version", "timing", "scope"}
        actual = set(value)
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        if missing:
            raise CastTimingPermissionError(
                "Cast-timing permission is missing required fields: "
                + ", ".join(missing)
            )
        if unknown:
            raise CastTimingPermissionError(
                "Cast-timing permission has unknown fields: "
                + ", ".join(unknown)
            )
        return cls(
            schema_version=value["schema_version"],
            timing=value["timing"],
            scope=value["scope"],
        )


class CastTimingState(Protocol):
    active_player: str
    phase: str
    stack: Sequence[Any]
    config: Any


@dataclass(frozen=True, slots=True)
class ActionWindow:
    """Pre-announcement facts only. Never probe a hand or a casting prohibition.

    Some callers query face eligibility before granting priority. Those callers
    use empty_own_main and leave priority enforcement to the proposal owner.
    """

    has_priority: bool
    empty_own_main: bool

    @classmethod
    def capture(
        cls, state: CastTimingState, actor: str, *, during_resolution: bool = False,
    ) -> "ActionWindow":
        # A resolving choice can retain a priority cursor even though nobody
        # has priority. An independent timing permission says nothing about it.
        return cls(
            has_priority=not during_resolution and getattr(state, "priority_player", None) == actor,
            empty_own_main=(
                state.active_player == actor
                and not state.stack
                and state.phase in {"precombat_main", "postcombat_main"}
            ),
        )

    def to_dict(self) -> dict[str, int | bool]:
        return {"schema_version": 1, "has_priority": self.has_priority,
                "empty_own_main": self.empty_own_main}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ActionWindow":
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "has_priority", "empty_own_main"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1
                or type(value["has_priority"]) is not bool
                or type(value["empty_own_main"]) is not bool):
            raise CastTimingPermissionError("Invalid pre-announcement action window")
        return cls(value["has_priority"], value["empty_own_main"])

    @property
    def as_sorcery(self) -> bool:
        return self.has_priority and self.empty_own_main


def _card_types(type_line: str) -> frozenset[str]:
    # Characteristic evaluation imports cast permission models transitively.
    from .characteristic_evaluation import type_parts

    return frozenset(type_parts(type_line)[0])


def type_line_has_card_type(type_line: str, card_type: str) -> bool:
    return card_type.casefold() in _card_types(type_line)


def unpaired_kindred(types: set[str] | frozenset[str]) -> bool:
    """CR 300.2b, 308.1. Supertypes and subtypes cannot supply the other type."""
    return types == {"kindred"}


def _invalid_kindred_face(type_line: str, card_types: frozenset[str]) -> bool:
    if "kindred" not in card_types:
        return False
    if "//" in type_line:
        return any(unpaired_kindred(_card_types(face)) for face in type_line.split("//"))
    return unpaired_kindred(card_types)


def cast_timing_is_legal(
    state: CastTimingState,
    seat: str,
    type_line: str,
    permissions: Sequence[CastTimingPermission] = (),
) -> bool:
    """Apply the shared ordinary spell-timing verdict used by offers and casts.

    Priority and zone permission are checked by their own owners. This boundary
    answers only whether the selected face may be cast in the current window.
    """

    card_types = _card_types(type_line)
    if _invalid_kindred_face(type_line, card_types):
        return False
    return _ordinary_timing(state, seat, card_types, permissions)


def _ordinary_timing(state, seat, card_types, permissions):
    if "land" in card_types:
        return False
    if not bool(state.config.strict_timing):
        return True
    if "instant" in card_types or any(
        permission.timing == "instant" and permission.scope == "this_face" for permission in permissions
    ):
        return True
    return ActionWindow.capture(state, seat).empty_own_main


def commander_target_cast_requirement(state, actor, type_line, permissions, *, ignore_timing=False) -> bool | None:
    """Return whether a commander is mandatory, or None for an unavailable window."""
    # Both the offer and commit proposal pass here, including free casts.
    card_types = _card_types(type_line)
    if _invalid_kindred_face(type_line, card_types):
        return None
    if ignore_timing or _ordinary_timing(state, actor, card_types, permissions):
        return False
    if "aura" in type_line.casefold().split() and any(
        permission.scope == COMMANDER_TARGET_FLASH_SCOPE for permission in permissions
    ):
        return True
    return None


def canonical_cast_timing_permissions(
    values: Sequence[CastTimingPermission],
) -> tuple[CastTimingPermission, ...]:
    unique = {tuple(sorted(value.to_dict().items())): value for value in values}
    return tuple(unique[key] for key in sorted(unique))


__all__ = [
    "ActionWindow",
    "CAST_PERMISSION_ACTIVE_ZONE",
    "CAST_PERMISSION_EVENT",
    "CastTimingPermission",
    "CastTimingPermissionError",
    "canonical_cast_timing_permissions",
    "cast_timing_is_legal",
    "type_line_has_card_type",
    "unpaired_kindred",
]

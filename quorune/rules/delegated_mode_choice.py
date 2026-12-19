from __future__ import annotations

"""CR 700.2e delegated modal choices for spells and abilities."""

from dataclasses import dataclass
import re
from typing import Any, Literal, Mapping, Sequence

DelegatedModeChooserKind = Literal[
    "opponent",
    "other_player",
    "specific_player",
    "target_opponent",
]
DelegatedModeStage = Literal[
    "select_chooser",
    "choose_mode",
    "complete",
    "unavailable",
]

_VALID_CHOOSER_KINDS = frozenset({
    "opponent",
    "other_player",
    "specific_player",
    "target_opponent",
})
_VALID_STAGES = frozenset({
    "select_chooser",
    "choose_mode",
    "complete",
    "unavailable",
})
_DELEGATED_MODAL_PATTERNS: tuple[tuple[re.Pattern[str], DelegatedModeChooserKind, int, int | None], ...] = (
    (re.compile(r"^an opponent chooses one\s*[—-]$", re.IGNORECASE), "opponent", 1, 1),
    (re.compile(r"^an opponent chooses one or both\s*[—-]$", re.IGNORECASE), "opponent", 1, 2),
    (re.compile(r"^an opponent chooses one or more\s*[—-]$", re.IGNORECASE), "opponent", 1, None),
    (re.compile(r"^an opponent chooses two\s*[—-]$", re.IGNORECASE), "opponent", 2, 2),
    (re.compile(r"^target opponent chooses one\s*[—-]$", re.IGNORECASE), "target_opponent", 1, 1),
    (re.compile(r"^target opponent chooses one or both\s*[—-]$", re.IGNORECASE), "target_opponent", 1, 2),
    (re.compile(r"^another player chooses one\s*[—-]$", re.IGNORECASE), "other_player", 1, 1),
    (re.compile(r"^another player chooses one or both\s*[—-]$", re.IGNORECASE), "other_player", 1, 2),
)


class DelegatedModeChoiceError(ValueError):
    """A CR 700.2e delegated mode choice is malformed or illegal."""


@dataclass(frozen=True, slots=True)
class DelegatedModalHeaderSpec:
    chooser_kind: DelegatedModeChooserKind
    min_modes: int
    max_modes: int | None


def parse_delegated_modal_header(text: str) -> DelegatedModalHeaderSpec | None:
    """Parse a closed CR 700.2e modal header delegating mode choice to another player."""

    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().split())
    for pattern, chooser_kind, min_modes, max_modes in _DELEGATED_MODAL_PATTERNS:
        if pattern.fullmatch(normalized):
            return DelegatedModalHeaderSpec(
                chooser_kind=chooser_kind,
                min_modes=min_modes,
                max_modes=max_modes,
            )
    return None


def _validate_seat(value: Any, *, field: str) -> str:
    if type(value) is not str or not value or value != value.strip():
        raise DelegatedModeChoiceError(f"{field} must be a canonical nonempty seat")
    return value


def _validate_unique_strings(values: Sequence[str], *, field: str) -> tuple[str, ...]:
    if not isinstance(values, (tuple, list)):
        raise DelegatedModeChoiceError(f"{field} must be a tuple or list")
    result = tuple(values)
    for item in result:
        if type(item) is not str or not item or item != item.strip():
            raise DelegatedModeChoiceError(f"{field} entries must be canonical nonempty strings")
    if len(set(result)) != len(result):
        raise DelegatedModeChoiceError(f"{field} entries must be unique")
    return result


@dataclass(frozen=True, slots=True)
class DelegatedModeChoicePlan:
    """Typed, serializable state machine for one CR 700.2e delegated mode choice."""

    controller: str
    chooser_kind: DelegatedModeChooserKind
    mode_ids: tuple[str, ...]
    min_modes: int
    max_modes: int
    eligible_choosers: tuple[str, ...]
    stage: DelegatedModeStage
    delegated_chooser: str | None = None
    chosen_modes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        controller = _validate_seat(self.controller, field="controller")
        if self.chooser_kind not in _VALID_CHOOSER_KINDS:
            raise DelegatedModeChoiceError("Unsupported delegated mode chooser kind")
        if self.stage not in _VALID_STAGES:
            raise DelegatedModeChoiceError("Unsupported delegated mode choice stage")
        mode_ids = _validate_unique_strings(self.mode_ids, field="mode_ids")
        if not mode_ids:
            raise DelegatedModeChoiceError("Delegated mode choice requires at least one mode")
        if type(self.min_modes) is not int or type(self.max_modes) is not int:
            raise DelegatedModeChoiceError("Mode bounds must be integers")
        if not 0 <= self.min_modes <= self.max_modes <= len(mode_ids):
            raise DelegatedModeChoiceError("Delegated mode bounds are out of range")
        eligible = _validate_unique_strings(self.eligible_choosers, field="eligible_choosers")
        if controller in eligible:
            raise DelegatedModeChoiceError("CR 700.2e delegated chooser cannot be the controller")
        chosen_modes = _validate_unique_strings(self.chosen_modes, field="chosen_modes")

        if self.stage == "unavailable":
            if eligible or self.delegated_chooser is not None or chosen_modes:
                raise DelegatedModeChoiceError("Unavailable delegated mode plan cannot hold choosers or modes")
        elif self.stage == "select_chooser":
            if len(eligible) < 2 or self.delegated_chooser is not None or chosen_modes:
                raise DelegatedModeChoiceError("Chooser selection requires multiple eligible players and no selection")
        elif self.stage == "choose_mode":
            if self.delegated_chooser not in eligible or chosen_modes:
                raise DelegatedModeChoiceError("Mode selection requires one eligible delegated chooser")
        elif self.stage == "complete":
            if self.delegated_chooser not in eligible:
                raise DelegatedModeChoiceError("Completed delegated mode plan requires an eligible chooser")
            if not self.min_modes <= len(chosen_modes) <= self.max_modes:
                raise DelegatedModeChoiceError("Completed delegated mode plan violates mode count bounds")
            if any(mode not in mode_ids for mode in chosen_modes):
                raise DelegatedModeChoiceError("Completed delegated mode plan contains an unknown mode")

        object.__setattr__(self, "controller", controller)
        object.__setattr__(self, "mode_ids", mode_ids)
        object.__setattr__(self, "eligible_choosers", eligible)
        object.__setattr__(self, "chosen_modes", chosen_modes)

    @property
    def current_actor(self) -> str | None:
        if self.stage == "select_chooser":
            return self.controller
        if self.stage == "choose_mode":
            return self.delegated_chooser
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "chooser_kind": self.chooser_kind,
            "mode_ids": list(self.mode_ids),
            "min_modes": self.min_modes,
            "max_modes": self.max_modes,
            "eligible_choosers": list(self.eligible_choosers),
            "stage": self.stage,
            "delegated_chooser": self.delegated_chooser,
            "chosen_modes": list(self.chosen_modes),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> DelegatedModeChoicePlan:
        expected = {
            "controller",
            "chooser_kind",
            "mode_ids",
            "min_modes",
            "max_modes",
            "eligible_choosers",
            "stage",
            "delegated_chooser",
            "chosen_modes",
        }
        if not isinstance(raw, Mapping) or set(raw) != expected:
            raise DelegatedModeChoiceError("Malformed DelegatedModeChoicePlan snapshot")
        return cls(
            controller=raw["controller"],
            chooser_kind=raw["chooser_kind"],
            mode_ids=raw["mode_ids"],
            min_modes=raw["min_modes"],
            max_modes=raw["max_modes"],
            eligible_choosers=raw["eligible_choosers"],
            stage=raw["stage"],
            delegated_chooser=raw["delegated_chooser"],
            chosen_modes=raw["chosen_modes"],
        )


def prepare_delegated_mode_choice(
    *,
    controller: str,
    seats_in_order: Sequence[str],
    active_seats: Sequence[str],
    mode_ids: Sequence[str],
    chooser_kind: DelegatedModeChooserKind,
    min_modes: int = 1,
    max_modes: int | None = 1,
    specified_player: str | None = None,
    opponent_seats: Sequence[str] | None = None,
) -> DelegatedModeChoicePlan:
    """Prepare one CR 700.2e delegated mode choice plan.

    If multiple other players can make the choice, the controller first selects
    which one will choose. If exactly one player qualifies, selection proceeds
    directly to that player choosing modes.
    """

    controller = _validate_seat(controller, field="controller")
    ordered = _validate_unique_strings(seats_in_order, field="seats_in_order")
    active = set(_validate_unique_strings(active_seats, field="active_seats"))
    if controller not in active or controller not in ordered:
        raise DelegatedModeChoiceError("Spell or ability controller must be active and seated")
    modes = _validate_unique_strings(mode_ids, field="mode_ids")
    resolved_max = len(modes) if max_modes is None else max_modes

    if chooser_kind not in _VALID_CHOOSER_KINDS:
        raise DelegatedModeChoiceError("Unsupported delegated mode chooser kind")

    if opponent_seats is not None:
        opponents = set(_validate_unique_strings(opponent_seats, field="opponent_seats"))
        if controller in opponents:
            raise DelegatedModeChoiceError("Controller cannot appear in opponent_seats")
    else:
        opponents = active - {controller}

    if chooser_kind == "opponent":
        eligible = tuple(seat for seat in ordered if seat in active and seat in opponents)
    elif chooser_kind == "other_player":
        eligible = tuple(seat for seat in ordered if seat in active and seat != controller)
    elif chooser_kind == "target_opponent":
        if specified_player is None:
            raise DelegatedModeChoiceError("target_opponent requires specified_player")
        target = _validate_seat(specified_player, field="specified_player")
        eligible = (target,) if (target in active and target in opponents and target in ordered) else ()
    else:
        if specified_player is None:
            raise DelegatedModeChoiceError("specific_player requires specified_player")
        target = _validate_seat(specified_player, field="specified_player")
        eligible = (target,) if (target in active and target != controller and target in ordered) else ()

    if not eligible:
        return DelegatedModeChoicePlan(
            controller=controller,
            chooser_kind=chooser_kind,
            mode_ids=modes,
            min_modes=min_modes,
            max_modes=resolved_max,
            eligible_choosers=(),
            stage="unavailable",
        )
    if len(eligible) == 1:
        return DelegatedModeChoicePlan(
            controller=controller,
            chooser_kind=chooser_kind,
            mode_ids=modes,
            min_modes=min_modes,
            max_modes=resolved_max,
            eligible_choosers=eligible,
            stage="choose_mode",
            delegated_chooser=eligible[0],
        )
    return DelegatedModeChoicePlan(
        controller=controller,
        chooser_kind=chooser_kind,
        mode_ids=modes,
        min_modes=min_modes,
        max_modes=resolved_max,
        eligible_choosers=eligible,
        stage="select_chooser",
    )


def select_delegated_mode_chooser(
    plan: DelegatedModeChoicePlan,
    *,
    actor: str,
    chosen_player: str,
) -> DelegatedModeChoicePlan:
    """CR 700.2e: the controller chooses which eligible other player picks the modes."""

    if not isinstance(plan, DelegatedModeChoicePlan):
        raise DelegatedModeChoiceError("Expected a DelegatedModeChoicePlan")
    if plan.stage != "select_chooser":
        raise DelegatedModeChoiceError("This delegated mode choice is not awaiting chooser selection")
    if actor != plan.controller:
        raise DelegatedModeChoiceError("Only the spell or ability controller may select the delegated chooser")
    if chosen_player not in plan.eligible_choosers:
        raise DelegatedModeChoiceError("Selected player is not eligible to choose modes")
    return DelegatedModeChoicePlan(
        controller=plan.controller,
        chooser_kind=plan.chooser_kind,
        mode_ids=plan.mode_ids,
        min_modes=plan.min_modes,
        max_modes=plan.max_modes,
        eligible_choosers=plan.eligible_choosers,
        stage="choose_mode",
        delegated_chooser=chosen_player,
    )


def submit_delegated_modes(
    plan: DelegatedModeChoicePlan,
    *,
    actor: str,
    chosen_modes: Sequence[str],
) -> DelegatedModeChoicePlan:
    """CR 700.2e: only the delegated non-controller player submits the chosen modes."""

    if not isinstance(plan, DelegatedModeChoicePlan):
        raise DelegatedModeChoiceError("Expected a DelegatedModeChoicePlan")
    if plan.stage != "choose_mode":
        raise DelegatedModeChoiceError("This delegated mode choice is not awaiting mode selection")
    if actor != plan.delegated_chooser:
        raise DelegatedModeChoiceError("Only the delegated player may choose modes")
    modes = _validate_unique_strings(chosen_modes, field="chosen_modes")
    if not plan.min_modes <= len(modes) <= plan.max_modes:
        raise DelegatedModeChoiceError("Chosen mode count violates bounds")
    if any(mode not in plan.mode_ids for mode in modes):
        raise DelegatedModeChoiceError("Chosen mode is not declared on this spell or ability")
    return DelegatedModeChoicePlan(
        controller=plan.controller,
        chooser_kind=plan.chooser_kind,
        mode_ids=plan.mode_ids,
        min_modes=plan.min_modes,
        max_modes=plan.max_modes,
        eligible_choosers=plan.eligible_choosers,
        stage="complete",
        delegated_chooser=plan.delegated_chooser,
        chosen_modes=modes,
    )


__all__ = [
    "DelegatedModalHeaderSpec",
    "DelegatedModeChoiceError",
    "DelegatedModeChoicePlan",
    "DelegatedModeChooserKind",
    "DelegatedModeStage",
    "parse_delegated_modal_header",
    "prepare_delegated_mode_choice",
    "select_delegated_mode_chooser",
    "submit_delegated_modes",
]

"""CR 506.8 combat-relative timing for casts and activations."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class CombatPoint(StrEnum):
    ATTACKERS = "declare_attackers"
    BLOCKERS = "declare_blockers"
    DAMAGE = "combat_damage"
    END = "end_combat"
    COMBAT = "combat"


class Direction(StrEnum):
    BEFORE = "before"
    AFTER = "after"


class Scope(StrEnum):
    FIRST = "first"
    CURRENT = "current"
    OWN = "own"


_STEPS = ("beginning_combat", "declare_attackers", "declare_blockers", "combat_damage", "end_combat")
FIRST_COMBAT_PROGRESS = frozenset((*_STEPS, "pending", "skipped", "end_empty"))


def record_first_combat_step(state, step: str) -> None:
    """Persist only actual first-phase entries. A skipped phase consumes its slot."""
    history = state.turn_history
    if history is None or history.first_combat_progress is None:
        return
    if history.turn_sequence != state.turn_sequence:
        raise ValueError("Combat progress belongs to another turn")
    if step == "skipped":
        if history.combat_phases_begun == 0:
            history.first_combat_progress = "skipped"
        return
    if step not in _STEPS:
        raise ValueError("Unknown combat step")
    if history.combat_phases_begun != 1 or history.first_combat_progress == "skipped":
        return
    if step == "end_combat" and history.first_combat_progress == "declare_attackers":
        step = "end_empty"
    history.first_combat_progress = step


@dataclass(frozen=True, slots=True)
class CombatWindow:
    point: CombatPoint
    direction: Direction
    scope: Scope = Scope.FIRST

    def __post_init__(self) -> None:
        if not (isinstance(self.point, CombatPoint) and isinstance(self.direction, Direction)
                and isinstance(self.scope, Scope)):
            raise ValueError("Combat timing requires a typed point, direction and scope")

    def permits(self, state, controller: str | None) -> bool:
        before = self.direction is Direction.BEFORE
        if self.scope is Scope.OWN and (controller is None or controller != state.active_player):
            return False
        if self.scope is Scope.FIRST:
            history = getattr(state, "turn_history", None)
            precombat = state.phase == "beginning" or (state.phase, state.step) == ("precombat_main", "main")
            if history is None or history.combat_phase_history_version is None:
                # Historical before-attackers activations had step-only semantics.
                if self.point is CombatPoint.ATTACKERS and before:
                    return precombat or (state.phase, state.step) == ("combat", "beginning_combat")
                return False
            count = history.combat_phases_begun
            if (history.turn_sequence != state.turn_sequence or type(count) is not int or count < 0
                    or type(history.combat_phase_history_version) is not int
                    or history.combat_phase_history_version != 1):
                return False
            progress = getattr(history, "first_combat_progress", None)
            if progress == "skipped":
                return False
            if precombat:
                return before and count == 0
            if count == 0:
                return False
            from ..extra_combat_model import first_combat_phase_holds

            if not first_combat_phase_holds(state):
                if state.phase not in {"combat", "postcombat_main", "ending"}:
                    return False
                if before or progress not in {"end_empty", "end_combat"}:
                    return False
                return progress == "end_combat" or self.point not in {CombatPoint.BLOCKERS, CombatPoint.DAMAGE}
        if state.phase != "combat" or state.step not in _STEPS or self.point is CombatPoint.COMBAT:
            return False
        step = state.step
        reached = _STEPS.index(step) >= _STEPS.index(self.point.value)
        if before:
            return not reached
        if not reached:
            return False
        # Empty declarations count. A skipped declaration and damage step do not.
        if self.point is CombatPoint.BLOCKERS:
            return state.combat.blockers_declared is True
        if self.point is CombatPoint.DAMAGE:
            return step == "end_combat" and state.combat.blockers_declared is True
        if self.point is CombatPoint.END:
            return False  # After the step requires leaving the phase.
        return True


_POINTS = {
    "attackers are declared": CombatPoint.ATTACKERS,
    "blockers are declared": CombatPoint.BLOCKERS,
    "the combat damage step": CombatPoint.DAMAGE,
    "the end of combat step": CombatPoint.END,
    "the combat phase": CombatPoint.COMBAT,
    "combat": CombatPoint.COMBAT,
}
_SCOPES = {
    "": Scope.FIRST,
    "during combat ": Scope.CURRENT,
    "during combat, ": Scope.CURRENT,
    "during your combat phase ": Scope.OWN,
    "during your combat phase, ": Scope.OWN,
    "during combat on your turn, ": Scope.OWN,
}
_WINDOWS = {
    prefix + direction.value + " " + point: CombatWindow(boundary, direction, scope)
    for prefix, scope in _SCOPES.items()
    for point, boundary in _POINTS.items()
    for direction in Direction
    if scope is Scope.FIRST or (
        boundary is not CombatPoint.COMBAT and
        (direction is Direction.BEFORE or boundary is not CombatPoint.END)
    )
}
_BY_FACT = {
    f"{window.scope.value}_combat_{window.direction.value}_{window.point.name.lower()}": window
    for window in _WINDOWS.values()
}
_FACT_BY_WINDOW = {window: name for name, window in _BY_FACT.items()}


def combat_condition(text: str):
    """Only accept a complete restriction suffix, with no unbound modifiers."""
    from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact

    window = _WINDOWS.get(text)
    if window is None:
        return None
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, amount=1,
        fact=FixedPublicStateFact(_FACT_BY_WINDOW[window]), schema_version=4,
    )


def combat_fact_holds(state, controller, fact) -> bool:
    from ..continuous_conditions import FixedPublicStateFact
    from ..unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION

    if fact is FixedPublicStateFact.CURRENT_COMBAT:
        return state.phase == "combat"
    if fact in {FixedPublicStateFact.CURRENT_COMBAT_AFTER_BLOCKERS, FixedPublicStateFact.CURRENT_DECLARE_BLOCKERS_STEP}:
        if state.unblocked_attacker_event_version != CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION:
            return False
        if fact is FixedPublicStateFact.CURRENT_DECLARE_BLOCKERS_STEP:
            return (state.phase, state.step) == ("combat", "declare_blockers") and state.combat.blockers_declared is True
    return _BY_FACT[fact.value].permits(state, controller)

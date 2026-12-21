"""Additional combat phases and their recurring turn-bounded untap result."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum

from ..native_rules import native


SCHEDULE_FIELD = "main_phase_combat_schedule"
MAIN_COMBAT_FIELD = "fixed_combats_after_main"
ATTACK_UNTAP_FIELD = "untap_turn_attackers"
MAIN_COMBAT_CAPABILITY = "turn.phase.fixed_combats_after_main"
ATTACK_UNTAP_CAPABILITY = "trigger.delayed.untap_turn_attackers"
MAIN_COMBAT_MECHANIC = "fixed-combats-after-main-with-attacker-untap"
IMMEDIATE_COMBAT_CAPABILITY = "turn.phase.combat_and_main_after_attacker_untap"
IMMEDIATE_COMBAT_MECHANIC = "fixed-combat-and-main-after-attacker-untap"
CONTROLLED_ATTACKERS_CAPABILITY = "turn.phase.combat_then_main_after_current"
CONTROLLED_ATTACKERS_MECHANIC = "fixed-combat-then-main-after-attacked-set"
ENTRY_NEXT_ATTACK_UNTAP_MECHANIC = "fixed-entry-main-combat-and-next-attack-untap"
ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY = "turn.phase.entry_combat_then_main_next_attack_untap"
ENTRY_NEXT_ATTACK_EVENT = "player.next_attack_untap"
MAIN_PHASES = frozenset({"precombat_main", "postcombat_main"})
INSERTED_MAIN_COUNT_FIELD = "inserted_main_phase_count"
LATER_MAIN_PHASE_FIELD = "later_than_second_main_phase"
POSTCOMBAT_MAIN = "postcombat_main"
_EXTRA_COMBAT = "combat"


class MainPhaseCombatInstruction(Enum):
    TWO_COMBATS_DELAYED_UNTAP = 1
    COMBAT_THEN_MAIN_IMMEDIATE_UNTAP = 2
    COMBAT_THEN_MAIN_CONTROLLED_ATTACKERS = 3
    ENTRY_COMBAT_THEN_MAIN_NEXT_ATTACK_UNTAP = 4
    ENTRY_UNTAP_AND_OWN_MAIN_COMBAT = 5
    SECOND_MAIN_DELAYED_UNTAP = 7

    @property
    def phases(self) -> tuple[str, ...]:
        if self is self.ENTRY_UNTAP_AND_OWN_MAIN_COMBAT:
            return (_EXTRA_COMBAT,)
        if self is not self.TWO_COMBATS_DELAYED_UNTAP:
            return (_EXTRA_COMBAT, POSTCOMBAT_MAIN)
        return (_EXTRA_COMBAT, _EXTRA_COMBAT)


@dataclass(frozen=True, slots=True)
class MainPhaseCombatSchedule:
    """Preserve an insertion boundary while its ordinary phases are suspended."""

    main_phase: str
    pending: tuple[str, ...]
    active_phase: str | None = None
    reached_inserted_main: bool = False
    pending_grants: tuple[str | None, ...] = ()
    combat_grant: str | None = None

    def __post_init__(self) -> None:
        native.main_phase_timeline_validate(self.main_phase, self.pending, self.active_phase, self.reached_inserted_main)

        if self.combat_grant is not None and self.active_phase != _EXTRA_COMBAT:
            raise ValueError("Only the active combat may carry an untap grant")
        if self.pending_grants and (
            len(self.pending_grants) != len(self.pending) or not any(self.pending_grants)
            or any(grant is not None and self.pending[i:i + 2] != (_EXTRA_COMBAT, POSTCOMBAT_MAIN)
                   for i, grant in enumerate(self.pending_grants))
        ):
            raise ValueError("Each grant must identify its exact pending combat and main pair")
        grants = [ref for ref in (*self.pending_grants, self.combat_grant) if ref is not None]
        if any(type(ref) is not str or not ref for ref in grants) or len(set(grants)) != len(grants):
            raise ValueError("Combat grant references must be distinct")

    def prepend(self, *phases: str, grant: str | None = None) -> MainPhaseCombatSchedule:
        if not native.main_phase_new_insertion_allowed(self.active_phase):
            raise ValueError("New phases can only be inserted after the current main phase")
        grants = (grant, *(None for _ in phases[1:]), *(self.pending_grants or (None,) * len(self.pending)))
        return replace(self, pending=(*phases, *self.pending), pending_grants=grants if any(grants) else ())

    def begin_next(self) -> MainPhaseCombatSchedule:
        if not self.pending:
            raise ValueError("The main phase has no remaining inserted phase")
        phase = self.pending[0]
        reached_main = native.main_phase_has_reached_main(self.reached_inserted_main, self.main_phase, phase)
        remaining = self.pending_grants[1:]
        return replace(self, pending=self.pending[1:], active_phase=phase, reached_inserted_main=reached_main,
                       pending_grants=remaining if any(remaining) else (),
                       combat_grant=self.pending_grants[0] if self.pending_grants else None)

    def to_dict(self) -> dict[str, object]:
        return {
            "main_phase": self.main_phase, "pending": list(self.pending), "active_phase": self.active_phase,
            **({"pending_grants": list(self.pending_grants)} if self.pending_grants else {}),
            **({"combat_grant": self.combat_grant} if self.combat_grant else {}),
            **({"reached_inserted_main": True} if self.reached_inserted_main else {}),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> MainPhaseCombatSchedule:
        if not isinstance(value, Mapping):
            raise ValueError("Malformed main-phase combat schedule")
        raw = {key: field for key, field in value.items() if key not in {"pending_grants", "combat_grant"}}
        if (not native.main_phase_timeline_wire_fields(raw)
                or "pending_grants" in value and (type(value["pending_grants"]) is not list or not value["pending_grants"])
                or "combat_grant" in value and type(value["combat_grant"]) is not str):
            raise ValueError("Malformed main-phase combat schedule")
        return cls(value["main_phase"], tuple(value["pending"]), value["active_phase"],
                   value.get("reached_inserted_main", False),
                   tuple(value.get("pending_grants", ())), value.get("combat_grant"))


def decode_main_phase_combat_schedule(data: Mapping[str, object]) -> MainPhaseCombatSchedule | None:
    return MainPhaseCombatSchedule.from_dict(data[SCHEDULE_FIELD]) if SCHEDULE_FIELD in data else None


def decode_inserted_main_phase_count(data: Mapping[str, object]) -> int:
    if INSERTED_MAIN_COUNT_FIELD not in data:
        return 0
    count = data[INSERTED_MAIN_COUNT_FIELD]
    if not native.main_phase_recorded_count(count):
        raise ValueError("The turn's inserted main phase count must be a positive integer")
    return count


def current_main_ordinal(*, phase, step, schedule, inserted_count, legacy=None) -> int | None:
    """Count the ordinary first main and any inserted mains in this turn only."""
    if step != "main" or phase not in MAIN_PHASES:
        return None
    if type(inserted_count) is not int or inserted_count < 0:
        raise ValueError("Current main phase count requires a nonnegative integer")
    if phase == "precombat_main":
        if inserted_count:
            raise ValueError("The first main phase cannot follow an inserted main")
        return 1
    if schedule is not None:
        inserted_after_first = schedule.main_phase == "precombat_main" and schedule.active_phase == POSTCOMBAT_MAIN
    else:
        inserted_after_first = legacy is not None and legacy.after_phase == "precombat_main" and legacy.reached_added_main
    if inserted_after_first and not inserted_count:
        raise ValueError("An active inserted main phase requires a recorded count")
    return 2 + inserted_count - int(inserted_after_first)


def later_main_phase_context(*, phase, step, schedule, inserted_count, legacy=None) -> dict[str, bool]:
    ordinal = current_main_ordinal(phase=phase, step=step, schedule=schedule,
                                   inserted_count=inserted_count, legacy=legacy)
    return {LATER_MAIN_PHASE_FIELD: True} if ordinal is not None and ordinal > 2 else {}


def main_phase_combat_effect(instruction=MainPhaseCombatInstruction.TWO_COMBATS_DELAYED_UNTAP) -> dict[str, object]:
    return {"op": "delayed_trigger", MAIN_COMBAT_FIELD: instruction.value}


def main_phase_combat_instruction(effect: Mapping[str, object]) -> MainPhaseCombatInstruction:
    return MainPhaseCombatInstruction(native.closed_main_phase_instruction_version(effect, MAIN_COMBAT_FIELD))


def attack_untap_effect() -> dict[str, object]:
    return {"op": "set_public_tap_state", ATTACK_UNTAP_FIELD: 1}


def validate_combat_instruction(effect: Mapping[str, object], *, delayed_result: bool = False) -> None:
    if not delayed_result:
        main_phase_combat_instruction(effect)
        return
    if (not isinstance(effect, Mapping) or type(effect.get(ATTACK_UNTAP_FIELD)) is not int
            or dict(effect) != attack_untap_effect()):
        raise ValueError("Delayed attacker untap requires its closed instruction")


@dataclass(frozen=True, slots=True)
class UntapTurnAttackersIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (self.actor, self.stack_ref, self.reason)):
            raise ValueError("Turn-attack untap requires its controller and resolving delayed stack object")

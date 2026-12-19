from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .combat_damage_snapshot import CombatDamageRecipient
from .combat_damage_values import (
    CombatDamageAssignmentError, CreatureDamageState, DamageAssignment,
    TrampleDamageSpec, assignment_identity, exact_assignment_integer,
)
from . import deathtouch as deathtouch_rules


@dataclass(frozen=True, slots=True)
class TrampleDestinations(TrampleDamageSpec):
    """The first spill target remains the safe default for existing pilots."""

    controller_target: str | None = None
    loyalty: int | None = None

    def __post_init__(self) -> None:
        TrampleDamageSpec.__post_init__(self)
        if self.controller_target is not None:
            assignment_identity(self.controller_target, label="Planeswalker controller")
            exact_assignment_integer(self.loyalty, label="Planeswalker loyalty", minimum=0)
            if self.controller_target == self.spill_target:
                raise CombatDamageAssignmentError("Walker and controller must be distinct")
        elif self.loyalty is not None:
            raise CombatDamageAssignmentError("Loyalty requires a controller target")

    @property
    def recipients(self) -> tuple[str, ...]:
        if self.controller_target is None:
            return (self.spill_target,)
        return (self.spill_target, self.controller_target)

    @classmethod
    def resolve(
        cls, attacker: str, keywords: frozenset[str], recipient: CombatDamageRecipient,
        blockers: tuple[tuple[str, CreatureDamageState], ...], *, blocked: bool,
    ) -> TrampleDestinations | None:
        variant = "trample over planeswalkers" in keywords
        if variant and recipient.kind == "planeswalker":
            if recipient.legal:
                return cls(attacker, recipient.reference, blockers,
                           recipient.controller, recipient.loyalty)
            # CR 702.19e changes assignment only. Never retarget the attack
            # or consult the controller of a new incarnation of the walker.
            if recipient.defender_active and recipient.defending_player is not None:
                return cls(attacker, recipient.defending_player, blockers)
        if blocked and recipient.legal and (variant or "trample" in keywords):
            return cls(attacker, recipient.reference, blockers)
        return None


def trample_assignment_error(
    *,
    attacker_ref: str,
    spill_target: str,
    blockers: Sequence[tuple[str, CreatureDamageState]],
    assignments: Sequence[DamageAssignment],
    attacking_source_refs: frozenset[str],
    deathtouch_source_refs: frozenset[str],
    destinations: TrampleDestinations | None = None,
) -> str | None:
    """Validate both gates against the entire simultaneous assignment."""

    recipients = destinations.recipients if destinations else (spill_target,)
    spills = {
        row.target for row in assignments
        if row.source == attacker_ref and row.amount > 0 and row.target in recipients
    }
    if not spills:
        return None
    for blocker_ref, state in blockers:
        assigned = [
            assignment
            for assignment in assignments
            if assignment.target == blocker_ref
            and assignment.source in attacking_source_refs
            and assignment.amount > 0
        ]
        assigned_amount = sum(assignment.amount for assignment in assigned)
        lethal = (
            any(
                deathtouch_rules.deathtouch_assignment_is_lethal(
                    source=assignment.source,
                    amount=assignment.amount,
                    deathtouch_sources=deathtouch_source_refs,
                )
                for assignment in assigned
            )
            or state.marked_damage + assigned_amount >= state.toughness
        )
        if not lethal:
            needed = max(0, state.toughness - state.marked_damage)
            return (
                f"{attacker_ref} cannot assign combat damage to "
                f"{spill_target} until {blocker_ref} has lethal damage "
                f"assigned (needs {needed}, has {assigned_amount})"
            )
    if destinations and destinations.controller_target in spills:
        assigned = sum(
            row.amount for row in assignments
            if row.source in attacking_source_refs and row.target == spill_target
        )
        if destinations.loyalty is None or assigned < destinations.loyalty:
            return (
                f"{attacker_ref} cannot assign combat damage to "
                f"{destinations.controller_target} until {spill_target} has "
                f"damage equal to loyalty assigned (needs {destinations.loyalty}, has {assigned})"
            )
    return None


__all__ = ["TrampleDestinations", "trample_assignment_error"]

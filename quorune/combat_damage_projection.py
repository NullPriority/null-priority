from __future__ import annotations

from .combat_damage_assignment import (
    build_combat_damage_assignment_proposal,
    CombatDamageAssignmentProposal,
)
from .combat_damage_snapshot import (
    build_combat_damage_snapshot,
    CombatDamageQuery,
)


def project_combat_damage_assignment(
    query: CombatDamageQuery,
    seat: str,
) -> CombatDamageAssignmentProposal:
    """Project authoritative combat state into an immutable CR 510 proposal."""

    return build_combat_damage_assignment_proposal(
        seat=seat,
        snapshot=build_combat_damage_snapshot(query),
    )


def present_damage_assignments(proposal: CombatDamageAssignmentProposal, actions: list[dict]) -> None:
    """Annotate the pilot's copy only. Keep recorded offers and commands intact."""
    for action in actions:
        if action.get("action") != "assign_damage":
            continue
        for field in action.get("form", {}).get("fields", ()):
            if field.get("control") != "damage_assignments":
                continue
            combat = field["combat"]
            if combat.get("damage_sources") != proposal.projected_options():
                continue
            fixed, suggested = damage_assignment_defaults(proposal)
            combat["fixed_sources"] = fixed
            field["default"] = suggested


def damage_assignment_defaults(proposal: CombatDamageAssignmentProposal) -> tuple[list[str], list[dict]]:
    """Suggest lethal then excess, without assuming the player must maximize spill."""
    trample = {spec.attacker: spec for spec in proposal.trample_sources}
    optional = {spec.attacker for spec in proposal.as_unblocked_sources}
    fixed = []
    suggested = []
    for source in proposal.sources:
        ref, power, targets = source.source, source.power, source.targets
        if not power or not targets:
            fixed.append(ref)
            continue
        spec = trample.get(ref)
        if len(targets) == 1 and (ref not in optional or spec):
            fixed.append(ref)
        if not spec:
            suggested.append({"source": ref, "target": targets[0], "amount": power})
            continue
        remaining = power
        for blocker, state in spec.blockers:
            lethal = max(0, state.toughness - state.marked_damage)
            if ref in proposal.deathtouch_sources:
                lethal = min(1, lethal)
            # With one blocker the only alternative to assigning everything
            # to it is spilling at least one point. Every other attacker may
            # contribute lethal, even if that isn't its suggested assignment.
            if len(spec.blockers) == 1 and ref not in optional and power <= lethal:
                others = [other for other in proposal.sources if other.source != ref
                          and other.source in proposal.attacking_sources
                          and other.power and blocker in other.targets]
                if (not any(other.source in proposal.deathtouch_sources for other in others)
                        and power + sum(other.power for other in others) <= state.toughness - state.marked_damage):
                    fixed.append(ref)
            amount = min(remaining, lethal)
            if amount:
                suggested.append({"source": ref, "target": blocker, "amount": amount})
                remaining -= amount
        if remaining:
            suggested.append({"source": ref, "target": spec.spill_target, "amount": remaining})
    return fixed, [assignment.to_dict() for assignment in proposal.validate(suggested)]


__all__ = ["project_combat_damage_assignment", "present_damage_assignments", "damage_assignment_defaults"]

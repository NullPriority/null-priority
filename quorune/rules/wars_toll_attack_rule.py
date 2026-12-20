from __future__ import annotations

"""Opponent conditional all-or-nothing attack requirement (War's Toll).

Rule text:
    "If a creature an opponent controls attacks, all creatures that opponent
    controls attack if able."

Under CR 508.1d, this is a conditional per-opponent requirement:
- If an opponent declares zero attacking creatures, no requirement is imposed.
- If an opponent declares at least one attacking creature, every other
  eligible creature that opponent controls (not tapped, not summoning sick,
  no defender/prohibition preventing attack) must also attack if it can do so
  without violating any inviolable restriction or paying an un-elected cost.
- The source's controller and teammates (CR 805/810) are unaffected, and
  multiple opponents are evaluated independently.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..combat_constraints import (
    DeclarationProblem,
    DeclarationSearchLimitError,
    DeclarationSelection,
    selected_options,
)
from ..team import TeamLedger
from .rdup_6_common import (
    combat_attack_requirement_node,
    matches_normalized_rule_line,
    source_has_trusted_battlefield_capability,
)

WARS_TOLL_ATTACK_CAPABILITY = "combat.requirement.opponent_all_or_nothing_attack"
WARS_TOLL_ATTACK_TEMPLATE = "opponent-all-or-nothing-attack-v1"
WARS_TOLL_ATTACK_EVENT = "combat.declaration.requirement"
WARS_TOLL_ATTACK_EFFECT = {"op": "opponent_all_or_nothing_attack", "version": 1}
WARS_TOLL_ATTACK_DEPENDENCIES = (
    WARS_TOLL_ATTACK_CAPABILITY,
    "combat.declaration.typed_components",
)
_WARS_TOLL_ATTACK_TEXT = (
    "if a creature an opponent controls attacks, "
    "all creatures that opponent controls attack if able."
)


def matches_wars_toll_attack_line(material_line: str) -> bool:
    """Return whether ``material_line`` matches the exact War's Toll attack sentence."""
    return matches_normalized_rule_line(material_line, _WARS_TOLL_ATTACK_TEXT)


def wars_toll_attack_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
):
    """Build the typed static-ability OracleNode for War's Toll ``front:n2``."""
    return combat_attack_requirement_node(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        expected_text=_WARS_TOLL_ATTACK_TEXT,
        dependencies=WARS_TOLL_ATTACK_DEPENDENCIES,
        reason=(
            "Opponent conditional all-or-nothing attack requirement depends "
            "on untrusted capability contracts"
        ),
        template_id=WARS_TOLL_ATTACK_TEMPLATE,
        event=WARS_TOLL_ATTACK_EVENT,
        effect=WARS_TOLL_ATTACK_EFFECT,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )


@dataclass(frozen=True, slots=True)
class ConditionalAllOrNothingAttackGroup:
    """One opponent's set of eligible attackers bound by an all-or-nothing rule."""

    group_id: str
    source_logical_object_id: str
    source_controller: str
    attacking_player: str
    variables: tuple[str, ...]
    label: str = ""

    def __post_init__(self) -> None:
        if type(self.group_id) is not str or not self.group_id:
            raise ValueError("group_id must be a non-empty string")
        if type(self.source_logical_object_id) is not str or not self.source_logical_object_id:
            raise ValueError("source_logical_object_id must be a non-empty string")
        if type(self.source_controller) is not str or not self.source_controller:
            raise ValueError("source_controller must be a non-empty string")
        if type(self.attacking_player) is not str or not self.attacking_player:
            raise ValueError("attacking_player must be a non-empty string")
        if self.attacking_player == self.source_controller:
            raise ValueError("attacking_player must be an opponent of source_controller")
        if not self.variables or any(type(v) is not str or not v for v in self.variables):
            raise ValueError("variables must be non-empty strings")
        if len(set(self.variables)) != len(self.variables):
            raise ValueError("variables must be unique")

    def is_active(self, declaration: Mapping[str, DeclarationSelection]) -> bool:
        return any(variable in declaration for variable in self.variables)

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.group_id,
            "kind": "conditional_all_or_nothing_attack",
            "source_logical_object_id": self.source_logical_object_id,
            "source_controller": self.source_controller,
            "attacking_player": self.attacking_player,
            "variables": list(self.variables),
            "label": self.label,
        }


def wars_toll_attack_groups(
    host: Any,
    attacking_seats: Sequence[str],
    *,
    domains: Mapping[str, Sequence[str]],
    active_seats: Sequence[str],
) -> tuple[ConditionalAllOrNothingAttackGroup, ...]:
    """Emit one independent conditional all-or-nothing group per (source, opponent)."""
    if not domains:
        return ()
    ledger = TeamLedger.read(host.state)
    by_ref = {
        card.ref: card
        for card in host.state.cards.values()
        if card.zone == "battlefield" and not card.phased_out
    }
    sources = sorted(
        (card for card in by_ref.values()),
        key=lambda card: card.ref,
    )
    active_seat_set = set(active_seats)
    result: list[ConditionalAllOrNothingAttackGroup] = []
    for source in sources:
        controller = source.controller
        if controller not in active_seat_set or not source_has_trusted_battlefield_capability(
            host, source, event=WARS_TOLL_ATTACK_EVENT, capability=WARS_TOLL_ATTACK_CAPABILITY,
        ):
            continue
        for seat in attacking_seats:
            if not ledger.are_opponents(controller, seat):
                continue
            variables = tuple(
                sorted(
                    variable
                    for variable in domains
                    if (card := by_ref.get(variable)) is not None
                    and card.controller == seat
                )
            )
            if len(variables) < 2:
                continue
            result.append(
                ConditionalAllOrNothingAttackGroup(
                    group_id=f"wars-toll:{source.logical_object_id}:{seat}",
                    source_logical_object_id=source.logical_object_id,
                    source_controller=controller,
                    attacking_player=seat,
                    variables=variables,
                    label=(
                        f"If a creature {seat} controls attacks, all creatures "
                        f"{seat} controls attack if able."
                    ),
                )
            )
    return tuple(result)


def _find_legal_extension(
    problem: DeclarationProblem,
    canonical: Mapping[str, DeclarationSelection],
    free_domains: Mapping[str, tuple[str, ...]],
    free_candidates: Sequence[str],
) -> str | None:
    """Return a witness variable if a legal non-empty free extension exists."""
    # Fast O(n) check: adding any single free candidate legally violates all-or-nothing.
    for candidate in free_candidates:
        for option in free_domains[candidate]:
            trial = dict(canonical)
            trial[candidate] = option
            if not problem.restriction_errors(trial):
                return candidate

    # Minimum-* restrictions (e.g. mutually-dependent "can't attack alone" pairs)
    # may only become satisfied when adding two or more candidates together.
    if not any(restriction.kind.startswith("minimum_") for restriction in problem.restrictions):
        return None

    states = 0
    trial = dict(canonical)

    def search(index: int, added: int) -> str | None:
        nonlocal states
        states += 1
        if states > problem.max_search_states:
            raise DeclarationSearchLimitError(
                "Conditional all-or-nothing attack check exceeded "
                f"{problem.max_search_states} states"
            )
        if index == len(free_candidates):
            if added > 0 and not problem.restriction_errors(trial):
                for candidate in free_candidates:
                    if candidate in trial:
                        return candidate
            return None

        candidate = free_candidates[index]
        for option in free_domains[candidate]:
            trial[candidate] = option
            witness = search(index + 1, added + 1)
            if witness is not None:
                return witness
        trial.pop(candidate, None)
        return search(index + 1, added)

    return search(0, 0)


def evaluate_conditional_all_or_nothing_attack(
    problem: DeclarationProblem,
    declaration: Mapping[str, DeclarationSelection],
    groups: Sequence[ConditionalAllOrNothingAttackGroup],
) -> tuple[str, ...]:
    """Return CR 508.1d violation messages for conditional all-or-nothing groups."""
    if not groups:
        return ()
    canonical = problem.canonical_declaration(declaration)
    enabled_costed_options = frozenset(
        (variable, option)
        for variable, value in canonical.items()
        for option in selected_options(value)
        if (variable, option) in problem.costed_options
    )
    free_domains = {
        variable: tuple(
            option
            for option in dict.fromkeys(problem.domains[variable])
            if (variable, option) not in problem.costed_options
            or (variable, option) in enabled_costed_options
        )
        for variable in problem.domains
    }
    errors: list[str] = []
    for group in groups:
        group_vars = tuple(
            variable for variable in dict.fromkeys(group.variables) if variable in problem.domains
        )
        if not any(variable in canonical for variable in group_vars):
            continue
        free_candidates = [
            variable
            for variable in group_vars
            if variable not in canonical and free_domains.get(variable)
        ]
        if not free_candidates:
            continue
        if not problem.restrictions:
            errors.append(
                group.label
                or (
                    f"If a creature {group.attacking_player} controls attacks, "
                    f"all creatures {group.attacking_player} controls must attack if able "
                    f"({free_candidates[0]} can still attack)."
                )
            )
            continue
        witness = _find_legal_extension(problem, canonical, free_domains, free_candidates)
        if witness is not None:
            errors.append(
                group.label
                or (
                    f"If a creature {group.attacking_player} controls attacks, "
                    f"all creatures {group.attacking_player} controls must attack if able "
                    f"({witness} can still attack)."
                )
            )
    return tuple(errors)


__all__ = [
    "ConditionalAllOrNothingAttackGroup",
    "WARS_TOLL_ATTACK_CAPABILITY",
    "WARS_TOLL_ATTACK_DEPENDENCIES",
    "WARS_TOLL_ATTACK_EFFECT",
    "WARS_TOLL_ATTACK_EVENT",
    "WARS_TOLL_ATTACK_TEMPLATE",
    "evaluate_conditional_all_or_nothing_attack",
    "matches_wars_toll_attack_line",
    "wars_toll_attack_groups",
    "wars_toll_attack_node",
]

"""Choice, validation, and runtime resolution helpers for Master Warcraft (#130).

Handles:
- Recording attack + block controller overrides for the current turn with a shared
  monotonic timestamp.
- Building delegated offer payloads for attacker and blocker declarations.
- Validating attacker-selection submissions (keeping defender assignment separate,
  per Master Warcraft's ruling: the attacking player still chooses which player,
  planeswalker, or battle each creature attacks).
- Validating blocker-assignment submissions (free choice of which creatures block
  and how they block, without adding any forced-block requirement).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..rules.master_warcraft import (
    attack_override_chooser,
    can_cast_before_attackers_declared,
    effective_block_chooser,
    record_override,
)


@dataclass(frozen=True, slots=True)
class AttackOverrideSelection:
    """Validated set of creature refs chosen by the Master Warcraft controller."""

    chooser: str
    attacking_seat: str
    chosen_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BlockOverrideSelection:
    """Validated blocker-to-attacker mapping chosen by the Master Warcraft controller."""

    chooser: str
    defending_seat: str
    blocks: dict[str, tuple[str, ...]]


def _next_timestamp(host: Any) -> int:
    fn = getattr(host, "_next_zone_timestamp", None)
    if callable(fn):
        return int(fn())
    state = host.state
    current = getattr(state, "_mw_seq", 0) + 1
    setattr(state, "_mw_seq", current)
    return current


def resolve_master_warcraft(
    host: Any,
    *,
    actor: str,
    source_object_id: str,
    reason: str = "master_warcraft",
) -> dict[str, Any]:
    """Apply Master Warcraft's attack and block controller overrides for this turn."""
    state = host.state
    if actor not in state.players or not getattr(state.players[actor], "in_game", False):
        raise GameRuleError(f"Master Warcraft controller is not an active player: {actor}")

    timestamp = _next_timestamp(host)
    active_seats = tuple(
        seat for seat, player in state.players.items() if getattr(player, "in_game", False)
    )
    attack_entries = []
    block_entries = []
    for seat in active_seats:
        attack_entries.append(
            record_override(
                state,
                affected_seat=seat,
                scope="attack",
                chooser=actor,
                timestamp=timestamp,
                source_object_id=source_object_id,
            )
        )
        block_entries.append(
            record_override(
                state,
                affected_seat=seat,
                scope="block",
                chooser=actor,
                timestamp=timestamp,
                source_object_id=source_object_id,
            )
        )

    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            "combat.master_warcraft",
            f"{actor} chooses which creatures attack and block this turn.",
            {
                "player": actor,
                "timestamp": timestamp,
                "affected_seats": list(active_seats),
                "source_object_id": source_object_id,
                "reason": reason,
            },
            changed_players=list(active_seats),
        )

    return {
        "chooser": actor,
        "timestamp": timestamp,
        "affected_seats": active_seats,
        "attack_overrides": tuple(entry.to_dict() for entry in attack_entries),
        "block_overrides": tuple(entry.to_dict() for entry in block_entries),
    }


def build_attack_override_offer(
    state: Any,
    *,
    attacking_seat: str,
    legal_candidate_refs: Sequence[str],
    required_refs: Iterable[str] = (),
) -> dict[str, Any]:
    """Build the offer payload for ``_issue_attackers`` when attack choice is overridden.

    Note: defenders (player/planeswalker/battle) are intentionally NOT in this offer;
    per Master Warcraft's ruling, the attacking player still chooses what each chosen
    creature attacks after the chooser selects which creatures attack.
    """
    chooser = attack_override_chooser(state, attacking_seat)
    return {
        "kind": "combat.attackers.override",
        "chooser": chooser,
        "attacking_seat": attacking_seat,
        "candidates": list(legal_candidate_refs),
        "required_refs": sorted(set(required_refs)),
        "chooser_picks_defenders": False,
    }


def validate_attack_override_submission(
    state: Any,
    *,
    chooser: str,
    attacking_seat: str,
    chosen_refs: Sequence[str],
    legal_candidate_refs: Iterable[str],
    required_refs: Iterable[str] = (),
    defender_assignments: Mapping[str, Any] | None = None,
) -> AttackOverrideSelection:
    """Validate the Master Warcraft controller's choice of attacking creatures."""
    expected_chooser = attack_override_chooser(state, attacking_seat)
    if chooser != expected_chooser:
        raise GameRuleError(
            f"Seat {chooser} is not the active attack chooser for {attacking_seat} "
            f"(expected {expected_chooser})"
        )
    if defender_assignments:
        raise GameRuleError(
            "Master Warcraft chooser may not assign which player, planeswalker, or battle "
            "each creature attacks; the attacking player chooses that as normal"
        )
    if not isinstance(chosen_refs, (list, tuple)):
        raise GameRuleError("Attack override submission must be a list or tuple of creature refs")
    if any(type(ref) is not str or not ref for ref in chosen_refs):
        raise GameRuleError("Attack override creature refs must be non-empty strings")
    if len(set(chosen_refs)) != len(chosen_refs):
        raise GameRuleError("Duplicate creature ref in attack override submission")

    legal_set = set(legal_candidate_refs)
    illegal = [ref for ref in chosen_refs if ref not in legal_set]
    if illegal:
        raise GameRuleError(f"Illegal attacking creature(s) chosen: {illegal}")

    chosen_set = set(chosen_refs)
    missing_required = sorted(set(required_refs) - chosen_set)
    if missing_required:
        raise GameRuleError(
            f"Attack override must include required attacker(s): {missing_required}"
        )

    return AttackOverrideSelection(
        chooser=chooser,
        attacking_seat=attacking_seat,
        chosen_refs=tuple(chosen_refs),
    )


def build_block_override_offer(
    state: Any,
    *,
    defending_seat: str,
    legal_blocks: Mapping[str, Sequence[str]],
    minimum_blockers: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build the offer payload for ``_issue_next_blocker`` when block choice is overridden."""
    chooser = effective_block_chooser(state, defending_seat)
    return {
        "kind": "combat.blockers.override",
        "chooser": chooser,
        "defending_seat": defending_seat,
        "blockers": list(legal_blocks),
        "legal_blocks": {blocker: list(opts) for blocker, opts in legal_blocks.items()},
        "minimum_blockers": dict(minimum_blockers or {}),
        "adds_forced_block_requirement": False,
    }


def validate_block_override_submission(
    state: Any,
    *,
    chooser: str,
    defending_seat: str,
    blocks: Mapping[str, Sequence[str]],
    legal_blocks: Mapping[str, Iterable[str]],
    required_blockers: Iterable[str] = (),
) -> BlockOverrideSelection:
    """Validate the Master Warcraft controller's choice of blockers and blocking assignments."""
    expected_chooser = effective_block_chooser(state, defending_seat)
    if chooser != expected_chooser:
        raise GameRuleError(
            f"Seat {chooser} is not the active block chooser for {defending_seat} "
            f"(expected {expected_chooser})"
        )
    if not isinstance(blocks, Mapping):
        raise GameRuleError("Block override submission must be a mapping of blocker -> attackers")

    canonical: dict[str, tuple[str, ...]] = {}
    for blocker_ref, attacker_refs in blocks.items():
        if type(blocker_ref) is not str or blocker_ref not in legal_blocks:
            raise GameRuleError(f"Illegal blocker ref in block override: {blocker_ref}")
        if not isinstance(attacker_refs, (list, tuple)):
            raise GameRuleError(f"Blocked attacker list for {blocker_ref} must be a sequence")
        if any(type(a) is not str or not a for a in attacker_refs):
            raise GameRuleError(f"Invalid attacker ref in block override for {blocker_ref}")
        if len(set(attacker_refs)) != len(attacker_refs):
            raise GameRuleError(f"Duplicate attacker assignment for blocker {blocker_ref}")
        allowed = set(legal_blocks[blocker_ref])
        illegal_targets = [a for a in attacker_refs if a not in allowed]
        if illegal_targets:
            raise GameRuleError(
                f"Blocker {blocker_ref} cannot legally block: {illegal_targets}"
            )
        if attacker_refs:
            canonical[blocker_ref] = tuple(attacker_refs)

    missing_required = sorted(set(required_blockers) - set(canonical))
    if missing_required:
        raise GameRuleError(
            f"Block override must assign required blocker(s): {missing_required}"
        )

    return BlockOverrideSelection(
        chooser=chooser,
        defending_seat=defending_seat,
        blocks=canonical,
    )


def assert_castable_now(state: Any) -> None:
    """Raise GameRuleError if Master Warcraft cannot be cast at the current step."""
    if not can_cast_before_attackers_declared(state):
        raise GameRuleError(
            f"Master Warcraft can only be cast before attackers are declared (step={getattr(state, 'step', None)!r})"
        )

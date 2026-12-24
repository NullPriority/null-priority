from __future__ import annotations

"""Shared current-object validation for ordinary and multiple block declarations."""

from collections.abc import Mapping
from ..combat_relationship_state import eligible_combat_role
from .team_combat import TeamCombat
from .block_capacity import current_block_capacity
from .block_as_though import blocker_tap_allows_block
from ..errors import GameRuleError


def committed_block_mapping(host, assignments):
    grouped={}
    for assignment in assignments:
        blocker=host.state.cards[assignment.blocker_object_id].ref
        attacker=host.state.cards[assignment.attacker_object_id].ref
        grouped.setdefault(blocker,[]).append(attacker)
    return {blocker:refs[0] if len(refs)==1 else sorted(refs) for blocker,refs in grouped.items()}


def validate_block_assignments(host, defender, raw):
    """Check proposed edges before the engine's declaration-wide solver.

    A team relationship changes which attacks a blocker can defend against.
    It never authorizes a seat to control a teammate's cards or pay their costs.
    """
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise GameRuleError("Block declaration must map blocker references to attacker references")
    eligible = TeamCombat.read(host).blockable_attackers(host, defender)
    chosen = []
    canonical = {}
    seen = set()
    for blocker_value, attacker_values in raw.items():
        if type(blocker_value) is not str:
            raise GameRuleError("Blocker reference must be a string")
        blocker = host._resolve_object(
            defender, blocker_value, zones={"battlefield"}, controlled_only=True,
        )
        if blocker.object_id in seen:
            raise GameRuleError("A blocker may have only one assignment group")
        seen.add(blocker.object_id)
        values = (tuple(attacker_values) if isinstance(attacker_values, (list, tuple))
                  else (attacker_values,))
        if not values or any(type(v) is not str or not v for v in values):
            raise GameRuleError("Block assignments require nonempty attacker references")
        if not eligible_combat_role(host, blocker) or not blocker_tap_allows_block(host, blocker):
            raise GameRuleError(f"{blocker.ref} cannot block")
        attacker_ids = set()
        attackers = []
        for value in values:
            attacker = host._resolve_object(defender, value, zones={"battlefield"})
            if attacker.object_id in attacker_ids:
                raise GameRuleError("A blocker-attacker pair may appear only once")
            attacker_ids.add(attacker.object_id)
            if attacker.object_id not in eligible:
                raise GameRuleError(f"{attacker.ref} is not attacking {defender} or their side")
            attackers.append(attacker)
        capacity = current_block_capacity(host, blocker, eligible_attackers=len(eligible))
        if len(values) > capacity:
            raise GameRuleError(f"{blocker.ref} can block at most {capacity} attackers")
        references = []
        for attacker in attackers:
            legal, reason = host._can_block(attacker, blocker)
            if not legal:
                raise GameRuleError(f"{blocker.ref} cannot block {attacker.ref}: {reason}")
            chosen.append((blocker, attacker))
            references.append(attacker.ref)
        canonical[blocker.ref] = references[0] if len(references) == 1 else tuple(sorted(references))
    chosen.sort(key=lambda pair: (pair[1].ref, pair[0].ref, pair[1].object_id, pair[0].object_id))
    return chosen, canonical

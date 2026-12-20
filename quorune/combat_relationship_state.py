from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from .model import CombatState


class CombatRelationshipStateError(ValueError):
    """A combat relationship mutation request is malformed."""


def commit_blocking_requirement(combat,*,requirement):
    from .blocking_requirement_model import ResolvedBlockingRequirement
    if not isinstance(requirement,ResolvedBlockingRequirement):raise CombatRelationshipStateError('Blocking requirement must be typed')
    if any(v.requirement_id==requirement.requirement_id for v in combat.blocking_requirements):
        raise CombatRelationshipStateError('Blocking requirement is already committed')
    combat.blocking_requirements=(*combat.blocking_requirements,requirement)


def commit_combat_attack_requirements(combat: CombatState, *, subjects):
    from .temporary_attack_requirement_model import normalize_combat_attack_requirements

    if combat.attackers_declared:
        raise CombatRelationshipStateError("Current combat attack requirements need the open declaration window")
    combat.attack_requirements = normalize_combat_attack_requirements((*combat.attack_requirements, *subjects))


@dataclass(frozen=True, slots=True)
class CombatRelationshipRemoval:
    was_attacker: bool
    removed_as_blocker: bool


@dataclass(frozen=True, slots=True)
class BlockDeclarationAssignment:
    """One validated ordinary blocker relationship ready to commit."""

    blocker_object_id: str
    attacker_object_id: str

    def __post_init__(self) -> None:
        for field in ("blocker_object_id", "attacker_object_id"):
            value = getattr(self, field)
            if type(value) is not str or not value:
                raise CombatRelationshipStateError(
                    "Block declaration identities must be nonempty strings"
                )
        if self.blocker_object_id == self.attacker_object_id:
            raise CombatRelationshipStateError(
                "A creature cannot block itself"
            )


@dataclass(frozen=True, slots=True)
class AttackDeclarationAssignment:
    """One validated declared attacker and its public recipient context."""

    attacker_object_id: str
    target: str
    target_kind: str
    defending_player: str
    target_logical_object_id: str | None = None

    def __post_init__(self) -> None:
        for field in (
            "attacker_object_id",
            "target",
            "target_kind",
            "defending_player",
        ):
            if type(getattr(self, field)) is not str or not getattr(self, field):
                raise CombatRelationshipStateError(
                    "Attack declaration values must be nonempty strings"
                )
        if self.target_kind not in {"player", "planeswalker", "battle"}:
            raise CombatRelationshipStateError(
                "Attack declaration target kind is unsupported"
            )
        if self.target_kind == "player":
            if self.target != self.defending_player:
                raise CombatRelationshipStateError(
                    "A player attack target must be its defending player"
                )
            if self.target_logical_object_id is not None:
                raise CombatRelationshipStateError(
                    "Player attack targets have no logical object identity"
                )
        elif (
            type(self.target_logical_object_id) is not str
            or not self.target_logical_object_id
        ):
            raise CombatRelationshipStateError(
                "Permanent attack targets require logical object identity"
            )

    @property
    def target_context(self) -> dict[str, str]:
        value = {
            "target": self.target,
            "kind": self.target_kind,
            "defending_player": self.defending_player,
        }
        if self.target_logical_object_id is not None:
            value["logical_object_id"] = self.target_logical_object_id
        return value


def eligible_combat_types(host: Any, type_line: str) -> bool:
    """Evaluate prospective and committed characteristics with the same type guard."""
    types = host._type_parts(type_line)[0]
    return "creature" in types and "battle" not in types


def eligible_combat_role(host: Any, card: Any, *, effective: Mapping[str, Any] | None = None) -> bool:
    """CR 506.3a/f/g. Use the permanent's characteristics after entry."""
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    if effective is None:
        effective = host._effective_card_data(card)
    return eligible_combat_types(host, str(effective.get("type_line") or ""))


@dataclass(frozen=True, slots=True)
class CombatCounts:
    """Snapshot either committed declarations or current relationships (CR 506.5–6)."""

    attackers: int
    blockers: int
    direct: tuple[tuple[str, int], ...]

    def direct_count(self, player: str) -> int:
        return dict(self.direct).get(player, 0)

    def attacks_player_alone(self, combat: CombatState, card: Any, player: str) -> bool:
        return (current_attacker(combat, card) and card.attacking == player
                and combat.attack_target_context.get(card.object_id, {}).get("kind") == "player"
                and self.direct_count(player) == 1)

    @classmethod
    def _snapshot(
        cls, attackers: int, blocker_ids: Iterable[str], direct_targets: Iterable[str],
    ) -> CombatCounts:
        from collections import Counter

        return cls(attackers, len(set(blocker_ids)), tuple(sorted(Counter(direct_targets).items())))

    @classmethod
    def from_assignments(
        cls, attacks: Sequence[AttackDeclarationAssignment], blocks: Sequence[BlockDeclarationAssignment],
        *, previous_blockers: Iterable[str] = (),
    ) -> CombatCounts:
        if len({row.attacker_object_id for row in attacks}) != len(attacks):
            raise CombatRelationshipStateError("Duplicate attacker in combat snapshot")
        return cls._snapshot(
            len(attacks), (*previous_blockers, *(row.blocker_object_id for row in blocks)),
            (row.target for row in attacks if row.target_kind == "player"),
        )

    @classmethod
    def live(cls, combat: CombatState) -> CombatCounts:
        # Legacy edges without recipient context still count toward global
        # solitude. Never infer a direct attack from a permanent's defender.
        return cls._snapshot(
            len(combat.attackers),
            combat.blocker_object_ids(),
            (target for oid, target in combat.attackers.items()
             if combat.attack_target_context.get(oid, {}).get("kind") == "player"),
        )


def _controllers(controller: Any, *, attacking: bool) -> tuple[str, ...]:
    from .rules.team_combat import TeamCombat

    if type(controller) is str and controller:
        return (controller,)
    if isinstance(controller, TeamCombat) and controller.valid_groups():
        return controller.attacking if attacking else controller.defending
    label = "Attack" if attacking else "Block"
    raise CombatRelationshipStateError(f"{label} declaration controller must be a nonempty string")


def permanent_recipient_kind(host: Any, context: Mapping[str, str]) -> str | None:
    """Resolve one continuous attacked role without mutating a damage query."""
    defender = context.get("defending_player")
    if context.get("detached") or defender not in host.active_seats:
        return None
    card = next((item for item in host.state.cards.values()
                 if item.ref == context.get("target") and item.zone == "battlefield"
                 and not item.phased_out), None)
    if card is None or context.get("logical_object_id", card.logical_object_id) != card.logical_object_id:
        return None
    types = host._effective_type_parts(card)[0]
    if context.get("kind") == "battle":
        if context.get("battle_controller", card.controller) != card.controller:
            return None
        if "battle" in types:
            return "battle" if card.battle_protector == defender else None
        # A simultaneous protector change must not survive a dual role
        # transition. Loss of the battle type itself may clear the field.
        if card.battle_protector not in (None, defender):
            return None
        if not context.get("dual"):
            return None
    elif context.get("kind") != "planeswalker":
        return None
    if "planeswalker" in types and card.controller == defender:
        if "battle" in types:
            return "battle" if card.battle_protector == defender else None
        return "planeswalker"
    return None


def stabilize_attack_recipients(host: Any) -> bool:
    """Persist CR 506.4 loss independently of creature roles and blocker edges."""
    combat = host.state.combat
    changed = False
    for oid, target in combat.attackers.items():
        context = combat.attack_target_context.get(oid)
        if not context or context.get("kind") == "player" or context.get("detached"):
            continue
        kind = permanent_recipient_kind(host, context) if target == context.get("target") else None
        if kind is None:
            context["detached"] = "yes"
            changed = True
        elif kind != context["kind"]:
            context["kind"] = kind
            context.pop("dual", None)
            changed = True
        if kind == "battle":
            battle = next(card for card in host.state.cards.values() if card.ref == target)
            if "battle_controller" not in context:
                context["battle_controller"] = battle.controller
                changed = True
            dual = "planeswalker" in host._effective_type_parts(battle)[0]
            if dual != bool(context.get("dual")):
                if dual:
                    context["dual"] = "yes"
                else:
                    context.pop("dual", None)
                changed = True
    return changed


def _write_attack(combat: CombatState, cards: Mapping[str, Any], assignment: AttackDeclarationAssignment) -> None:
    oid = assignment.attacker_object_id
    card = cards[oid]
    context = assignment.target_context
    logical = getattr(card, "logical_object_id", None)
    if logical:
        combat.last_attacks[oid] = {"attacker": logical, **context}
    if assignment.target_kind == "battle":
        target = next((c for c in cards.values()
                       if getattr(c, "logical_object_id", None) == assignment.target_logical_object_id
                       and getattr(c, "ref", None) == assignment.target), None)
        if target is not None:
            context["battle_controller"] = target.controller
    card.attacking = assignment.target
    combat.attackers[oid] = assignment.target
    combat.attack_target_context[oid] = context


def consistent_attack_recipient(oid, target, context):
    """Check the sealed relationship separately from current target legality."""
    if not isinstance(context, Mapping) or context.get("target") != target:
        return False
    try:
        AttackDeclarationAssignment(
            oid, target, context.get("kind"), context.get("defending_player"),
            context.get("logical_object_id"),
        )
    except CombatRelationshipStateError:
        return False
    return True


def sealed_attack_recipient(host, oid, target, context):
    """Cross-check the last edge without reinterpreting a detached target."""
    if not consistent_attack_recipient(oid, target, context):
        return False
    return _matches_attack_history(host.state.combat, host.state.cards, oid, target, context)


def _matches_attack_history(combat, cards, oid, target, context):
    previous = combat.last_attacks.get(oid)
    if previous is None:
        return True
    card = cards.get(oid)
    # A dual permanent can change kind while retaining the same identity.
    return (card is not None and card.object_id == oid and consistent_attack_recipient(oid, target, previous)
            and bool(previous.get("attacker")) and previous["attacker"] == card.logical_object_id
            and previous["defending_player"] == context["defending_player"]
            and previous.get("logical_object_id") == context.get("logical_object_id"))


def previous_defender(host: Any, oid: str, target: str) -> str | None:
    previous = host.state.combat.last_attacks.get(oid)
    card = host.state.cards.get(oid)
    if not consistent_attack_recipient(oid, target, previous) or card is None:
        return None
    if card.object_id != oid or not _matches_attack_history(host.state.combat, host.state.cards, oid, target, previous):
        return None
    defender = previous["defending_player"]
    return defender if defender in host.state.players else None


def live_reselection_source(host, oid, identity):
    """Use the same surviving attack edge at choice and resolution."""
    card = host.state.cards.get(oid)
    combat = host.state.combat
    if (current_attacker(combat, card) and card.object_id == oid
            and card.logical_object_id == identity and card.controller in host.active_seats
            and eligible_combat_role(host, card)
            and sealed_attack_recipient(host, oid, card.attacking,
                                        combat.attack_target_context.get(oid))):
        return card
    return None


def reselect_attack(host: Any, assignment: AttackDeclarationAssignment, *,
                    attacker_logical_id: str, actor: str, effect_controller: str) -> None:
    """CR 508.7. Apply an authorized effect choice to one existing edge."""
    from .team import TeamLedger

    if (not isinstance(assignment, AttackDeclarationAssignment)
            or type(attacker_logical_id) is not str or not attacker_logical_id
            or actor != effect_controller or actor not in host.active_seats):
        raise CombatRelationshipStateError("Invalid attack reselection choice")
    combat = host.state.combat
    card = live_reselection_source(host, assignment.attacker_object_id, attacker_logical_id)
    if (card is None
            or assignment.defending_player not in host.active_seats
            or not TeamLedger.read(host.state).are_opponents(card.controller, assignment.defending_player)
            or host._attack_target_details(card.controller, assignment.target) != assignment.target_context):
        raise CombatRelationshipStateError("Stale attacker or illegal attack recipient")
    from .rules.team_combat import TeamCombat

    sides = TeamCombat.read(host)
    if assignment.defending_player not in sides.reachable_defenders(host, card.controller):
        raise CombatRelationshipStateError("Attacker lost its combat role")
    _write_attack(combat, host.state.cards, assignment)


def attacking_player_candidates(host: Any, blocker: Any) -> tuple[str, ...]:
    """CR 805.10c. Return every applicable controller in turn order."""
    combat = host.state.combat
    if not current_blocker(combat, blocker) or host.state.cards.get(blocker.object_id) is not blocker:
        return ()
    controllers = set()
    for oid, ids in combat.blockers.items():
        if blocker.object_id not in ids:
            continue
        attacker = host.state.cards.get(oid)
        if (not current_attacker(combat, attacker) or attacker.object_id != oid
                or attacker.controller not in host.active_seats):
            return ()
        context = combat.attack_target_context.get(oid)
        if context is not None or oid in combat.last_attacks:
            if not sealed_attack_recipient(host, oid, attacker.attacking, context):
                return ()
        controllers.add(attacker.controller)
    return tuple(seat for seat in host.active_seats if seat in controllers)


def commit_attack_declaration(
    combat: CombatState,
    cards: Mapping[str, Any],
    *,
    controller: Any,
    assignments: Sequence[AttackDeclarationAssignment],
    bands: tuple = (),
    preserve_bands: bool = False,
    capture_declared_players: bool = False,
) -> tuple[AttackDeclarationAssignment, ...]:
    """Commit already-validated attackers that survived declaration costs."""

    if not isinstance(combat, CombatState):
        raise CombatRelationshipStateError(
            "Attack declaration commit requires CombatState"
        )
    controllers = _controllers(controller, attacking=True)
    if type(preserve_bands) is not bool or preserve_bands and bands:
        raise CombatRelationshipStateError("An entering attacker cannot declare new attack bands")
    if type(capture_declared_players) is not bool or capture_declared_players and preserve_bands:
        raise CombatRelationshipStateError('Only a normal declaration can capture declared-player history')
    values = tuple(assignments)
    if any(not isinstance(value, AttackDeclarationAssignment) for value in values):
        raise CombatRelationshipStateError(
            "Attack declaration commit requires typed assignments"
        )
    attacker_ids = [value.attacker_object_id for value in values]
    if len(attacker_ids) != len(set(attacker_ids)):
        raise CombatRelationshipStateError(
            "An attacker cannot be committed more than once"
        )
    from .banding_model import AttackBand, normalize_attack_bands
    try:
        bands = normalize_attack_bands(bands)
    except ValueError as exc:
        raise CombatRelationshipStateError(str(exc)) from exc
    by_id = {value.attacker_object_id: value for value in values}
    for band in bands:
        if any(oid not in by_id or oid not in cards or cards[oid].logical_object_id != logical
                for oid, logical in band.members):
            raise CombatRelationshipStateError('Attack bands require current declared incarnations')
        if len({by_id[oid].target for oid, _logical in band.members}) != 1:
            raise CombatRelationshipStateError('An attack band requires a single defender')
    committed: list[AttackDeclarationAssignment] = []
    if type(controller) is not str:
        controller.validate_recipients(
            ((row.target, row.target_kind, row.defending_player, row.target_logical_object_id, True)
             for row in values), CombatRelationshipStateError,
        )
    for assignment in values:
        attacker = cards.get(assignment.attacker_object_id)
        if attacker is None or (type(controller) is not str and attacker.object_id != assignment.attacker_object_id):
            raise CombatRelationshipStateError(
                "A committed attack requires a known attacker"
            )
        if (
            attacker.zone != "battlefield"
            or attacker.controller not in controllers
            or attacker.phased_out
        ):
            continue
        if assignment.attacker_object_id in combat.attackers:
            raise CombatRelationshipStateError(
                "An attacker relationship is already committed"
            )
        committed.append(assignment)

    # The complete batch is validated before the canonical owner performs its
    # first write. This keeps the owner transactional even when it is exercised
    # independently of the engine's command-level rollback boundary.
    if capture_declared_players:
        from .declare_attack_cast_model import DeclaredPlayerAttackFact
        counts = CombatCounts.from_assignments(committed, ())
        combat.declared_player_attacks = DeclaredPlayerAttackFact(tuple(player for player, _ in counts.direct))
    for assignment in committed:
        detached = combat.detached_blocker_ids
        if detached is not None:
            # This object had no current attack when the batch was validated.
            # Its former blockers retain their role, separate from the new attack.
            former = combat.blockers.pop(assignment.attacker_object_id, None)
            if former:
                detached[:] = sorted(set(detached).union(former))
        _write_attack(combat, cards, assignment)
    committed_ids = {value.attacker_object_id for value in committed}
    if not preserve_bands:
        combat.attack_bands = tuple(AttackBand(tuple(value for value in band.members if value[0] in committed_ids))
            for band in bands if any(value[0] in committed_ids for value in band.members))
    return tuple(committed)


def commit_block_declaration(
    combat: CombatState,
    cards: Mapping[str, Any],
    *,
    controller: Any,
    assignments: Sequence[BlockDeclarationAssignment],
) -> tuple[BlockDeclarationAssignment, ...]:
    """Commit one defender's already-validated declaration atomically.

    Selection, restriction, cost, and payment legality remain outside this
    narrow relationship mutation owner. A blocker invalidated during payment
    is omitted exactly as it was at the former engine-owned write boundary.
    """

    if not isinstance(combat, CombatState):
        raise CombatRelationshipStateError(
            "Block declaration commit requires CombatState"
        )
    controllers = _controllers(controller, attacking=False)
    values = tuple(assignments)
    if any(not isinstance(value, BlockDeclarationAssignment) for value in values):
        raise CombatRelationshipStateError(
            "Block declaration commit requires typed assignments"
        )
    pairs = [(value.blocker_object_id,value.attacker_object_id) for value in values]
    if len(pairs) != len(set(pairs)):
        raise CombatRelationshipStateError(
            "A blocker-attacker pair cannot be committed more than once"
        )
    committed: list[BlockDeclarationAssignment] = []
    for assignment in values:
        attacker = cards.get(assignment.attacker_object_id)
        blocker = cards.get(assignment.blocker_object_id)
        if (
            attacker is None
            or assignment.attacker_object_id not in combat.attackers
            or (type(controller) is not str and (
                attacker.controller not in controller.attacking
                or not current_attacker(combat, attacker)
                or attacker.object_id != assignment.attacker_object_id
            ))
        ):
            raise CombatRelationshipStateError(
                "A committed block requires a current attacker"
            )
        if type(controller) is not str and attacker.object_id in combat.last_attacks:
            oid = attacker.object_id
            context = combat.attack_target_context.get(oid)
            if (not consistent_attack_recipient(oid, attacker.attacking, context)
                    or not _matches_attack_history(combat, cards, oid, attacker.attacking, context)):
                raise CombatRelationshipStateError("Shared block requires the declared attacker incarnation")
        if blocker is None or (type(controller) is not str
                               and blocker.object_id != assignment.blocker_object_id):
            raise CombatRelationshipStateError(
                "A committed block requires a known blocker"
            )
        if (
            blocker.zone != "battlefield"
            or blocker.controller not in controllers
            or blocker.phased_out
        ):
            continue
        existing = combat.blockers.get(assignment.attacker_object_id, ())
        if assignment.blocker_object_id in existing:
            raise CombatRelationshipStateError(
                "A blocker relationship is already committed"
            )
        committed.append(assignment)
    for assignment in committed:
        blocker = cards[assignment.blocker_object_id]
        combat.blockers.setdefault(assignment.attacker_object_id, []).append(assignment.blocker_object_id)
        if blocker.blocking is None:
            blocker.blocking = assignment.attacker_object_id
    return tuple(committed)


def current_attacker(combat: CombatState | None, card: Any) -> bool:
    """An attack survives loss of its recipient, but not loss of its own edge."""
    return (
        combat is not None and card is not None and card.zone == "battlefield"
        and not card.phased_out and isinstance(card.attacking, str) and bool(card.attacking)
        and combat.attackers.get(card.object_id) == card.attacking
    )


def current_blocker(combat: CombatState | None, card: Any) -> bool:
    """A detached blocker retains its role even when it has no attacking counterpart."""
    return (
        combat is not None and card is not None and card.zone == "battlefield"
        and not card.phased_out and card.blocking is not None
        and card.object_id in combat.blocker_object_ids()
    )


def is_unblocked_attacker_after_declaration(
    combat: CombatState, card: Any, *, step: str | None = None,
) -> bool:
    # With no attackers at declaration, blockers may have been skipped.
    # A new attacker in end combat still enters unblocked (CR 506.3d).
    return (
        current_attacker(combat, card)
        and (combat.blockers_declared or step in {"combat_damage", "end_combat"})
        and card.object_id not in combat.blockers
    )


def is_blocked_attacker_after_declaration(
    combat: CombatState, card: Any, *, step: str | None = None,
) -> bool:
    """Return whether a current attacker holds blocked status after declaration."""
    return (
        current_attacker(combat, card)
        and (combat.blockers_declared or step in {"combat_damage", "end_combat"})
        and card.object_id in combat.blockers
    )


def commit_blocked_status(
    combat: CombatState, card: Any, *, logical_object_id: str, step: str | None = None,
) -> bool:
    """Record the blocked status without adding a physical blocker assignment."""

    if (not is_unblocked_attacker_after_declaration(combat, card, step=step)
            or card.logical_object_id != logical_object_id):
        return False
    combat.blockers[card.object_id] = []
    return True


def commit_unblocked_status(
    combat: CombatState, card: Any, *, logical_object_id: str, step: str | None = None,
) -> tuple[str, ...] | None:
    """Clear an attacker's blocked status while preserving detached blocker roles (CR 509.1h)."""

    if (not is_blocked_attacker_after_declaration(combat, card, step=step)
            or card.logical_object_id != logical_object_id):
        return None
    former = combat.blockers.pop(card.object_id)
    detached = combat.detached_blocker_ids
    newly_detached: tuple[str, ...] = ()
    if detached is not None and former:
        still_blocking = {
            blocker_id
            for assigned in combat.blockers.values()
            for blocker_id in assigned
        }
        to_detach = [blocker_id for blocker_id in former if blocker_id not in still_blocking]
        if to_detach:
            detached[:] = sorted(set(detached).union(to_detach))
            newly_detached = tuple(sorted(set(to_detach)))
    return newly_detached


def remove_combat_relationships(
    combat: CombatState,
    object_id: str,
) -> CombatRelationshipRemoval:
    """Remove one current combat role while preserving CR 506.4 history."""

    if not isinstance(combat, CombatState):
        raise CombatRelationshipStateError(
            "Combat relationship mutation requires CombatState"
        )
    if not isinstance(object_id, str) or not object_id:
        raise CombatRelationshipStateError(
            "Combat relationship mutation requires an object identity"
        )

    was_attacker = object_id in combat.attackers
    detached = combat.detached_blocker_ids
    removed_as_blocker = False
    if detached is not None and object_id in detached:
        detached.remove(object_id)
        removed_as_blocker = True
    for blocker_ids in combat.blockers.values():
        if object_id not in blocker_ids:
            continue
        blocker_ids[:] = [
            blocker_id
            for blocker_id in blocker_ids
            if blocker_id != object_id
        ]
        removed_as_blocker = True

    if was_attacker:
        # CR 506.4 removes the attacker from combat but does not remove the
        # creatures that blocked it. Preserve that historical relationship so
        # those creatures remain blocking, while current-damage snapshots omit
        # relationships whose attacker is no longer in combat.
        combat.attackers.pop(object_id, None)
        combat.attack_target_context.pop(object_id, None)
        from .banding_model import AttackBand
        combat.attack_bands = tuple(AttackBand(tuple(value for value in band.members if value[0] != object_id))
            for band in combat.attack_bands if any(value[0] != object_id for value in band.members))

    return CombatRelationshipRemoval(
        was_attacker=was_attacker,
        removed_as_blocker=removed_as_blocker,
    )


__all__ = [
    "attacking_player_candidates",
    "permanent_recipient_kind",
    "previous_defender",
    "reselect_attack",
    "stabilize_attack_recipients",
    "CombatCounts",
    "current_attacker",
    "current_blocker",
    "eligible_combat_types",
    "eligible_combat_role",
    "AttackDeclarationAssignment",
    "BlockDeclarationAssignment",
    "CombatRelationshipRemoval",
    "CombatRelationshipStateError",
    "commit_block_declaration",
    "commit_blocked_status",
    "commit_unblocked_status",
    "is_blocked_attacker_after_declaration",
    "is_unblocked_attacker_after_declaration",
    "commit_attack_declaration",
    "remove_combat_relationships",
]

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Sequence
from .combat_relationship_state import sealed_attack_recipient
from .characteristic_read_frames import characteristic_read_frame
from .as_unblocked import can_assign_as_unblocked
from .as_unblocked_rule import active_as_unblocked_rule
from .toughness_assignment import current_toughness_assignment,current_toughness_rule_sources

from .combat import assigns_in_damage_step
from .combat_damage_assignment import build_combat_damage_assignment_proposal
from .combat_damage_projection import project_combat_damage_assignment
from .combat_damage_snapshot import (
    build_combat_damage_snapshot,
    CombatDamageParticipant,
    CombatDamageRecipient,
    CombatDamageSnapshot, CombatDamageSnapshotError,
)

if TYPE_CHECKING:
    from .combat_damage_assignment import CombatDamageAssignmentProposal
    from .engine import CommanderEngine


@dataclass(frozen=True, slots=True)
class EffectiveCombatParticipant(CombatDamageParticipant):
    """Additional current characteristics kept private to the damage query."""
    colors: frozenset[str] = frozenset()
    subtypes: frozenset[str] = frozenset()


class EngineCombatDamageQuery:
    """Narrow compatibility adapter over authoritative CommanderEngine state."""

    def __init__(self, engine: CommanderEngine) -> None:
        self._engine = engine
        self._toughness_rule_sources = None

    def damage_step_identity(self) -> str:
        state = self._engine.state
        sequence_id = state.combat.damage_sequence_id
        if sequence_id is not None:
            return f"{sequence_id}:step:{state.combat.damage_step_index}"
        # Compatibility for historical/manual states which reached combat
        # damage before the additive sequence identity existed.
        return (
            f"combat-damage:legacy:{state.turn_sequence}:"
            f"{state.combat.damage_step_index}:"
            f"{int(state.combat.first_strike_step)}"
        )

    def damage_step_index(self) -> int:
        return self._engine.state.combat.damage_step_index

    def first_strike_step(self) -> bool:
        return self._engine.state.combat.first_strike_step

    def shared_combat(self):
        from .rules.team_combat import TeamCombat

        sides = TeamCombat.read(self._engine)
        return sides if sides.shared else None

    def active_player(self) -> str:
        active = self._engine.state.active_player
        if active is None:
            raise CombatDamageSnapshotError(
                "Combat damage requires an active player"
            )
        return active

    def participant_object_ids(self) -> Sequence[str]:
        combat = self._engine.state.combat
        object_ids = set(combat.attackers)
        for attacker_id in combat.attackers:
            object_ids.update(combat.blockers.get(attacker_id, ()))
        return tuple(sorted(object_ids))

    def participant(self, object_id: str) -> CombatDamageParticipant:
        engine = self._engine
        card = engine.state.cards.get(object_id)
        if card is None:
            raise CombatDamageSnapshotError(
                f"Unknown combat participant {object_id}"
            )
        if card.zone != "battlefield" or card.phased_out:
            raise CombatDamageSnapshotError(
                f"Combat participant {card.ref} is not on the battlefield"
            )
        data = engine._effective_card_data(card)
        card_types, subtypes, supertypes = engine._type_parts(str(data.get("type_line") or ""))
        if "creature" not in card_types or "battle" in card_types:
            raise CombatDamageSnapshotError(
                f"Combat participant {card.ref} is not a creature"
            )
        power = engine._numeric_stat(card.object_id, "power")
        toughness = engine._numeric_stat(card.object_id, "toughness")
        if self._toughness_rule_sources is None:
            self._toughness_rule_sources = current_toughness_rule_sources(engine)
        return EffectiveCombatParticipant(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            reference=card.ref,
            controller=card.controller,
            power=power,
            toughness=toughness,
            marked_damage=card.marked_damage,
            keywords=engine._combat_keywords(card),
            assigns_damage=engine._assigns_combat_damage_this_step(card),
            legendary='legendary' in supertypes,
            colors=frozenset(data.get("colors") or ()),
            subtypes=frozenset(subtypes),
            assign_as_unblocked=can_assign_as_unblocked(engine._effective_ability_fragments(card,error_type=CombatDamageSnapshotError)),
            must_assign_as_unblocked=active_as_unblocked_rule(engine.state,card),
            assigns_using_toughness=current_toughness_assignment(engine,card,power=power,toughness=toughness,rule_sources=self._toughness_rule_sources),
        )

    def attacker_object_ids(self) -> Sequence[str]:
        return tuple(self._engine.state.combat.attackers)

    def attack_recipient(self, attacker_object_id: str) -> CombatDamageRecipient:
        engine = self._engine
        combat = engine.state.combat
        target = combat.attackers.get(attacker_object_id)
        if not isinstance(target, str) or not target:
            raise CombatDamageSnapshotError(
                f"Attacker {attacker_object_id} has no attacked recipient"
            )
        context = combat.attack_target_context.get(attacker_object_id)
        if context is None:
            context = engine._attack_target_details(
                engine.state.cards[attacker_object_id].controller, target
            )
        if not isinstance(context, dict):
            raise CombatDamageSnapshotError(
                f"Attacker {attacker_object_id} has no recipient context"
            )
        kind = context.get("kind")
        defender = context.get("defending_player")
        if not isinstance(kind, str) or not isinstance(defender, str):
            raise CombatDamageSnapshotError(
                f"Attacker {attacker_object_id} has malformed recipient context"
            )
        if not sealed_attack_recipient(engine, attacker_object_id, target, context):
            raise CombatDamageSnapshotError(
                f"Attacker {attacker_object_id} recipient context is stale"
            )
        defender_active = defender in engine.active_seats
        # CR 800.4h transfers choices only, never the damage destination.
        chooser = defender if defender_active else engine._next_active_after(defender)
        if kind == "player":
            return CombatDamageRecipient(
                reference=target,
                logical_object_id=f"player:{target}",
                controller=defender,
                defending_player=defender,
                defender_active=defender_active,
                defending_choice_player=chooser,
                kind=kind,
                legal=engine._combat_damage_target_exists(
                    target, attacker_id=attacker_object_id
                ),
            )
        card = next(
            (value for value in engine.state.cards.values() if value.ref == target),
            None,
        )
        if card is None:
            raise CombatDamageSnapshotError(
                f"Attacked permanent {target} has no physical identity"
            )
        legal = engine._combat_damage_target_exists(target, attacker_id=attacker_object_id)
        return CombatDamageRecipient(
            reference=target,
            object_id=card.object_id,
            logical_object_id=str(
                context.get("logical_object_id") or card.logical_object_id
            ),
            controller=card.controller,
            kind=kind,
            legal=legal,
            loyalty=card.counters.get("loyalty", 0) if legal and kind == "planeswalker" else None,
            defending_player=defender,
            defender_active=defender_active,
            defending_choice_player=chooser,
        )

    def blocker_object_ids(self, attacker_object_id: str) -> Sequence[str]:
        return tuple(
            self._engine.state.combat.blockers.get(attacker_object_id, ())
        )

    def was_blocked(self, attacker_object_id: str) -> bool:
        return attacker_object_id in self._engine.state.combat.blockers


def current_combat_damage_eligibility(engine: CommanderEngine, card) -> bool:
    """Apply turn and combat exclusions before the current strike-step rules."""
    from .rules.source_blocked_combat import assignment_suppressed

    combat = engine.state.combat
    if card.logical_object_id in combat.no_combat_damage_attackers or assignment_suppressed(card):
        return False
    return assigns_in_damage_step(
        object_id=card.object_id,
        current_keywords=engine._combat_keywords(card),
        step_index=combat.damage_step_index,
        first_strike_step=combat.first_strike_step,
        ordinary_second_step=frozenset(combat.ordinary_second_damage_combatants),
    )


def current_combat_damage_proposal(
    engine: CommanderEngine,
    seat: str,
) -> CombatDamageAssignmentProposal:
    """Build one immutable assignment proposal within a read-only frame."""
    with characteristic_read_frame(engine):
        return project_combat_damage_assignment(EngineCombatDamageQuery(engine), seat)


def current_combat_damage_snapshot(engine: CommanderEngine) -> CombatDamageSnapshot:
    with characteristic_read_frame(engine):
        return build_combat_damage_snapshot(EngineCombatDamageQuery(engine))


def current_combat_damage_actors(
    engine: CommanderEngine, *, snapshot: CombatDamageSnapshot | None = None,
) -> tuple[str, ...]:
    """Find assignment actors from one immutable snapshot in APNAP order."""
    seats = engine.apnap_order()
    if not seats:
        return ()
    if snapshot is None:
        snapshot = current_combat_damage_snapshot(engine)
    return tuple(
        seat
        for seat in seats
        if build_combat_damage_assignment_proposal(seat=seat, snapshot=snapshot).projected_options()
    )


__all__ = ["EngineCombatDamageQuery", "current_combat_damage_actors", "current_combat_damage_proposal",
           "current_combat_damage_snapshot"]

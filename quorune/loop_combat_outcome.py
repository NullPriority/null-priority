"""Check a repeated combat through the public rules state and event journal."""

from dataclasses import dataclass, replace

from .commander import commander_damage_keys, commander_damage_threshold
from .commander_damage_identity_model import PhysicalCommanderDamageIdentities
from .continuous_effect_model import ContinuousEffect, ContinuousEffectDuration
from .declaration_rule_effects import ContinuousJournalEffect
from .loop_transcript import public_effect_events, state_changed_outside
from .model import GameState


COMBAT_CYCLE_EVENTS = frozenset({
    "priority.pass", "step.begin", "combat.end", "combat.attack", "combat.attack_transition",
    "combat.block", "combat.damage.assigned", "combat.damage", "damage.lifelink", "combat.extra.scheduled",
    "stack.trigger", "stack.activate", "stack.resolve", "mana.produce", "permanent.tap", "permanent.untap",
    "effect.permanent.tap_state_set",
})
_REPEATABLE_FACTS = {"creature_attacked", "player_damaged", "player_lost_life", "player_gained_life"}
_REPEATABLE_KEYWORDS = {"trample", "lifelink", "haste"}


@dataclass(frozen=True, slots=True)
class CombatCycleOutcome:
    target: str
    damage: int
    gain: int
    events: tuple[tuple[str, str | None, str | None, str | None], ...]
    commander_damage: tuple[tuple[str, int], ...] = ()

    def safe_repeats(self, state: GameState) -> int:
        defender = state.players[self.target]
        life_bound = (defender.life - 1) // self.damage
        threshold = commander_damage_threshold(state.config)
        if threshold is None:
            return max(0, life_bound)
        damage_bound = min((
            (threshold - 1 - defender.commander_damage_received.get(key, 0)) // amount
            for key, amount in self.commander_damage
        ), default=life_bound)
        return max(0, min(life_bound, damage_bound))


def _commander_damage(state: GameState, hits, target: str) -> dict[str, int] | None:
    totals: dict[str, int] = {}
    for hit in hits:
        if (hit.get("target") != target or hit.get("target_kind") != "player"
                or hit.get("combat") is not True or not hit.get("source_is_commander") or not hit.get("amount")):
            continue
        try:
            keys = commander_damage_keys(
                source_is_commander=True, designation_id=hit.get("source_commander_designation_id"),
                oracle_id=hit.get("source_oracle_id"), identity_version=state.commander_damage_identity_version,
                physical_identities=(PhysicalCommanderDamageIdentities.from_dict(hit["source_physical_commander_identities"])
                                     if "source_physical_commander_identities" in hit else None),
            )
        except ValueError:
            return None
        for key in keys:
            totals[key] = totals.get(key, 0) + hit["amount"]
    return totals


def _same_grant(old: ContinuousJournalEffect, new: ContinuousJournalEffect) -> bool:
    return (
        isinstance(old, ContinuousEffect) and isinstance(new, ContinuousEffect)
        and bool(new.locked_objects) and bool(new.operations) and not new.depends_on
        and new.duration == ContinuousEffectDuration.UNTIL_END_OF_TURN
        and all(op.op == "add_ability" and isinstance(op.value, str)
                and op.value.casefold() in _REPEATABLE_KEYWORDS for op in new.operations)
        and replace(new, effect_id=old.effect_id, timestamp=old.timestamp) == old
    )


def public_combat_cycle_outcome(
    before: GameState, after: GameState, proposer: str, journal_fields: set[str],
) -> CombatCycleOutcome | None:
    if (before.extra_combat_phases != 1 or after.extra_combat_phases != 1
            or before.combat is None or after.combat is None or after.combat.blockers
            or before.stack or after.stack or after.combat.detached_blocker_ids
            or before.combat.damage_sequence_id == after.combat.damage_sequence_id
            or before.combat != replace(after.combat, damage_sequence_id=before.combat.damage_sequence_id)):
        return None
    ignored = journal_fields | {"players", "combat", "continuous_effects", "turn_history", "timestamp_sequence"}
    if state_changed_outside(before, after, ignored):
        return None

    old_effects, new_effects = before.continuous_effects or [], after.continuous_effects or []
    added = new_effects[len(old_effects):]
    if (new_effects[:len(old_effects)] != old_effects
            or after.timestamp_sequence - before.timestamp_sequence != len(added)
            or (added and (len(added) != 1 or not old_effects or not _same_grant(old_effects[-1], added[0])))):
        return None

    history, latest = before.turn_history, after.turn_history
    if history is None or latest is None:
        return None
    expected_phases = None if history.combat_phase_history_version is None else history.combat_phases_begun + 1
    if latest.combat_phases_begun != expected_phases:
        return None
    appended = latest.events[len(history.events):]
    if (not appended or any(fact.kind not in _REPEATABLE_FACTS for fact in appended)
            or history.events[-len(appended):] != appended
            or replace(latest, events=latest.events[:len(history.events)],
                       combat_phases_begun=history.combat_phases_begun) != history):
        return None

    public = public_effect_events(after.events[len(before.events):], COMBAT_CYCLE_EVENTS)
    if public is None:
        return None
    for code in ("combat.end", "combat.attack", "combat.damage", "combat.extra.scheduled"):
        if sum(event.code == code for event in public) != 1:
            return None
    if any(event.code == "combat.block" and (event.details.get("blocks") or not event.details.get("automatic"))
           for event in public):
        return None

    assignments = after.combat.damage_assignments
    targets = {row["target"] for row in assignments}
    if len(targets) != 1:
        return None
    target, = targets
    if target == proposer or target not in before.active_seats():
        return None
    damage = before.players[target].life - after.players[target].life
    gain = after.players[proposer].life - before.players[proposer].life
    if damage <= 0 or gain < 0 or damage != sum(row["amount"] for row in assignments):
        return None
    damage_event = next(event for event in public if event.code == "combat.damage")
    commander = _commander_damage(before, damage_event.details.get("damage_events", ()), target)
    if commander is None:
        return None
    for seat, player in before.players.items():
        current = after.players[seat]
        life = player.life + (gain if seat == proposer else -damage if seat == target else 0)
        if current.life != life or (seat in before.active_seats() and life <= 0):
            return None
        ledger = player.commander_damage_received
        if seat == target and commander:
            ledger = {**ledger, **{key: ledger.get(key, 0) + amount for key, amount in commander.items()}}
            threshold = commander_damage_threshold(before.config)
            if threshold is not None and any(amount >= threshold for amount in ledger.values()):
                return None
        if current.commander_damage_received != ledger:
            return None
        stats = {**current.stats}
        if "decision_optimization" in player.stats:
            stats["decision_optimization"] = player.stats["decision_optimization"]
        else:
            stats.pop("decision_optimization", None)
        if replace(current, life=player.life, stats=stats, commander_damage_received=player.commander_damage_received) != player:
            return None
    return CombatCycleOutcome(target, damage, gain, tuple(
        (event.code, event.actor, event.details.get("source"), event.details.get("semantic_program"))
        for event in public
    ), tuple(sorted(commander.items())))

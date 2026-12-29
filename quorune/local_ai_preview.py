"""Reuse pure rules operations on *only* the players' released combat and mana facts.

There is deliberately no engine, session, database, game seed or registry in
this interface. Guessed block groups are proposals, never input to a game.
"""
from __future__ import annotations

from .combat import assigns_in_damage_step, first_strike_step_required, ordinary_second_step_combatants
from .combat_damage_assignment import build_combat_damage_assignment_proposal
from .combat_damage_projection import damage_assignment_defaults
from .combat_damage_snapshot import (
    CombatAttackRelationship, CombatBlockRelationship, CombatDamageParticipant, CombatDamageRecipient,
    CombatDamageSnapshot,
)
from .combat_evasion import CombatantEvasionCharacteristics, combat_evasion_verdict
from .mana import ManaMode, ManaPlanError, ManaSource, auto_plan_payment


def evasion(unit):
    kinds = frozenset(("creature", "artifact")) if unit.artifact else frozenset(("creature",))
    return CombatantEvasionCharacteristics(unit.abilities, unit.colors, kinds, unit.power)


def can_reach(blocker, attacker):
    """Use the engine's keyword, color and landwalk restrictions on a possible block."""
    if not blocker.can_block or blocker.tapped:
        return False
    if not attacker.abilities and "shadow" not in blocker.abilities:
        return True
    try:
        return combat_evasion_verdict(evasion(attacker), evasion(blocker), blocker.land_types).allowed
    except ValueError:
        # An unsupported evasion description is not proof of a free attack.
        return True


def _round(attack, blockers, marked, index, split, ordinary, was_blocked):
    """The same typed CR 510 inputs consumed by a normal damage assignment."""
    def member(unit, actor):
        eligible = assigns_in_damage_step(
            object_id=unit.ref, current_keywords=unit.abilities, step_index=index,
            first_strike_step=split, ordinary_second_step=ordinary,
        )
        return CombatDamageParticipant(
            object_id=unit.ref, reference=unit.ref, controller=actor, power=unit.power,
            toughness=unit.health + unit.marked, marked_damage=unit.marked + marked[unit.ref],
            keywords=unit.abilities, assigns_damage=eligible,
        )
    victim = CombatDamageRecipient("defender", "defender", "defender", "player", True)
    snapshot = CombatDamageSnapshot(
        damage_step_id="estimate", damage_step_index=index, first_strike_step=split, active_player="active",
        participants=(member(attack, "active"), *(member(c, "defender") for c in blockers)),
        attacks=(CombatAttackRelationship(attack.ref, victim),),
        blocks=tuple(CombatBlockRelationship(attack.ref, c.ref) for c in blockers),
        was_blocked=frozenset([attack.ref]) if was_blocked else frozenset(),
    )
    for seat in ("active", "defender"):
        proposal = build_combat_damage_assignment_proposal(seat=seat, snapshot=snapshot)
        fixed = proposal.automatic_assignments()
        if fixed is not None:
            yield from fixed
        else:
            _, defaults = damage_assignment_defaults(proposal)
            yield from proposal.validate(defaults)


def projected_exchange(attacker, blockers):
    """Simulate the ordinary damage steps. Trigger rewards and prevention remain estimates."""
    from .local_ai_exchange import Exchange

    units = {unit.ref: unit for unit in (attacker, *blockers)}
    if (len(units) != len(blockers) + 1 or "defender" in units or len(blockers) > 3 or
            len(blockers) > 1 and "trample" not in attacker.abilities):
        return None
    keys = {ref: unit.abilities for ref, unit in units.items()}
    split = first_strike_step_required(keys)
    ordinary = ordinary_second_step_combatants(keys)
    marked = dict.fromkeys(units, 0)
    live, killed = list(blockers), set()
    live.sort(key=lambda c: (-c.cost / c.health, c.health))
    player = healed = gain = 0
    lost = 0.
    for step in range(2 if split else 1):
        death = set()
        # Resolve all assignments before considering casualties in this step.
        for hit in _round(attacker, live, marked, step, split, ordinary, bool(blockers)):
            source = units[hit.source]
            target = units.get(hit.target)
            value = source.damage(hit.amount, target)
            if target is None:
                player += value
            else:
                marked[hit.target] += value
                if value and "deathtouch" in source.abilities:
                    death.add(hit.target)
            if "lifelink" in source.abilities:
                if source is attacker:
                    gain += value
                else:
                    healed += value
        def dead(unit):
            return ("indestructible" not in unit.abilities and
                    (unit.ref in death or marked[unit.ref] >= unit.health))
        killed.update(c.ref for c in live if dead(c))
        if dead(attacker):
            lost = attacker.cost
            break
        live = [c for c in live if c.ref not in killed]
    return Exchange(player, lost, sum(c.cost for c in blockers if c.ref in killed), gain, healed, frozenset(killed))


def payable(funds, price, excluded):
    """Check a compact quote using the engine's own mana planner.

    A missing output, condition, unknown symbol or complex price is never a
    reason to veto an actual engine offer. The caller keeps its baseline.
    """
    colors = "WUBRGC"
    if len(funds.now) > 18 or set(price) - set(colors) - {"GENERIC"} or set(funds.pool) - set(colors):
        return None
    if not price:
        return True
    if not hasattr(funds, "_printed_modes"):
        funds._printed_modes = {
            source.ref: ManaSource(source.ref, source.ref, "visible", tuple(
                ManaMode({color: 1}) for color in colors if color in source.colors
            )) for source in funds.now if source.colors
        }
    if any(not s.colors and s.ref not in excluded for s in funds.now):
        return None
    sources = [mode for ref, mode in funds._printed_modes.items() if ref not in excluded]
    try:
        auto_plan_payment(dict(price), sources, starting_pool=dict(funds.pool), use_unified_solver=True)
    except ManaPlanError:
        return False
    except ValueError:
        return None
    return True

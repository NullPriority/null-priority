"""One independent attack and a discounted second attack before our next untap."""
from __future__ import annotations

from dataclasses import dataclass

from .local_ai_damage import on_declaration
from .local_ai_exchange import exchange, intercept


@dataclass(frozen=True, slots=True)
class Reply:
    amount: int
    lost: frozenset


def _passage(combat, seat, guards, gone):
    """A ready protection effect can remove a color from a creature's blockers."""
    if not guards:
        return None, None
    view = combat.b.cards
    possible = []
    for source in combat.return_units[seat]:
        if source.ref in gone:
            continue
        for ability in view[source.ref].get("forecast", {}).values():
            if not ability.get("can_protect") or not ability.get("protection_colors"):
                continue
            for unit in combat.return_units[seat]:
                if unit.ref == source.ref or unit.ref in gone or not unit.hit:
                    continue
                blockers = [g for g in guards if intercept(g, unit)]
                if not blockers:
                    continue
                colors = set(ability["protection_colors"])
                for blocker in blockers:
                    colors.intersection_update(view[blocker.ref].get("colors") or ("colorless",))
                if colors and unit.hit > source.hit:
                    possible.append((unit.hit - source.hit, unit.ref, source.ref))
    return max(possible)[1:] if possible else (None, None)


def attack(combat, seat, guards, gone):
    free, held = _passage(combat, seat, guards, gone)
    attackers = [u for u in combat.return_units[seat] if u.ref not in gone
                 and u.ref != held and "defender" not in u.abilities]
    player = combat.b.me
    total = on_declaration(combat.b, seat, [a.ref for a in attackers])
    poison = player.get("poison", 0)
    fatal, lost = False, set()
    remaining = list(guards)
    for unit in sorted(attackers, key=lambda c: -c.hit):
        if not unit.hit:
            continue
        eligible = [g for g in remaining if unit.ref != free and intercept(g, unit)]
        count = 2 if "menace" in unit.abilities else 1
        hit = unit.hit
        if len(eligible) >= count:
            eligible.sort(key=lambda g: -g.health if "trample" in unit.abilities else g.cost)
            chosen = eligible[:count]
            for guard in chosen:
                remaining.remove(guard)
            outcome = exchange(unit, chosen)
            total -= outcome.healed
            lost.update(outcome.casualties)
            hit = outcome.damage
        if unit.commander and hit:
            card = combat.b.cards[unit.ref]
            prior = sum(r.get("amount", 0) for r in player.get("cmd_dmg", ())
                        if r.get("cid") in (card.get("cid"), card.get("cmd_id")))
            fatal |= prior + hit >= 21
        if "infect" in unit.abilities:
            poison += hit
        else:
            total += hit
    if fatal or poison >= 10:
        total = max(total, player["life"] + 100)
    return Reply(total, frozenset(lost))


def exposure(combat, guards, defeated, gone):
    """Don't reuse a dead blocker. Don't assume two independent opponents cooperate."""
    rivals = [s for s in combat.enemies if s not in defeated]
    if not rivals:
        return 0, 0.
    replies = {s: attack(combat, s, guards, gone) for s in rivals}
    worst = max(r.amount for r in replies.values())
    if len(rivals) == 1 or worst >= combat.b.me["life"]:
        return worst, 0.
    # Test the two most dangerous visible boards in their relative turn order.
    # This changes the margin, not the single-opponent lethal classification.
    ring = list(combat.b.players)
    active = ring.index(combat.home)
    order = ring[active + 1:] + ring[:active]
    top = sorted(rivals, key=lambda s: -(replies[s].amount + sum(
        u.hit for u in combat.return_units[s] if u.ref not in gone)))[:2]
    first, second = sorted(top, key=order.index)
    opening = replies[first]
    if opening.lost:
        rest = [g for g in guards if g.ref not in opening.lost]
        following = attack(combat, second, rest, gone)
    else:
        following = replies[second]
    combined = opening.amount + following.amount
    return worst, min(16., max(0, combined - worst) * .55 +
                      5. * (combined >= combat.b.me["life"] > worst))

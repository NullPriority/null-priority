"""Projected combat hits, legal-looking intercepts and survivors. The rules engine makes every ruling."""
from __future__ import annotations

from dataclasses import dataclass

from .local_ai_damage import dealt, modifier, shield
from .local_ai_dynamics import body_value
from .local_ai_observation import keywords, number
from .local_ai_preview import can_reach


@dataclass(frozen=True, slots=True)
class Unit:
    ref: str
    power: int
    health: int
    cost: float
    abilities: frozenset
    tapped: bool
    commander: bool
    can_block: bool = True
    multiplier: int = 1
    extra: int = 0
    protection: int = 0
    defending: int = 0
    colors: frozenset = frozenset()
    artifact: bool = False
    land_types: frozenset = frozenset()
    marked: int = 0

    @classmethod
    def read(cls, card, board=None):
        change = (1, 0) if board is None else modifier(board, card, board.controller.get(card["id"]), combat=True)
        protection = defending = 0
        lands = frozenset()
        if board is not None:
            seat = board.controller.get(card["id"])
            protection = shield(board, seat)
            if not hasattr(board, "_defending_land_types"):
                board._defending_land_types = {}
            if seat not in board._defending_land_types:
                board._defending_land_types[seat] = frozenset(
                    word for land in board.boards.get(seat, ()) if "Land" in land.get("t", "")
                    for word in land["t"].casefold().split() if word in {"plains", "island", "swamp", "mountain", "forest"}
                )
            lands = board._defending_land_types[seat]
            defender = board.combat.get("atk", {}).get(card["id"])
            if defender is None and len(board.players) == 2:
                defender = next(s for s in board.players if s != seat)
            defending = shield(board, defender)
        return cls(card["id"], max(0, number(card.get("p"))),
                   max(1, number(card.get("q")) - number(card.get("dmg"))),
                   body_value(card), frozenset(keywords(card)), bool(card.get("tap")), bool(card.get("cmd")),
                   not any(row.get("operation") == "restriction" and row.get("category") == "combat"
                           and row.get("match") in ("can't block", "can't attack or block")
                           for row in (card.get("display_v1") or {}).get("changes", ())), *change,
                   protection, defending, frozenset(card.get("colors") or ()) & frozenset("WUBRG"),
                   "Artifact" in card.get("t", ""), lands, max(0, number(card.get("dmg"))))

    def strikes(self, early):
        return ("double strike" in self.abilities or ("first strike" in self.abilities) == early)

    def damage(self, amount, target=None):
        protection = self.defending if target is None else target.protection
        return dealt(amount, self.multiplier, self.extra) >> protection

    @property
    def hit(self):
        return self.damage(self.power) * (2 if "double strike" in self.abilities else 1)


def _team(attacker, sources):
    card = attacker
    for bonus in sources:
        if number(card.get("p")) < bonus.get("minimum_power", 0):
            continue
        card = {**card, "k": tuple(keywords(card).union(bonus.get("team", ()))),
                "p": number(card.get("p")) + number(bonus.get("team_power")),
                "q": number(card.get("q")) + number(bonus.get("team_toughness"))}
    return card


def on_attack(attackers):
    """Only self-attack, controller-side bonuses satisfying the known power test."""
    grants = [note for unit in attackers for note in unit.get("forecast", {}).values()
              if note.get("self_attack") and ("team_power" in note or note.get("team"))]
    return [_team(c, grants) for c in attackers] if grants else attackers


def intercept(blocker, attacker):
    return can_reach(blocker, attacker)


@dataclass(frozen=True, slots=True)
class Exchange:
    damage: int
    lost: float
    killed: float
    gain: int
    healed: int
    casualties: frozenset = frozenset()


def exchange(attacker, blockers):
    """Estimate first strike, deathtouch, simultaneous trades and trample separately."""
    if not blockers:
        return Exchange(attacker.hit, 0., 0., attacker.hit if "lifelink" in attacker.abilities else 0, 0)
    guards = sorted(blockers, key=lambda x: (-x.cost / x.health, x.health))
    remaining = {b.ref: b.health for b in guards}
    a_hp = attacker.health
    damage = gain = healed = 0
    killed = 0.
    deaths = set()
    for early in (True, False):
        active = [b for b in guards if remaining[b.ref] > 0 or "indestructible" in b.abilities]
        amounts = [(b, b.damage(b.power, attacker)) for b in active if b.strikes(early) and b.power]
        if attacker.strikes(early):
            points = attacker.power
            inflicted = 0
            through = "trample" in attacker.abilities
            for index, guard in enumerate(active):
                if not points:
                    break
                need = max(0, remaining[guard.ref])
                if "deathtouch" in attacker.abilities:
                    need = min(1, need)
                assigned = points if index == len(active) - 1 and not through else min(points, need)
                points -= assigned
                # Trample and lethal assignment use unmodified power. A visible
                # replacement can change the damage dealt to each recipient.
                amount = attacker.damage(assigned, guard)
                inflicted += amount
                remaining[guard.ref] -= amount
                if amount and "deathtouch" in attacker.abilities:
                    remaining[guard.ref] = 0
                if remaining[guard.ref] <= 0 and "indestructible" not in guard.abilities:
                    killed += guard.cost
                    deaths.add(guard.ref)
            if through:
                damage += attacker.damage(points)
                inflicted += attacker.damage(points)
            if "lifelink" in attacker.abilities:
                gain += inflicted
        for guard, n in amounts:
            if "lifelink" in guard.abilities:
                healed += n
            a_hp -= n
            if n and "deathtouch" in guard.abilities:
                a_hp = 0
        if a_hp <= 0 and "indestructible" not in attacker.abilities:
            return Exchange(damage, attacker.cost, killed, gain, healed, frozenset(deaths))
    return Exchange(damage, 0., killed, gain, healed, frozenset(deaths))

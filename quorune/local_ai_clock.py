"""Compare likely damage through the next attack using a paid, visible opening.

A reach estimate ranks completed grants. No future command is sent, no
unobserved card is sampled and the forecast is discarded on the next view.
"""
from __future__ import annotations

from .local_ai_budget import resources
from .local_ai_combinations import _price, burn
from .local_ai_damage import shield
from .local_ai_dynamics import source, targets
from .local_ai_exchange import Unit, intercept
from .local_ai_features import description
from .local_ai_forecast import visible_ops
from .local_ai_intent import mana_source, matches
from .local_ai_observation import keywords, number, power
from .local_ai_outlook import _hits, _ready, risky_arrival


def _direct(card, engines, available):
    hit = burn(card, available)
    if not hit:
        return 0
    for engine in engines:
        for key, rule in engine.get("forecast", {}).items():
            if rule.get("own_cast") and matches(rule, card):
                effect = engine.get("effects", {}).get(key, {})
                hit += number(effect.get("damage_each_opponent")) + number(effect.get("drain_each_opponent"))
    return hit


def _arrive(card):
    return sum(number(card.get("effects", {}).get(key, {}).get("damage"))
               for key, rule in card.get("forecast", {}).items()
               if rule.get("trigger") == "permanent.enter.self" and rule.get("targets_players"))


def batch(card):
    """Fixed creature tokens on resolution or on this permanent's own entry."""
    for key, rule in card.get("forecast", {}).items():
        if (key == "spell:front" or rule.get("trigger") == "permanent.enter.self") and (
                number(rule.get("tokens")) > 0 and "creature" in rule.get("token_types", ())):
            return rule
    return {}


def wide_finish(board, card, *, silenced=False):
    """Conservative pressure from a single cohort, assuming every rival body blocks."""
    wave = batch(card)
    if (not wave or len(board.players) != 2 or (silenced and wave.get("trigger"))
            or any(len(group) > 16 for group in board.boards.values())):
        return False
    rival = next(s for s in board.players if s != board.seat)
    q = number(wave.get("token_toughness"))
    p = number(wave.get("token_power"))
    if min(p, q) <= 0 or "defender" in wave.get("token_keywords", ()):
        return False
    if not silenced and risky_arrival(board, q):
        return False
    for group in board.boards.values():
        for unit in group:
            for note in unit.get("forecast", {}).values():
                trigger = note.get("trigger")
                if trigger == "combat.declaration":
                    return False
                if wave.get("trigger") and (note.get("silences_creature_events") or note.get("silences_entry")):
                    return False
    guards = [u for u in board.boards[rival] if "p" in u]
    gain = sum(power(u) for u in guards if "lifelink" in keywords(u))
    attacks = [p] * min(8, number(wave["tokens"]))
    if "p" in card and "defender" not in keywords(card):
        attacks.append(power(card))
    free = sorted(attacks)[:max(0, len(attacks) - len(guards))]
    return sum(hit >> shield(board, rival) for hit in free) >= board.players[rival]["life"] + gain


def _damage(board, rival, attackers, guards):
    if not guards:
        return sum(Unit.read(u, board).hit for u in attackers)
    return max(0, _hits(board, rival, attackers, guards)[1])


class Pressure:
    """One action after the next untap. Do not credit a tapped mana creature twice."""
    def __init__(self, board):
        self.board = board
        self.rival = next(s for s in board.players if s != board.seat)
        self.life = board.players[self.rival]["life"]
        self.guards = [g for g in board.boards[self.rival] if "p" in g]
        self.own = [c for c in board.boards[board.seat] if "p" in c and "defender" not in keywords(c)]
        self.funds = resources(board)
        quick = [c for c in board.hand if "p" in c and "haste" in keywords(c)]
        burn_spells = [c for c in board.hand if "p" not in c and burn(c, 12)]
        self.bodies = sorted(quick, key=power, reverse=True)[:4]
        self.fire = sorted(burn_spells, key=lambda c: -burn(c, 12))[:4]
        self.precombat = board.turn.get("phase") == "precombat_main"
        self.safe = (len(self.guards) <= 6 and len(self.own) <= 7 and
                     sum(power(c) for c in self.guards if "defender" not in keywords(c)) < board.me["life"])

    def _next(self, bodies, guards, added, spent, engines):
        hit = _damage(self.board, self.rival, bodies, guards)
        follow = 0.
        available = len(self.funds.later) + sum(bool(mana_source(c)) for c in added)
        for spell in (*self.bodies, *self.fire):
            if spell["id"] in spent or description(spell).get("damage_x"):
                continue
            paid = self.funds.next_payment(_price(spell), spent, added)
            if paid is None:
                continue
            retained = [u for u in bodies if u["id"] not in paid]
            if "p" in spell:
                retained.append(spell)
            pressure = _damage(self.board, self.rival, retained, guards)
            follow = max(follow, pressure - hit + _direct(spell, engines, available))
        return hit + follow

    def estimate(self, plan, spent, tapped, added, silenced):
        if not self.safe or any(p.candidate.kind != "cast" for p in plan):
            return 0., ""
        # This comparison is deliberately narrow. Don't translate an unknown
        # modal effect or the text on an activated ability into cast damage.
        immediate = 0
        engine = list(self.board.boards[self.board.seat])
        for play in plan:
            action = play.candidate
            refs = targets(action)
            card = source(self.board, action)
            if refs and any(r != self.rival for r in refs):
                return 0., ""
            if wide_finish(self.board, card, silenced=silenced):
                return 55., "Develop more attackers than the visible blockers can cover"
            if "p" not in card and refs:
                immediate += max(0, number(action.effects.get("damage")))
                immediate += max(0, number(action.effects.get("lose_life")))
            if "p" in card and not silenced:
                if "indestructible" not in keywords(card) and risky_arrival(self.board, number(card.get("q"))):
                    return 0., ""
                immediate += _arrive(card)
            if card in added:
                engine.append(card)
        if not added and not immediate:
            return 0., ""
        survivors = [c for c in self.own if c["id"] not in spent]
        newcomers = [c for c in added if "p" in c and "defender" not in keywords(c)]
        ready = [c for c in survivors if _ready(c) and c["id"] not in tapped]
        ready.extend(c for c in newcomers if "haste" in keywords(c))
        if self.precombat:
            immediate += _damage(self.board, self.rival, ready, self.guards)
        next_guards = [{**g, "tap": False} for g in self.guards]
        live = [c for c in survivors + newcomers if c not in ready or not self.precombat or
                not any(intercept(Unit.read(g), Unit.read(c)) and power(g) >= number(c.get("q"))
                        for g in self.guards)]
        answer = self._next(live, next_guards, added, spent, engine)
        if immediate >= self.life:
            return 85., "Plan a finish with an entry effect or immediate attack"
        if immediate + answer >= self.life:
            return 55., "Leave enough damage to finish after the next untap"
        # Prefer repeatable pressure to an equal one-shot hit. Otherwise a
        # burn spell can crowd out the very permanent that would amplify it.
        if newcomers and not immediate and answer and self.guards:
            return min(10., answer * 3), "Develop a threat that can get through the visible blockers"
        return 0., ""


def next_burn(board):
    if not hasattr(board, "_next_burn"):
        funds = resources(board)
        board._next_burn = max((_direct(c, board.boards[board.seat], len(funds.later)) for c in board.hand
                               if "p" not in c and burn(c, len(funds.later)) and funds.can_untap_into(_price(c))), default=0)
    return board._next_burn


def hold_for_haste(board, candidate, card, refs, ops):
    if (board.stack or board.seat in board.combat.get("atk", {}).values()
            or "Instant" not in card.get("t", "")
            or len(refs) != 1 or len(board.players) != 2 or number(ops.get("damage")) <= 0):
        return False
    victim = board.cards.get(refs[0], {})
    rival = board.controller.get(refs[0])
    if (rival not in board.players or rival == board.seat or victim.get("cmd") or "p" not in victim
            or board.future_damage[rival] >= board.me["life"]):
        return False
    guards = [Unit.read(c) for c in board.boards[board.seat] if "p" in c and not c.get("tap")]
    for row in board.players[rival].get("cmd", ()):
        boss = board.cards.get(row["id"], {})
        if (power(boss) < board.me["life"] or "haste" not in keywords(boss)
                or number(boss.get("q")) > number(ops["damage"])
                or keywords(boss).intersection({"shroud","hexproof","indestructible"})
                or any(intercept(g, Unit.read(boss)) for g in guards)):
            continue
        ready = sum("Land" in c.get("t","") or mana_source(c) for c in board.boards[rival])
        if number(boss.get("mv")) + number(row.get("cmd_tax")) <= ready:
            return True
    return False


def mistimed_boost(board, card, refs, ops):
    if ("modify_stats_until_end_of_turn" not in ops or number(ops["modify_stats_until_end_of_turn"]) <= 0
            or "Instant" not in card.get("t", "") or len(refs) != 1
            or not set(ops) <= {"modify_stats_until_end_of_turn", "grant_keyword_until_end_of_turn"}):
        return False
    step = board.turn.get("step")
    if step in ("combat_damage", "end_combat") and not board.combat.get("first_strike_step"):
        return not board.stack
    if step not in ("main", "beginning_combat") or board.combat.get("atk"):
        return False
    for row in board.stack:
        if row.get("ctl") == board.seat or refs[0] not in row.get("targets", ()):
            continue
        effects = visible_ops(board.cards.get(row["id"], {}))
        if ("tap" in effects or "tap_permanent" in effects) and "damage" not in effects:
            return True
    return False

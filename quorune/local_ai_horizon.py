"""Bounded continuation values through opposing combat and the next untap.

A line accounts for its payments, lost blockers and trigger partners together.
Nothing here simulates a hidden draw or authorizes a future action.
"""
from __future__ import annotations

from dataclasses import dataclass

from .local_ai_cast_outcomes import temporary_cast
from .local_ai_budget import resources
from .local_ai_clock import Pressure, batch
from .local_ai_damage import shield
from .local_ai_combinations import _price as printed_price, burn
from .local_ai_dynamics import DESTROY, EXILE, LIFT, source
from .local_ai_features import description
from .local_ai_intent import matches
from .local_ai_observation import keywords, number, power
from .local_ai_race import next_attack
from .local_ai_roles import ignores_prevention

_GONE = ("sacrifice_cards", "cost_cards", "discard_cards", "exile_cards", "delve_cards")
_TAPPED = ("improvise_cards", "convoke_cards", "tap_cost_cards")


def _resources_lost(plan):
    spent, tapped = set(), set()
    for play in plan:
        action = play.candidate
        cost = action.action.get("cost_summary") or {}
        ref = action.action.get("source")
        if action.kind == "cast":
            spent.add(action.action.get("card"))
        if cost.get("sac_self"):
            spent.add(ref)
        if cost.get("tap"):
            tapped.add(ref)
        for field in _GONE:
            spent.update(action.choices.get(field, ()))
        for field in _TAPPED:
            tapped.update(action.choices.get(field, ()))
        spent.update(play.removes)
    return spent, tapped


def available_payments(board, plan, price):
    """A sacrificed permanent or a convoking creature cannot also pay as a mana source."""
    spent, tapped = _resources_lost(plan)
    for i, a in enumerate(plan):
        for b in plan[i + 1:]:
            lost, busy = _resources_lost((a,))
            other, used = _resources_lost((b,))
            if ((lost | busy) & (other | used) or lost & b.targets or other & a.targets):
                return None
    used = resources(board).pay(price, spent | tapped)
    if used is None:
        return None
    return spent, tapped | set(used)


def _event_value(engine, partner, silenced):
    """Marginal rewards after this permanent is in play. Never award a cast for itself."""
    if engine.get("id") == partner.get("id") or "Land" in partner.get("t", ""):
        return 0.
    gain = 0.
    for key, note in engine.get("forecast", {}).items():
        if note.get("self_only") or note.get("controller_event") is False:
            continue
        copies = 1
        if note.get("own_cast"):
            if not matches(note, partner):
                continue
        elif note.get("trigger") == "creature.enter" and not silenced:
            copies = int("Creature" in partner.get("t", "")) + number(batch(partner).get("tokens"))
        else:
            continue
        ops = engine.get("effects", {}).get(key, {})
        gain += copies * (5 * number(ops.get("draw")) + 4 * ("create_token" in ops)
                          + 3 * ("place_counters" in ops) + 3 * number(ops.get("damage_each_opponent"))
                          + 1.5 * number(note.get("controller_life")))
    return min(14., gain)


@dataclass(frozen=True, slots=True)
class Continuation:
    value: float
    purpose: str = ""
    partner: tuple | None = None


class Horizon:
    """Reprice a few paid lines against the same continuation, retaining the incumbent on ties."""
    def __init__(self, board, offers, prices):
        self.board = board
        self.prices = prices
        self.funds = resources(board)
        self.own = board.boards[board.seat]
        self.remedies = []
        self.silenced = False
        self.tax = 0
        self.examined = 0
        self.reward = {}
        self.race = Pressure(board) if len(board.players) == 2 else None
        for seat, cards in board.boards.items():
            for card in cards:
                for note in card.get("forecast", {}).values():
                    self.silenced |= bool(note.get("silences_creature_events") or note.get("silences_entry"))
                    if note.get("cost_relation") in ("all_players", "source_controller" if seat == board.seat else "opponents"):
                        self.tax += number(note.get("noncreature_cost"))
        for play in offers:
            self._answer(play)
        self.engines = [c for c in self.own if self._engine(c)][:6]
        self.critical = {s.ref for s in self.funds.now if s.loss > 0}
        self.supports_race = (len(board.players) <= 4 and all(len(g) <= 16 for g in board.boards.values()))
        self.prevention = self._reserve_prevention()

    @staticmethod
    def _engine(card):
        return any(note.get("own_cast") or note.get("trigger") == "creature.enter"
                   for note in card.get("forecast", {}).values())

    def _reserve_prevention(self):
        """The player needs an actual damage answer, not permanent hexproof."""
        if not self.race or not self.supports_race or self.funds.pool:
            return []
        answers = []
        for card in self.board.hand[:16]:
            if card["id"] not in self.board.castable or "Instant" not in card.get("t", ""):
                continue
            facts = description(card)
            if (not (facts.get("prevent_combat") or facts.get("prevent_player"))
                    or not card.get("m") or ignores_prevention(self.board, self.race.rival)):
                continue
            cost = printed_price(card)
            cost["GENERIC"] = max(0, cost["GENERIC"] + self.tax)
            if self.funds.pay(cost) is not None:
                answers.append((card["id"], cost))
        return answers

    def _unlock(self, added, spent):
        """Value a real spell newly funded after untap, assuming no particular draw."""
        if not self.race or not self.supports_race:
            return 0., None
        sources = [c for c in added if c.get("produced_mana")
                   and any(n.get("mana_source") and not n.get("sacrifices") for n in c.get("forecast", {}).values())]
        if not sources:
            return 0., None
        best = 0., None
        for card in self.board.hand[:12]:
            if (card["id"] in spent or card["id"] in self.board.castable
                    or "p" not in card or not card.get("m") or "X" in card["m"]):
                continue
            price = printed_price(card)
            if not self.funds.can_untap_into(price, spent) and self.funds.can_untap_into(price, spent, sources):
                gain = min(11., 3. + power(card))
                if gain > best[0]:
                    best = gain, (sources[0]["id"], card["id"])
        return best

    def _answer(self, play):
        candidate = play.candidate
        card = source(self.board, candidate)
        if candidate.kind != "cast" or "Instant" not in card.get("t", "") or len(play.targets) != 1:
            return
        ref = next(iter(play.targets))
        victim = self.board.cards.get(ref, {})
        if (self.board.controller.get(ref) == self.board.seat or victim.get("zone") != "bf"
                or power(victim) < 2 or len(play.consumes) != 1):
            return
        ops = candidate.effects
        kills = bool((LIFT | EXILE).intersection(ops))
        if "indestructible" not in keywords(victim):
            kills |= bool(DESTROY.intersection(ops) or number(ops.get("damage")) >= number(victim.get("q"), 100))
        if kills:
            self.remedies.append((play, ref, card))

    def _reward(self, engine, partner):
        key = engine["id"], partner["id"]
        if key not in self.reward:
            self.reward[key] = _event_value(engine, partner, self.silenced)
        return self.reward[key]

    def _continuation(self, engines, added, spent):
        best, pair = 0., None
        fresh = {card["id"] for card in added}
        for c in self.board.hand[:14]:
            if c["id"] in spent or "Land" in c.get("t", ""):
                continue
            # Saving an offered spell for a trigger already in play creates
            # no new opportunity. Count only the engines this line adds.
            ready = c["id"] in self.board.castable
            rewards = [(self._reward(engine, c), engine["id"]) for engine in engines
                       if not ready or engine["id"] in fresh]
            total = min(12., sum(gain for gain, _ in rewards)) * .58
            if total and self.race and self.race.safe and not self.silenced and (wave := batch(c)):
                prevention = shield(self.board, self.race.rival)
                per_entry = sum(
                    number(e.get("effects", {}).get(k, {}).get("damage_each_opponent")) >> prevention
                    for e in engines if not ready or e["id"] in fresh
                    for k, rule in e.get("forecast", {}).items()
                    if rule.get("trigger") == "creature.enter" and rule.get("controller_event") and not rule.get("self_only")
                )
                if per_entry * number(wave["tokens"]) >= self.race.life:
                    total += 55.
            if not total or total <= best:
                continue
            price = printed_price(c)
            if "Creature" not in c.get("t", ""):
                price["GENERIC"] = max(0, price["GENERIC"] + self.tax)
            if self.funds.can_untap_into(price, spent, added):
                best, pair = total, (max(rewards)[1], c["id"])
        return best, pair

    def _engine_line(self, plan, spent):
        engines = [c for c in self.engines if c["id"] not in spent]
        added, immediate = [], 0.
        self.ordered_trigger = False
        for play in plan:
            if play.candidate.kind != "cast":
                continue
            card = source(self.board, play.candidate)
            for engine in engines:
                benefit = self._reward(engine, card)
                if benefit and engine in added:
                    self.ordered_trigger = True
                immediate += benefit
            if temporary_cast(self.board, play.candidate):
                continue
            if any(t in card.get("t", "") for t in ("Artifact", "Creature", "Enchantment", "Planeswalker")):
                added.append(card)
                if self._engine(card):
                    engines.append(card)
        future, pair = self._continuation(engines, added, spent) if engines else (0., None)
        return added, min(18., immediate), future, pair

    def _combat(self, spent, tapped, added, price):
        """Stress a visible return attack and a single, still payable, relevant response."""
        if not self.supports_race or not (self.critical.intersection(tapped | spent) or self.remedies or self.prevention):
            return 0., None
        before, first_hit = next_attack(self.board)
        guards = [c for c in added if "p" in c and not c.get("tap") and not any(
            n.get("enters_tapped") for n in c.get("forecast", {}).values())]
        guard = max(guards, key=lambda c: number(c.get("q")), default=None)
        exposed, hit = next_attack(self.board, excluded=spent | tapped, new_guard=guard)
        penalty = 0.
        if exposed and not before:
            penalty = -90.
        elif hit > first_hit:
            penalty = -min(12., (hit - first_hit) * 2.)
        best = 0., None
        if exposed and self.prevention:
            for ref, cost in self.prevention:
                if ref not in spent and self.funds.pay(cost, spent | tapped) is not None:
                    return 12., ref
        for play, target, card in self.remedies[:3]:
            if target in spent or play.consumes.intersection(spent):
                continue
            # Floating mana will empty at the step boundary. Only reserve
            # responses that the remaining untapped permanents can support.
            if sum(self.funds.pool.values()) or self.funds.pay(price + self.prices[id(play)], spent) is None:
                continue
            fatal, harm = next_attack(self.board, excluded=spent | tapped | {target}, new_guard=guard)
            life = self.board.me["life"] - number(description(card).get("life_payment"))
            if fatal or harm >= life or harm >= hit:
                continue
            gain = 15. if exposed else min(5., hit - harm)
            if gain > best[0]:
                best = gain, card["id"]
        if exposed and self.prevention and not best[1]:
            # A cheaper development line or a pass can still keep a real answer.
            return -90., None
        return penalty + best[0], best[1]

    def evaluate(self, plan, price, payment):
        self.examined += 1
        spent, tapped = payment
        added, immediate, future, pair = self._engine_line(plan, spent)
        defense, reserved = self._combat(spent, tapped, added, price)
        unlock, partner = self._unlock(added, spent)
        if unlock > future and defense >= 0:
            future, pair = unlock, partner
        if pair and pair[1] == reserved:
            # A response used on the opponent's turn is not a second trigger at the next untap.
            future, pair = 0., None
        purpose = ""
        if defense > 0:
            purpose = "Leave an answer available for the return attack"
        elif immediate:
            purpose = ("Put the payoff in play before the spell that triggers it" if self.ordered_trigger
                       else "Use an ability already in play")
        elif pair and pair == partner:
            purpose = "Develop the mana for a creature we can cast after untapping"
        elif pair:
            purpose = "Set up a matching spell for the next untap"
        bonus = 0.
        if self.race and defense >= 0:
            bonus, action = self.race.estimate(plan, spent, tapped, added, self.silenced)
            purpose = action or purpose
        return Continuation(immediate + future + defense + bonus, purpose, pair)


def pivotal_guards(board):
    """Which defenders participate in a payable finish after our next untap?"""
    if len(board.players) != 2 or len(board.hand) > 14 or board.kind != "combat.blockers":
        return set()
    life = next(p["life"] for s, p in board.players.items() if s != board.seat)
    vital = set()
    funds = resources(board)
    allies = board.boards[board.seat]
    for card in board.hand:
        if not card.get("m") or not funds.can_untap_into(printed_price(card)):
            continue
        if description(card).get("power_sweep"):
            eligible = [c["id"] for c in allies if number(c.get("p")) >= life]
            if len(eligible) == 1:
                vital.add(eligible[0])
        direct = burn(card, len(funds.later))
        if direct >= life:
            continue
        rewards = {}
        for body in allies:
            for key, note in body.get("forecast", {}).items():
                if note.get("own_cast") and matches(note, card):
                    ops = body.get("effects", {}).get(key, {})
                    rewards[body["id"]] = rewards.get(body["id"], 0) + number(
                        ops.get("damage_each_opponent")) + number(ops.get("drain_each_opponent"))
        total = sum(rewards.values()) + direct
        vital.update(ref for ref, n in rewards.items() if total - n < life <= total)
    return vital

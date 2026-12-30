"""A shortlist of normalized, paid offers. Each plan executes exactly its first choice."""
from __future__ import annotations

from collections import Counter
from itertools import chain, combinations

from .local_ai_budget import resources
from .local_ai_discounts import discounted_pairs
from .local_ai_dynamics import source, targets
from .local_ai_features import description
from .local_ai_horizon import Horizon, available_payments
from .local_ai_interactions import cast_damage
from .local_ai_intent import facts, matches
from .local_ai_observation import keywords, number
from .local_ai_outlook import _hits, _ready
from .local_ai_planning import Play, _compatible, _fits, _followup_score, _pool, _priority_order
from .local_ai_strategy import goals
from .local_ai_native import sequences, verify
from .local_ai_payment_order import tap_for_line


def _price(play):
    """Count the chosen X even when the base cost quote excludes its variable part."""
    choice = play.candidate
    if choice.kind == "activate":
        cost = choice.action.get("cost_summary") or {}
        return Counter(cost.get("m") or {})
    price = play.price.copy()
    x = number(choice.choices.get("x"))
    if x:
        option = next((o for o in choice.action.get("cost_options", ())
                       if o["id"] == choice.choices.get("cost_option")), {})
        spec = (option.get("choice_schema") or {}).get("x", {})
        if spec.get("payment") != "life":
            price["GENERIC"] += x
    return price


def _equipment_price(board, plan, prices):
    # The mana discount is real only if the reducer is cast before equipping.
    combined = sum((prices[id(p)] for p in plan), start=Counter())
    enablers = []
    reduction = 0
    for p in plan:
        if p.candidate.kind != "cast":
            continue
        saving = -sum(number(n.get("equip_adjustment")) for n in facts(source(board, p.candidate)))
        if saving > 0:
            enablers.append(p)
            reduction += saving
    if reduction:
        for action in plan:
            if action.candidate.kind == "activate" and "attach" in action.candidate.effects:
                combined["GENERIC"] -= min(reduction, prices[id(action)]["GENERIC"])
    if all(p.candidate.kind == "cast" for p in plan):
        enablers = []
    return combined, enablers


def _lead(board, line):
    def order(play):
        cards = [source(board, p.candidate) for p in line if p is not play]
        engine = source(board, play.candidate)
        triggers = sum(note.get("own_cast", False) and matches(note, card)
                       for note in facts(engine) for card in cards)
        benefits = sum(goals(board).order_bonus(engine, other) for other in cards)
        return benefits, triggers, _priority_order(board, play)
    return max(line, key=order)


def _impact(board, action):
    hits = Counter(action.choices.get("damage_allocation") or {})
    if not hits:
        amount = number(action.effects.get("damage")) + number(action.effects.get("lose_life"))
        if amount:
            hits.update({s: amount for s in targets(action) if s in board.players and s != board.seat})
    if not hits or board.seat in hits:
        return {}
    bonus = cast_damage(board, source(board, action))
    if bonus:
        hits.update({s: bonus for s in board.players if s != board.seat})
    return hits


def _joint_finish(board, choices, budget):
    """Reconsider individual targets as a pair, including nonlethal setup actions."""
    if len(choices) < 2:
        return None
    pool, flexible = _pool(board)
    enemies = {s: player["life"] for s, player in board.players.items() if s != board.seat}
    burn, pumps, sweeps = [], [], []
    for choice in choices:
        play = Play.describe(board, (0., choice, ""))
        facts = description(source(board, choice))
        if facts.get("power_sweep"):
            sweeps.append(play)
        elif number(choice.effects.get("modify_stats_until_end_of_turn")) > 0:
            pumps.append(play)
        elif hits := _impact(board, choice):
            burn.append((play, hits))
    for pump in pumps[:8]:
        for sweep in sweeps[:8]:
            if not budget.expand():
                return None
            shared = pump.targets & sweep.targets
            # The targeted creature supplies the power, it is not a removal victim.
            if (not shared or pump.consumes & sweep.consumes or shared & (sweep.consumes | pump.consumes)
                    or not _fits(_price(pump) + _price(sweep), pool, flexible)):
                continue
            buff = pump.candidate.effects["modify_stats_until_end_of_turn"]
            if any(board.controller.get(r) == board.seat
                   and number(board.cards[r].get("p")) < min(enemies.values())
                   <= number(board.cards[r].get("p")) + buff for r in shared):
                return 337., pump.candidate, "Increase the power that the next spell can use"
    if len(enemies) < 2:
        return None
    for (one, a), (two, b) in combinations(burn[:18], 2):
        if not budget.expand():
            return None
        if not _compatible(one, two) or any(a[s] + b[s] < life for s, life in enemies.items()):
            continue
        if not _fits(_price(one) + _price(two), pool, flexible):
            continue
        for first, hits, second in ((one, a, two), (two, b, one)):
            if any(s in enemies and hits[s] >= enemies[s] for s in second.targets):
                continue
            return 355., first.candidate, "Spread the available damage across the remaining players"
    return None


class SequenceSearch:
    """Compare compatible lines, optionally ranking deeper sequences in Rust."""

    def __init__(self, evaluator, *, look_ahead=True, native=True):
        self.after_combat = None
        self.native = native
        self.evaluator = evaluator
        self.look_ahead = look_ahead
        self.reset()

    def reset(self):
        self.visited = self.examined = 0
        self.native_nodes = self.mana_previews = 0
        self.native_ms = 0.
        self.native_pruned = self.native_skipped = False
        self.pending = self.payment = None

    def select(self, board, best, shortlist, budget):
        top = self._select(board, best, shortlist, budget)
        if (self.look_ahead and self.evaluator.passing and not budget.exhausted
                and (pause := self._attack_first(board, top))):
            self.pending = self.payment = None
            return 1., self.evaluator.passing, pause
        funding = board.reserve_prices.get(top[1].action["id"])
        if self.payment and self.payment[0] is top[1]:
            funding = self.payment[1:]
        if funding and not budget.exhausted:
            mana = tap_for_line(board, self.evaluator.mana_actions, *funding)
            if mana is not None:
                self.pending = None
                return top[0], mana, "Use spare mana first to preserve a color for the next payment"
        return top

    def _attack_first(self, board, top):
        """Keep mana through a free attack. Reconsider on a stack change or a new turn."""
        score, move, _ = top
        if (len(board.players) != 2 or board.turn.get("active") != board.seat or board.stack
                or move.kind != "cast" or score > 301 or any(len(g) > 14 for g in board.boards.values())):
            return None
        phase = board.turn.get("phase")
        history = getattr(self.evaluator, "history", None)
        if not history:
            return None
        key = (history.identity, history.turn)
        if phase == "combat" and self.after_combat and self.after_combat[0] == key and score < 100:
            _, ref, reserve = self.after_combat
            if any(c["id"] == ref for c in board.hand) and ref != move.action.get("card"):
                funds = resources(board)
                if funds.pay(reserve) is not None and funds.pay(reserve + _price(Play.describe(board, top))) is None:
                    return "Save mana for the clearing spell after combat"
        if phase != "precombat_main" or board.turn.get("step") != "main":
            return None
        self.after_combat = None
        spell = source(board, move)
        wipe = number(move.effects.get("damage_fixed_set")) if move.effects.get("_creature_sweep") else 0
        if not wipe and "haste" not in keywords(spell):
            return None
        enemy = next(s for s in board.players if s != board.seat)
        if any("p" in u and not u.get("tap") for u in board.boards[enemy]) or any(resources(board).pool.values()):
            return None
        ready = [c for c in board.boards[board.seat] if _ready(c) and number(c.get("p")) > 0
                 and c["id"] not in board.mana_sources]
        if wipe and spell.get("id") and not move.effects.get("_opponents_only"):
            if any("indestructible" not in keywords(c) and wipe >= number(c.get("q")) - number(c.get("dmg"))
                   for c in ready):
                self.after_combat = key, spell["id"], _price(Play.describe(board, top))
                return "Use the open attack before clearing both boards"
        elif ready and any(note.get("trigger") == "combat.declaration"
                           for group in board.boards.values() for c in group for note in facts(c)):
            # A simple one-creature finish avoids depending on a group declaration.
            for trick in self.evaluator.combinations:
                amount = number(trick.effects.get("modify_stats_until_end_of_turn"))
                if amount <= 0 or "Instant" not in source(board, trick).get("t", ""):
                    continue
                refs = targets(trick)
                for attacker in ready:
                    if refs != (attacker["id"],):
                        continue
                    stronger = {**attacker, "p": number(attacker["p"]) + amount}
                    if _hits(board, enemy, [stronger], [])[0] and not _hits(board, enemy, [attacker], [])[0]:
                        return "Save the finishing trick for a single attacker"
        return None

    def _select(self, board, best, shortlist, budget):
        # The form adapter has an emergency answer. Prefer the offer with
        # modes, prices, sacrifices and targets already bound to its effects.
        selected = self.evaluator.best or best
        if (budget.exhausted or board.stack or board.turn.get("active") != board.seat or selected[0] >= 340):
            return selected
        finish = _joint_finish(board, self.evaluator.combinations, budget)
        if finish:
            return finish
        if not self.evaluator.casts or selected[0] >= 60:
            return selected
        offers = [Play.describe(board, row) for row in self.evaluator.casts]
        prices = {id(play): _price(play) for play in offers}
        horizon = (self.look_ahead and board.turn.get("phase") in ("precombat_main", "postcombat_main")
                   and board.turn.get("step") == "main" and not board.combat.get("atk")
                   and len(board.hand) <= 16 and len(board.boards[board.seat]) <= 30)
        options = []
        for play in offers[:6]:
            payment = available_payments(board, (play,), prices[id(play)])
            if payment is not None:
                options.append(((play.score, play.candidate, play.reason), (play,), prices[id(play)], payment, False))
        discounts = discounted_pairs(board, offers, prices, resources(board), budget) if horizon else ()
        ordinary = sequences(board, offers, prices, budget, self, horizon)
        for plan, ordered, adjusted in chain(discounts, ((line, fixed, None) for line, fixed in ordinary)):
            if self.visited >= 48 or not budget.expand():
                return selected
            if not all(_compatible(a, b) for a, b in combinations(plan, 2)):
                continue
            price, enablers = _equipment_price(board, plan, prices) if adjusted is None else (adjusted, ())
            payment = available_payments(board, plan, price)
            if payment is None or (ordered and not verify(board, plan, price, self)):
                continue
            self.visited += 1
            score, reason = _followup_score(board, plan)
            score -= 6 * (len(plan) - 1)
            lead = plan[0] if ordered else enablers[0] if enablers else _lead(board, plan)
            if adjusted is not None:
                reason = "Cast the instant or sorcery first to unlock the lower price"
            elif enablers:
                reason = "Reduce the equipment cost before activating it"
            elif any(p.candidate.kind == "activate" for p in plan):
                reason = "Leave room to equip and develop another permanent"
            sequence = (lead, *(p for p in plan if p is not lead))
            if self.evaluator.use_model or len(board.players) > 2:
                delta = self.evaluator.estimate.improvement(board, [p.candidate for p in sequence])
                if delta <= -100:
                    continue
                score += max(-8, min(8, delta * 6))
            row = score, lead.candidate, reason
            if score > selected[0]:
                selected = row
                self.payment = lead.candidate, prices[id(lead)], price - prices[id(lead)]
            if horizon:
                options.append((row, sequence, price, payment, adjusted is not None))
        if not horizon or selected[0] >= 60 or not options:
            return selected
        return self._compare(board, selected, offers, prices, options, budget)

    def _compare(self, board, incumbent, offers, prices, options, budget):
        """Use a common horizon for the best plan and a few diverse alternatives."""
        ordered = sorted(options, key=lambda opt: -opt[0][0])
        if not any(row[1] is incumbent[1] and row[0] == incumbent[0] for row, *_ in ordered):
            return incumbent
        horizon = Horizon(board, offers, prices)
        if not (horizon.race or horizon.engines or horizon.remedies or horizon.critical or any(
                horizon._engine(source(board, p.candidate)) for p in offers)):
            return incumbent
        # Keep a single-play alternative for up to four different lead cards.
        diverse, rest, seen = [], [], set()
        for item in ordered:
            key = item[0][1].action["id"]
            if key not in seen and len(diverse) < 4:
                diverse.append(item)
                seen.add(key)
            else:
                rest.append(item)
        best, intention = None, None
        for row, plan, price, payment, discounted in (diverse + rest)[:8]:
            if not budget.expand():
                return incumbent
            change = horizon.evaluate(plan, price, payment)
            score = row[0] + change.value
            if best is None or score > best[0]:
                best = score, row[1], row[2] if discounted else change.purpose or row[2]
                intention = change.partner
                first = prices[id(plan[0])]
                self.payment = row[1], first, price - first
        self.examined = horizon.examined
        if best[0] < 0 and self.evaluator.passing:
            if horizon.prevention:
                return 1., self.evaluator.passing, "Keep mana available to prevent a lethal return attack"
            return 1., self.evaluator.passing, "Preserve the blocker needed to survive the return attack"
        self.pending = intention
        return best

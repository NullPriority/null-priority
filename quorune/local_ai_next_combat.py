"""Bounded combat forecasts from public combatants and the current projected domains.

A forecast is a ranking hint. Only declarations built from the authenticated
seat's own offer can ever be submitted. No future random outcome is sampled.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from itertools import chain, combinations, product
from math import prod

from .local_ai_combat import _lethal_threshold
from .local_ai_clock import next_burn
from .local_ai_losses import LossTable
from .local_ai_damage import on_declaration
from .local_ai_exchange import Unit, exchange, intercept, on_attack
from .local_ai_replies import exposure
from .local_ai_horizon import pivotal_guards


class Combat:
    def __init__(self, board, budget, threats):
        self.b = board
        board.damage_previews = 0
        self.budget = budget
        self.threats = threats
        self.units = {c["id"]: Unit.read(c, board) for cards in board.boards.values() for c in cards if "p" in c}
        self.memo = {}
        self.forecasts = {}
        self.free = set(board.context.get("unblockable_attackers", ()))
        self.home = board.seat
        self.enemies = [s for s in board.players if s != self.home]
        self.by_seat = {s: [self.units[c["id"]] for c in cards if c["id"] in self.units]
                        for s, cards in board.boards.items()}
        self.return_units = {
            s: [Unit.read(c, board) for c in on_attack([c for c in board.boards[s] if "p" in c])]
            for s in self.enemies
        }
        self.return_risk = {}
        self.pivotal = pivotal_guards(board)
        self.losses = LossTable(board)
        self.base_units = self.units
        self.bonus_sources = frozenset(
            c["id"] for c in board.boards[self.home]
            if c["id"] in self.units and any(note.get("self_attack") for note in c.get("forecast", {}).values())
        )
        self.boosted = {(): self.units}
        self.signature = ()
        self.declaration_hits = 0

    def _declare(self, plan):
        """An attack bonus applies only if its source actually attacks in this line."""
        self.signature = tuple(sorted(self.bonus_sources.intersection(plan)))
        if self.signature not in self.boosted:
            cards = [self.b.cards[r] for r in self.signature]
            rest = [c for c in self.b.boards[self.home] if c["id"] not in self.bonus_sources and "p" in c]
            units = {c["id"]: Unit.read(c, self.b) for c in on_attack(cards + rest)}
            self.boosted[self.signature] = {**self.base_units, **units}
        self.units = self.boosted[self.signature]

    def pair(self, attack, group):
        key = self.signature, attack, tuple(sorted(group))
        if key not in self.memo:
            from .local_ai_preview import projected_exchange
            unit, guards = self.units[attack], [self.units[b] for b in group]
            result = None
            if guards and self.b.damage_previews < 20 and not self.budget.exhausted and self.budget.expand():
                result = projected_exchange(unit, guards)
                self.b.damage_previews += int(result is not None)
            self.memo[key] = result if result is not None else exchange(unit, guards)
        return self.memo[key]

    def harm(self, seat, attacks, blocks):
        life = self.b.players[seat]["life"]
        poison = 10 - self.b.players[seat].get("poison", 0)
        by_attack = defaultdict(list)
        for defender, ref in blocks.items():
            by_attack[ref].append(defender)
        loss = benefit = infect = gained = 0
        dealt = self.declaration_hits
        dead = dealt >= life
        fallen = set()
        for ref in attacks:
            result = self.pair(ref, by_attack[ref])
            attacker = self.units[ref]
            if self.losses.events:
                fallen.update(result.casualties)
                if result.lost:
                    fallen.add(ref)
            if "infect" in attacker.abilities:
                infect += result.damage
            else:
                dealt += result.damage
            if attacker.commander:
                card = self.b.cards[ref]
                prior = sum(row.get("amount", 0) for row in self.b.players[seat].get("cmd_dmg", ())
                            if row.get("cid") in (card.get("cmd_id"), card.get("cid")))
                dead |= prior + result.damage >= 21
            dealt -= result.healed
            gained += result.gain
            loss += result.killed + 18 * len(self.pivotal.intersection(result.casualties))
            benefit += result.lost - .55 * result.gain
        dead |= dealt >= life or infect >= poison
        # Combat damage can end the game before triggers get a chance to resolve.
        if not dead and fallen:
            dealt += self.losses.combat_delta(seat, fallen)
            dead = dealt >= life
        if not dead and seat != self.home and self.losses.can_finish:
            dead = self.losses.after_attack(seat, frozenset(fallen), life - dealt, self.budget)
        danger = (1.1 + 8 / max(4, life)) * dealt + 4 * infect
        return (1000 if dead else 0) + danger + loss - benefit, loss, benefit, dealt, bool(dead), gained

    def defense(self, seat, attacks, domains, initial, legal, limit):
        """Minimize the defender's harm using only that defender's visible combat facts."""
        best = self.harm(seat, attacks, initial), initial
        if not domains:
            return best
        choices = [(None, *options) for options in domains.values()]
        if prod(map(len, choices)) <= limit:
            for row in product(*choices):
                if not self.budget.expand():
                    break
                blocks = {b: a for b, a in zip(domains, row, strict=True) if a}
                if not legal(blocks):
                    continue
                harm = self.harm(seat, attacks, blocks)
                if harm[0] < best[0][0]:
                    best = harm, blocks
            return best
        # On wider boards, consider several greedy assignments including multi-blocks.
        for order in (sorted(attacks, key=lambda a: -self.units[a].hit),
                      sorted(attacks, key=lambda a: sum(a in d for d in domains.values()))):
            chosen = {}
            for attack in order:
                if not self.budget.expand():
                    return best
                options = [b for b, refs in domains.items() if attack in refs and b not in chosen]
                options.sort(key=lambda b: self.units[b].cost)
                minimum = 2 if "menace" in self.units[attack].abilities else 1
                base = self.harm(seat, attacks, chosen)[0]
                group = ()
                for size in range(minimum, 3):
                    for probe in combinations(options[:6], size):
                        if not self.budget.expand():
                            return best
                        trial = {**chosen, **dict.fromkeys(probe, attack)}
                        if not legal(trial):
                            continue
                        harm = self.harm(seat, attacks, trial)
                        if harm[0] < base:
                            base, group = harm[0], probe
                chosen.update(dict.fromkeys(group, attack))
            if legal(chosen):
                harm = self.harm(seat, attacks, chosen)
                if harm[0] < best[0][0]:
                    best = harm, chosen
        return best

    def cover_attackers(self, plan):
        # Consider one chosen color per previously offered, still-ready enabler.
        # Real blockers and activations still require fresh engine offers.
        covered = {}
        for source, (targets, colors) in getattr(self.b, "cover", {}).items():
            if source in plan or source not in self.units or self.units[source].tapped:
                continue
            options = []
            for ref, seat in plan.items():
                if ref not in targets or ref in covered or ref in self.free:
                    continue
                guards = [g for g in self.by_seat[seat] if intercept(g, self.units[ref])]
                if not guards:
                    continue
                common = colors
                for guard in guards:
                    common = common.intersection(self.b.cards[guard.ref].get("colors") or ("colorless",))
                if common:
                    threshold = _lethal_threshold(self.b.players[seat], self.b.cards[ref])
                    options.append((self.units[ref].hit >= threshold, self.units[ref].hit, ref))
            if options:
                covered[max(options)[-1]] = source
        return covered

    def defend(self, seat, refs, covered):
        key = self.signature, seat, tuple(sorted(refs)), tuple(sorted(covered))
        if key not in self.forecasts:
            domains = {}
            for guard in self.by_seat[seat]:
                colors = self.b.cards[guard.ref].get("colors") or ("colorless",)
                legal = [r for r in refs if r not in self.free and r not in covered
                         and getattr(self.b, "shield_colors", {}).get(r) not in colors
                         and intercept(guard, self.units[r])]
                if legal:
                    domains[guard.ref] = legal
            menace = [r for r in refs if "menace" in self.units[r].abilities]
            def valid(blocks):
                return all(sum(t == r for t in blocks.values()) != 1 for r in menace)
            self.declaration_hits = on_declaration(self.b, self.home, refs)
            result, selected = self.defense(seat, refs, domains, {}, valid, 48)
            casualties = set()
            for attacker in refs:
                group = [r for r, blocked in selected.items() if blocked == attacker]
                outcome = self.pair(attacker, group)
                casualties.update(outcome.casualties)
                if outcome.lost:
                    casualties.add(attacker)
            self.forecasts[key] = result, frozenset(casualties)
            self.declaration_hits = 0
        return self.forecasts[key]

    def counterattack(self, plan, defeated, exhausted=(), gone=frozenset()):
        guards = [g for g in self.by_seat[self.home] if not g.tapped and g.ref not in exhausted
                  and g.ref not in gone and (g.ref not in plan or "vigilance" in g.abilities)]
        key = tuple(g.ref for g in guards), tuple(sorted(defeated)), frozenset(gone)
        if key not in self.return_risk:
            self.return_risk[key] = exposure(self, guards, defeated, gone)
        return self.return_risk[key]

    def _fragile_defense(self, plan, gone, damage):
        """An undefended clock can be safer than relying on that same creature as the only guard."""
        if len(self.enemies) != 1 or damage <= 0:
            return False
        enemy = self.enemies[0]
        remaining = self.b.players[enemy]["life"] - damage
        if remaining <= 0:
            return False
        for ref in plan:
            unit = self.base_units[ref]
            if (ref in gone or unit.hit < remaining or "vigilance" in unit.abilities
                    or "infect" in unit.abilities or not unit.can_block):
                continue
            # Include creatures that might untap. Do not depend on a one-use
            # protection grant, a pump from this attack or an imagined draw.
            if any(guard.ref not in gone and intercept(replace(guard, tapped=False), unit)
                   for guard in self.by_seat[enemy]):
                continue
            if not self.budget.expand():
                return False
            if self.counterattack({}, set(), (ref,))[0] >= self.b.me["life"]:
                return True
        return False

    def attack_value(self, plan):
        self._declare(plan)
        harm = 0.
        healed = 0
        dead, gone = set(), set()
        follow_up = False
        damage = 0
        covered = self.cover_attackers(plan)
        for s in self.enemies:
            refs = [r for r, target in plan.items() if target == s]
            if not refs:
                continue
            result, casualties = self.defend(s, refs, covered)
            _, losses, cost, damage, lethal, gain = result
            gone.update(casualties)
            healed += gain
            if lethal:
                dead.add(s)
                harm += 120 + 24 * self.threats.get(s, 0)
            else:
                # Trading with one opponent leaves a third player untouched.
                if len(self.enemies) == 1 and damage > 0:
                    burn = next_burn(self.b)
                    follow_up = burn < self.b.players[s]["life"] <= damage + burn
                share = 1. if len(self.enemies) == 1 else .45 + self.threats.get(s, 0)
                harm += share * (losses * .91 + damage * (1 + 9 / max(5, self.b.players[s]["life"])))
            harm -= cost * 1.08
        if len(dead) == len(self.enemies):
            return 10000 - len(plan)
        exposed, pressure = self.counterattack(plan, dead, covered.values(), gone)
        margin = self.b.me["life"] + healed - exposed
        if margin <= 0:
            harm -= 250
        elif follow_up:
            harm += 26
        elif exposed and margin <= 3 and not dead:
            fastest = min((self.b.players[s]["life"] for s in self.enemies), default=20)
            if len(self.enemies) == 1:
                fastest -= damage
            if self._fragile_defense(plan, gone, damage):
                # Both lines lose to a missing guard. Prefer collecting the
                # damage and life now, while keeping a smaller safety margin.
                harm -= (4 - margin) * 2
            elif fastest > self.b.future_damage[self.home]:
                harm -= (4 - margin) * 6
            elif plan and any(self.b.players[s].get("hand_n", 0) > 0 for s in self.enemies):
                # Stress the line without assuming the identity of a hidden
                # card. A single missing blocker can erase a narrow margin.
                retained = [g for g in self.by_seat[self.home] if g.ref not in plan
                            and g.ref not in covered.values() and not g.tapped and g.can_block]
                if retained and len(retained) <= 8 and self.budget.expand():
                    guard = max(retained, key=lambda g: g.health + 2 * ("lifelink" in g.abilities))
                    stressed, _ = self.counterattack(plan, dead, (*covered.values(), guard.ref), gone)
                    if stressed >= self.b.me["life"] + healed:
                        harm -= 16
        return harm - pressure - exposed * (.45 if len(self.enemies) > 1 else .3)

    def _partial_attacks(self, lanes):
        """Try intermediate groups without enumerating the token board's power set."""
        ranked = []
        for seat, refs in lanes:
            if not self.budget.expand():
                return

            def order(ref):
                unit = self.base_units[ref]
                guards = sum(intercept(g, unit) for g in self.by_seat[seat])
                if ref in self.free or guards == 1 and "menace" in unit.abilities:
                    guards = 0
                loses_block = unit.can_block and "vigilance" not in unit.abilities
                return guards, loses_block, -unit.hit, unit.cost

            group = sorted(refs, key=order)
            ranked.append((seat, group))
            yield dict.fromkeys(group[:(len(group) + 1) // 2], seat)
        # Price one medium attack per rival before trying smaller reserves.
        for reserve in (2, 1):
            for seat, group in ranked:
                if len(group) - reserve >= 2:
                    yield dict.fromkeys(group[:-reserve], seat)

    def attack(self, domains, initial, valid):
        # Preserve the engine-constrained, complete baseline before any branching.
        best = self.attack_value(initial), initial
        if best[0] > 9000:
            return initial
        self._declare({})
        alternatives = [{}]
        lanes, neighbors = [], []
        for enemy in sorted(self.enemies, key=lambda s: -self.threats.get(s, 0)):
            available = [r for r in domains if enemy in domains[r] and self.units[r].hit]
            alternatives.append(dict.fromkeys(available, enemy))
            alternatives.append({r: enemy for r in available if self.units[r].abilities &
                                 {"vigilance", "flying", "menace", "trample"} or r in self.free})
            if len(domains) > 4 and len(available) >= 3:
                lanes.append((enemy, available))
        if len(domains) <= 4:
            alternatives.extend({r: a for r, a in zip(domains, row) if a}
                                for row in product(*[(None, *d) for d in domains.values()]))
        else:
            for r, choices in domains.items():
                neighbors.append({k: v for k, v in initial.items() if k != r})
                neighbors.extend({**initial, r: seat} for seat in choices)
        seen = {tuple(sorted(initial.items()))}
        for plan in chain(alternatives, self._partial_attacks(lanes), neighbors):
            key = tuple(sorted(plan.items()))
            if key in seen or not valid(plan):
                continue
            seen.add(key)
            if not self.budget.expand():
                break
            score = self.attack_value(plan)
            if self.budget.exhausted:
                break
            if score > best[0] + .1:
                best = score, plan
        return best[1]


def improve(board, field, answer, budget, threats):
    """Only simple unpriced declarations are searched. Keep complex grants intact."""
    ctx = board.context
    constraints = ctx.get("declaration_constraints") or {}
    rows = field.get("rows", ())
    if (not rows or len(rows) > 14 or constraints.get("costed_options")
            or constraints.get("conditional_attack_groups") or constraints.get("requirements")
            or constraints.get("restrictions") or ctx.get("declaration_costs")
            or constraints.get("capacities") or any(len(group) > 20 for group in board.boards.values())):
        return answer
    attack = field["name"] == "attackers"
    domains = {r["value"]: [o["value"] for o in r["options"]] for r in rows}
    units = Combat(board, budget, threats)
    if not set(domains).issubset(units.units):
        return answer
    if attack:
        if any(set(choices) - set(units.enemies) for choices in domains.values()) or not ctx.get("allows_empty_attack", True):
            return answer
        return units.attack(domains, answer, lambda plan: True)
    attackers = set(r for refs in domains.values() for r in refs)
    attackers.update(r for r, s in board.combat.get("atk", {}).items() if s == board.seat)
    if not attackers.issubset(units.units) or len(attackers) > 15:
        return answer
    def valid(blocks):
        return not any(0 < sum(r == target for r in blocks.values()) < count
                       for target, count in field.get("minimum_group_sizes", {}).items())
    return units.defense(board.seat, sorted(attackers), domains, answer, valid, 640)[1]

"""Forecast public sacrifice and death triggers without borrowing a live game or another seat's view."""
from __future__ import annotations

from dataclasses import dataclass

from .local_ai_damage import shield
from .local_ai_observation import number, value


@dataclass(frozen=True)
class Event:
    ref: str
    owner: str
    cause: str
    scope: str
    kind: str
    amount: int

    def sees(self, ref, owner):
        if self.scope == "own":
            return self.owner == owner
        if self.scope == "self":
            return ref == self.ref
        return self.scope == "any" or self.scope == "other" and ref != self.ref


class LossTable:
    """One decision's released sources. No future draw or response is sampled."""

    def __init__(self, board):
        self.board = board
        self.events = []
        self.outlets = []
        self.growth = {}
        self.cache = {}
        self.can_finish = False
        for seat, group in board.boards.items():
            for card in group:
                ref = card["id"]
                for note in card.get("forecast", {}).values():
                    if note.get("silences_creature_events"):
                        self.events.clear()
                        return
                    if row := note.get("loss_trigger"):
                        self.events.append(Event(ref, seat, *row))
                    if seat == board.seat:
                        if note.get("repeatable_sacrifice"):
                            self.outlets.append(ref)
                        if n := note.get("sacrifice_growth"):
                            self.growth[ref] = n
        self.enemies = [s for s in board.players if s != board.seat]
        self.barriers = {s: shield(board, s) for s in board.players} if self.events else {}
        self.prevention = max(self.barriers.values(), default=0)
        # Avoid committing the board through a rival's visible damage or drain engine.
        self.can_finish = bool(self.enemies and self.outlets and self.events) and not any(
            e.owner != board.seat and (e.scope == "any" or e.scope == "other") for e in self.events
        )

    def combat_delta(self, seat, dead):
        """All bodies in a simultaneous trade see the other departures, including dying observers."""
        lost = healed = 0
        for event in self.events:
            if event.cause != "death":
                continue
            count = sum(event.sees(ref, self.board.controller.get(ref)) for ref in dead)
            if event.owner == seat:
                if event.kind == "drain":
                    healed += count * event.amount
                continue
            # A directed ping in a pod need not be aimed at this defender.
            if event.kind in ("aim", "power") and len(self.enemies) != 1:
                continue
            amount = self.amount(event, 0)
            if event.kind not in ("drain", "loss"):
                amount >>= self.barriers[seat]
            lost += count * amount
        return lost - healed

    def amount(self, event, previous):
        if event.kind != "power":
            return event.amount
        card = self.board.cards[event.ref]
        return max(0, int(number(card.get("p"))) + self.growth.get(event.ref, 0) * previous)

    def _reward(self, victim, gone, previous):
        result = 0
        for event in self.events:
            if (event.ref in gone or event.owner != self.board.seat
                    or not event.sees(victim, self.board.seat)):
                continue
            if event.kind in ("aim", "power") and len(self.enemies) != 1:
                continue
            amount = self.amount(event, previous)
            if event.kind not in ("drain", "loss"):
                amount >>= self.prevention
            result += amount
        return result

    def reach(self, source, options, gone, budget, goal=None):
        """Subset search. Keep the best payoff for each surviving board and stop at the first sufficient depth."""
        key = source, gone
        if goal is None and key in self.cache:
            return self.cache[key]
        if len(options) > 8 or not options or source in gone:
            return 0, None
        remaining = max(0, budget.limit - budget.expansions)
        # A combat forecast shares its budget with the remaining attack and block alternatives.
        allowance = min(260 if goal is not None else 200, remaining // 2)
        best = (0, None)
        frontier = {gone: (0, None)}
        for depth in range(min(len(options), 7)):
            following = {}
            for missing, (total, lead) in frontier.items():
                if source in missing:
                    continue
                for ref in options:
                    if ref in missing:
                        continue
                    if not allowance or not budget.expand():
                        return best
                    allowance -= 1
                    output = total + self._reward(ref, missing, depth)
                    first = lead or ref
                    if output > best[0]:
                        best = output, first
                    if goal is not None and output >= goal:
                        return best
                    now = missing | {ref}
                    if now not in following or following[now][0] < output:
                        following[now] = output, first
            frontier = following
        if goal is None:
            self.cache[key] = best
        return best

    def after_attack(self, seat, dead, remaining, budget):
        """Estimate a second main phase. The actual activation still needs a fresh priority grant."""
        if not self.can_finish or len(self.enemies) != 1 or seat == self.board.seat or remaining <= 0:
            return False
        bodies = tuple(c["id"] for c in self.board.boards[self.board.seat] if "p" in c and c["id"] not in dead)
        return any(self.reach(ref, bodies, dead, budget)[0] >= remaining for ref in self.outlets if ref not in dead)


@dataclass(frozen=True)
class Intent:
    identity: tuple
    turn: int
    source: str
    origin: str
    enemy: str
    triggers: frozenset
    previous: frozenset


def sacrifice_finish(board, candidate, history, budget):
    """Only the issued cost can start a line. Replan after each activation resolves."""
    if board.stack or set(candidate.choices) != {"cost_cards"}:
        return None
    action = candidate.action
    source = action.get("source")
    body = board.cards.get(source, {})
    notes = body.get("forecast", {})
    ability = action.get("ability") or ""
    note = notes.get(ability) or notes.get("ability:" + ability, {})
    cost = action.get("cost_summary") or {}
    costs = cost.get("choose_cost", ())
    if (not note.get("repeatable_sacrifice") or set(cost) != {"choose_cost"} or len(costs) != 1
            or costs[0].get("k") != "sacrifice_one" or costs[0].get("n") != 1 or source not in board.cards):
        return None
    form = action.get("form") or {}
    fields = form.get("fields", ())
    if (form.get("variants") or len(fields) != 1 or fields[0].get("name") != "cost_cards"
            or fields[0].get("control") != "refs" or fields[0].get("maximum") != 1
            or fields[0].get("minimum") != 1 or set(fields[0]) - {
                "name", "options", "label", "minimum", "maximum", "control", "required", "distinct"}):
        return None
    pool = {o["value"] for o in fields[0]["options"] if o.get("available", True)}
    refs = [r for r in costs[0].get("legal_refs", ()) if r in pool and board.controller.get(r) == board.seat
            and "p" in board.cards.get(r, {}) and board.cards[r].get("zone") == "bf"]
    if len(refs) > 8:
        return None
    table = LossTable(board)
    if not table.can_finish:
        return None
    refs.sort(key=lambda r: (r == source, value(board.cards[r])))
    enemy = max(table.enemies, key=lambda s: board.players[s]["life"])
    goal = board.players[enemy]["life"]
    damage, payment = table.reach(source, refs, frozenset(), budget, goal)
    if payment is None or damage < goal:
        return None
    # Multiple enemies require lethal to all without directed damage.
    fired = frozenset(board.cards[e.ref]["cid"] for e in table.events
                      if e.kind in ("aim", "power") and e.owner == board.seat and e.sees(payment, board.seat)
                      and board.cards[e.ref].get("cid"))
    candidate.choices["cost_cards"] = [payment]
    return Intent(history.identity, history.turn, source, body.get("cid"), enemy, fired,
                  frozenset(row["id"] for row in board.stack))


def follow_damage(board, candidate, history):
    """A continuation can prefer a player only on the just-created activation's own trigger."""
    plan = getattr(history, "finish", None)
    if (not plan or not plan.triggers or (plan.identity, plan.turn) != (history.identity, history.turn)
            or plan.enemy == board.seat or plan.enemy not in board.players
            or set(candidate.choices) != {"targets"} or len(candidate.choices["targets"]) != 1):
        return
    current = board.context.get("stack")
    trigger = board.cards.get(current, {})
    if (current in plan.previous or trigger.get("kind") != "triggered_ability"
            or trigger.get("ctl") != board.seat or trigger.get("cid") not in plan.triggers):
        return
    activation = next((i for i, row in enumerate(board.stack)
                       if row.get("kind") == "activated_ability" and row.get("ctl") == board.seat
                       and row.get("cid") == plan.origin
                       and ((row.get("trace") or {}).get("source") or {}).get("ref", plan.source) == plan.source), None)
    if activation is None or not any(row.get("id") == current for row in board.stack[:activation]):
        return
    schema = candidate.action.get("target_schema") or {}
    groups = schema.get("groups", ())
    if len(groups) != 1:
        return
    group, = groups
    key = group.get("id", "target")
    if (group.get("min") == 1 and group.get("max") == 1 and group.get("predicate", schema.get("predicate")) == "damageable"
            and plan.enemy in group.get("legal_refs", ()) and key in candidate.choices["targets"]):
        candidate.choices["targets"] = {key: [plan.enemy]}

"""Estimate how often a payoff can fire from the publicly relevant conditions and our own list."""
from __future__ import annotations

from collections import Counter
from math import prod

from .local_ai_intent import facts, mana_source, matches
from .local_ai_observation import number
from .local_ai_profile import roles


def _events(note):
    if note.get("self_only") or note.get("controller_event") is False:
        return ()
    if note.get("own_cast"):
        return note.get("cast_types") or ("noncreature" if note.get("noncreature") else "spell",)
    return {
        "land.enter": ("land",), "creature.enter": ("body",), "life.gained": ("life",),
        "token.create": ("tokens",), "counter.put": ("counters",),
        "creature.dies": ("sacrifice",), "permanent.sacrificed": ("sacrifice",),
        "card.drawn": ("selection",),
    }.get(note.get("trigger"), ())


def _trigger_reward(ops, note, weakest):
    damage = sum(number(ops.get(k)) for k in ("damage_each_opponent", "drain_each_opponent", "lose_life_each_opponent"))
    if damage >= weakest > 0:
        return 18.
    gain = 2 * max(0, number(note.get("controller_life")))
    return min(12., 3 * damage + gain + 5 * number(ops.get("draw"))
               + 5 * ("create_token" in ops) + 3 * ("place_counters" in ops))


class PayoffEstimate:
    """A small two-draw estimate, recomputed when the seat view changes.

    The histogram contains no identities or draw order. Type, cost and trigger
    matches imply an opportunity, never permission to cast a future card.
    """
    def __init__(self, board):
        self.board = board
        self.tax = 0
        self.silenced = False
        self.no_entry = False
        for seat, group in board.boards.items():
            for permanent in group:
                for note in facts(permanent):
                    self.silenced |= bool(note.get("silences_creature_events"))
                    self.no_entry |= bool(note.get("silences_entry"))
                    if note.get("cost_relation") in ("all_players", "source_controller" if seat == board.seat else "opponents"):
                        self.tax += number(note.get("noncreature_cost"))
        self.resources = sum("Land" in c.get("t", "") or mana_source(c) for c in board.boards[board.seat])
        self.resources += int(any("Land" in c.get("t", "") for c in board.hand))
        self.windows = getattr(board, "profile", {}).get("windows", {})
        self.hand = [(card, roles(card)[0]) for card in board.hand]
        self.seen = Counter()
        # Only count disclosed cards belonging to this seat once. Stolen cards,
        # tokens and commanders are not a sample from the original main deck.
        for card in board.cards.values():
            if (card.get("zone") not in ("bf", "gy", "ex", "hand") or card.get("tok") or card.get("cmd")
                    or board.controller.get(card["id"]) != board.seat or card.get("owner", board.seat) != board.seat):
                continue
            for tag in roles(card)[0]:
                self.seen[tag, min(9, max(0, number(card.get("mv"))))] += 1
        self.remaining = max(1, board.me.get("lib_n", getattr(board, "profile", {}).get("size", 99)))
        self.weakest = min((p["life"] for s, p in board.players.items() if s != board.seat), default=40)
        self.cache = {}

    def _estimate(self, card, event, tags, spent):
        # The submitted list is an imperfect prior once cards change zones.
        # Taking the largest component for overlapping types avoids counting
        # every legendary artifact as two future cards.
        disjoint = set(tags).issubset({"instant", "sorcery", "creature", "land"})
        counts = []
        for tag in tags:
            adjustment = self.tax if tag in ("instant", "sorcery", "noncreature", "equipment", "aura") else 0
            ceiling = max(0, self.resources - adjustment)
            counts.append(sum(max(0, n - self.seen[tag, i])
                              for i, n in enumerate(self.windows.get(tag, ())) if i <= ceiling))
        hits = min(self.remaining, sum(counts) if disjoint else max(counts, default=0))
        chance = 1 - prod(max(0, self.remaining - hits - i) / (self.remaining - i)
                          for i in range(min(2, self.remaining)))
        if (card.get("zone") in ("hand", "cmd")
                and (event.get("own_cast") or event.get("trigger") == "creature.enter")):
            return chance
        known = 0
        for ally, provides in self.hand:
            if ally.get("id") in (card.get("id"), spent) or not provides.intersection(tags):
                continue
            if event.get("own_cast") and not matches(event, ally):
                continue
            cost = number(ally.get("mv")) + (self.tax if "noncreature" in provides else 0)
            if cost <= self.resources:
                known += 1
        return min(1.3, chance + min(2, known) * .65)

    def value(self, card, spent):
        ref = card.get("id")
        if ref and (ref, spent) in self.cache:
            return self.cache[ref, spent]
        score = 0.
        for key, note in card.get("forecast", {}).items():
            tags = _events(note)
            if not tags:
                continue
            effects = card.get("effects", {}).get(key, {})
            weight = _trigger_reward(effects, note, self.weakest)
            if not weight:
                continue
            if (self.silenced and note.get("trigger") in ("creature.enter", "creature.dies")
                    or self.no_entry and note.get("trigger") == "creature.enter"):
                score -= min(6., weight * .6)
            else:
                score += weight * self._estimate(card, note, tags, spent)
        result = max(-8., min(18., score))
        if ref:
            self.cache[ref, spent] = result
        return result


def payoff_value(board, card, spent=None):
    if not any(_events(note) for note in facts(card)):
        return 0.
    if not hasattr(board, "_payoff"):
        board._payoff = PayoffEstimate(board)
    return board._payoff.value(card, spent)

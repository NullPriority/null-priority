"""Small plans over projected offers. Estimates affect ordering only, never legality."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .local_ai_scoring import Candidate

from .local_ai_forecast import counter_value
from .local_ai_observation import keywords, number, power, value
from .local_ai_cast_outcomes import temporary_cast
from .local_ai_scoring import COUNTERS, PROTECTION, REMOVAL, selected_effects


def _source(choice):
    return choice.action.get("card") or choice.action.get("source")


def _payment(choice, board):
    options = choice.action.get("cost_options") or ()
    quote = next((o for o in options if o["id"] == choice.choices.get("cost_option")), {})
    if "requirements" in quote:
        return Counter(quote["requirements"])
    card = board.cards.get(_source(choice), {})
    return Counter(GENERIC=number(card.get("mv"), 1))


def _pool(board):
    # Treat one untapped source as at most one mana. The engine will select
    # the actual payment again, including restrictions and multi-mana sources.
    pool = Counter({k: number(v) for k, v in board.me.get("mana", {}).items()})
    flexible = []
    known = {c["id"] for c in board.boards[board.seat] if c.get("produced_mana") and not c.get("tap")}
    for ref in sorted(board.mana_sources or known):
        card = board.cards.get(ref, {})
        colors = card.get("produced_mana", ())
        if len(colors) == 1:
            pool[colors[0]] += 1
        else:
            flexible.append(set(colors) or set("WUBRGC"))
    return pool, flexible


def _fits(price, pool, flexible):
    if sum(price.values()) > sum(pool.values()) + len(flexible):
        return False
    need = [color for color in "WUBRGC" for _ in range(max(0, price[color] - pool[color]))]
    if len(need) > len(flexible):
        return False
    remaining = sorted(flexible, key=len)
    for color in sorted(need, key=lambda c: sum(c in source for source in flexible)):
        option = next((i for i, source in enumerate(remaining) if color in source), None)
        if option is None:
            return False
        remaining.pop(option)
    return True


@dataclass(frozen=True)
class Play:
    score: float
    candidate: Candidate
    reason: str
    price: Counter
    consumes: frozenset
    removes: frozenset
    targets: frozenset

    @classmethod
    def describe(cls, board, scored):
        score, action, reason = scored
        spent = {_source(action)}
        for field in ("exile_cards", "delve_cards", "cost_cards", "discard_cards", "improvise_cards", "convoke_cards"):
            spent.update(action.choices.get(field, ()))
        targets = frozenset(r for group in action.choices.get("targets", {}).values() for r in group)
        effects = selected_effects(action.effects, action.choices)
        removes = targets - board.players.keys() if REMOVAL.intersection(effects) else frozenset()
        return cls(score, action, reason, _payment(action, board), frozenset(spent), removes, targets)


def _compatible(a, b):
    return not (a.consumes & b.consumes or a.removes & (b.targets | b.consumes)
                or b.removes & (a.targets | a.consumes))


def _priority_order(board, play):
    effects = play.candidate.effects
    card = board.cards.get(_source(play.candidate), {})
    # Lead with card selection or a mana source. A new observation replaces
    # the whole plan after any action, including a response from another seat.
    preparation = bool({"draw", "search", "scry", "create_treasure"} & effects.keys())
    return preparation, len(card.get("colors", ())), play.score


def _followup_score(board, plan):
    scored = sum(p.score for p in plan)
    damage = Counter()
    for play in plan:
        effects = selected_effects(play.candidate.effects, play.candidate.choices)
        for seat in play.targets.intersection(board.players):
            if seat != board.seat:
                damage[seat] += effects.get("damage", 0) + effects.get("lose_life", 0)
    if any(n >= board.players[seat]["life"] for seat, n in damage.items()):
        return 250 + scored, "Combine available damage for a finish"
    return scored, "Leave mana for a second useful play"


class TurnPlanner:
    """Compare sets of up to three independent casts from a bounded shortlist."""

    def select(self, board, best, shortlist, budget):
        if (board.stack or board.turn.get("active") != board.seat or len(shortlist) < 2
                or best[1].kind != "cast" or best[0] >= 100):
            return best
        pool, flexible = _pool(board)
        offers = [Play.describe(board, row) for row in shortlist]
        selected = best
        for depth in ((2, 3) if board.difficulty == 4 else (2,)):
            for plan in combinations(offers, depth):
                if not budget.expand():
                    return selected
                if not all(_compatible(a, b) for a, b in combinations(plan, 2)):
                    continue
                if not _fits(sum((p.price for p in plan), Counter()), pool, flexible):
                    continue
                score, reason = _followup_score(board, plan)
                if board.difficulty == 3 and score < 250:
                    continue
                if score > selected[0]:
                    lead = max(plan, key=lambda p: _priority_order(board, p))
                    selected = score, lead.candidate, reason
        return selected


def _board_swing(board, effects):
    damage = effects.get("damage_fixed_set", 0)
    lost = Counter()
    for seat, cards in board.boards.items():
        if effects.get("_opponents_only") and seat == board.seat:
            continue
        for card in cards:
            if "p" not in card or "indestructible" in keywords(card):
                continue
            if damage and damage < number(card.get("q")) - card.get("dmg", 0):
                continue
            lost[seat] += value(card)
    mine = lost.pop(board.seat, 0)
    # An uninvolved opponent also profits when two other players trade boards.
    return max(lost.values(), default=0) * .65 + sum(lost.values()) * .35 - mine


def strategic_score(board, candidate, score, reason):
    """Improve the single-action estimate before considering compatible follow-ups."""
    if score < 0 or score >= 100 or temporary_cast(board, candidate):
        return score, reason
    effects = selected_effects(candidate.effects, candidate.choices)
    targets = {r for group in candidate.choices.get("targets", {}).values() for r in group}
    source = board.cards.get(_source(candidate), {})
    if candidate.kind == "cast" and source.get("zone") in ("hand", "cmd"):
        if any(tags.get("_engine") for tags in source.get("effects", {}).values()):
            score += 4
            reason = "Establish a recurring source of value"
    if effects.get("_creature_sweep") or "destroy_all" in effects:
        swing = _board_swing(board, effects)
        if swing <= 0:
            return -3, "Keep the stronger surviving board"
        return 12 + swing, "Clear more opposing threats than friendly ones"
    if COUNTERS.intersection(effects) and targets:
        aimed = [row for row in board.stack if row["id"] in targets]
        if any(row.get("ctl") == board.seat for row in aimed):
            return -3, "Avoid countering a friendly spell"
        if any((counter_value(board, row["id"]) or 0) > 0 for row in aimed):
            return score, reason
        if len(board.players) > 2 and aimed:
            harmful_to_us = any(t == board.seat or board.controller.get(t) == board.seat
                                for row in aimed for t in row.get("targets", ()))
            if not harmful_to_us and all(row.get("targets") for row in aimed):
                return -1, "Let opponents trade their own resources"
    if targets and REMOVAL.intersection(effects):
        victims = [board.cards[r] for r in targets if r in board.cards and board.controller.get(r) != board.seat]
        if victims and all(c.get("zone") == "bf" and power(c) <= 1 and value(c) < 4 for c in victims):
            if board.me["life"] > 5 and not board.combat.get("atk") and len(board.players) > 2:
                return -1, "Hold interaction for a material threat"
        if victims and effects.get("damage", 0) > 0 and all(
            number(c.get("q")) - c.get("dmg", 0) > effects["damage"] for c in victims
        ) and not board.combat.get("atk"):
            return -1, "Avoid spending damage without removing a threat"
    if candidate.kind == "activate" and source.get("id") in board.mana_sources:
        if any("Creature" in c.get("t", "") and number(c.get("mv")) <= board.available for c in board.hand):
            score -= 4
    if board.stack and not targets and not PROTECTION.intersection(effects):
        if any(board.seat in item.get("targets", ()) for item in board.stack):
            score -= 3
    return score, reason

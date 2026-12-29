"""Short, disposable projections of visible actions. These estimates never authorize moves."""
from __future__ import annotations

from dataclasses import dataclass
from math import log

from .local_ai_cast_outcomes import temporary_cast
from .local_ai_damage import dealt, modifier, shield
from .local_ai_features import description
from .local_ai_forecast import visible_ops
from .local_ai_observation import keywords, number, power, value
from .local_ai_scoring import COUNTERS, mode_effects, selected_effects
from .local_ai_value import predict, vector

PERMANENT = ("Creature", "Enchantment", "Planeswalker", "Artifact", "Battle")
DESTROY = {"destroy", "destroy_targets", "destroy_selected_and_reward_source"}
EXILE = {"exile", "exile_permanent"}
LIFT = {"bounce", "return_to_hand"}
PUMP = {"modify_stats_until_end_of_turn", "place_counters", "add_counter_selected"}
DISABLE = {"restrict_attached", "tap", "tap_permanent"}
RAMP = {"search", "create_treasure", "put_land_from_hand", "search_basic_land"}
BOARD_GAIN = {"draw", "create_token", "put_land_from_hand", "reanimate", "gain_control", "create_treasure"}


def targets(choice):
    return tuple(r for group in choice.choices.get("targets", {}).values() for r in group)


def source(board, candidate):
    return board.cards.get(candidate.action.get("card") or candidate.action.get("source"), {})


def operations(board, candidate):
    card = source(board, candidate)
    ability = candidate.action.get("ability")
    entries = card.get("effects", {})
    effects = candidate.effects
    if effects.get("_priced_damage"):
        return effects
    if candidate.kind == "activate" and ability:
        for key in (ability, "ability:" + ability):
            if key in entries:
                effects = entries[key]
                break
    choices = candidate.choices
    modes = choices.get("modes", ())
    result = dict(selected_effects(effects, choices))
    if len(modes) > 1 and effects.get("_modes"):
        for op in ("damage", "damage_each_opponent", "damage_fixed_set", "draw", "lose_life"):
            if op in result:
                result[op] = sum(number(mode_effects(effects, mode).get(op)) for mode in modes)
    facts = description(card, ability, modes)
    if "damage_x" in facts:
        result["damage"] = number(choices.get("x")) * number(facts["damage_x"])
    if "damage_sacrifice" in facts:
        paid = [board.cards.get(r, {}) for r in choices.get("sacrifice_cards", ())]
        result["damage"] = sum(max(0, number(c.get("p"))) for c in paid) * number(facts["damage_sacrifice"])
    if (candidate.kind in ("cast", "activate") and "damage" in result and targets(candidate)
            and all(board.controller.get(r, r) != board.seat for r in targets(candidate))):
        result["damage"] = dealt(number(result["damage"]), *modifier(board, card, board.seat, combat=False))
        if len(targets(candidate)) == 1:
            target = targets(candidate)[0]
            result["damage"] >>= shield(board, board.controller.get(target, target))
        result["_priced_damage"] = True
    return result


def attacking_power(card):
    return 0 if "defender" in keywords(card) else power(card)


def body_value(card):
    """Approximate the opportunity cost of losing control of an object."""
    score = value(card)
    ops = visible_ops(card)
    if ops.get("_engine"):
        score += 4
    if any(tags.get("mana_source") for tags in card.get("forecast", {}).values()):
        score += 3.5
    if "first strike" in keywords(card):
        score += 1.5
    if card.get("tok") and not card.get("cmd"):
        score *= .8
    if "Land" in card.get("t", "") and not card.get("p"):
        score += 1
    return score


@dataclass(slots=True)
class PublicTable:
    """Only public stats, counts, and visible battlefield summaries. No full-state clone."""
    actor: str
    players: dict
    boards: dict
    active: str | None
    force: dict

    @classmethod
    def from_board(cls, board):
        attributes = ("life", "poison", "cmd_dmg", "hand_n", "lib_n")
        players = {s: {k: p[k] for k in attributes if k in p} for s, p in board.players.items()}
        return cls(board.seat, players, {s: {c["id"]: c for c in cards} for s, cards in board.boards.items()},
                   board.turn.get("active"), board.future_damage.copy())

    def child(self):
        return PublicTable(self.actor, {s: p.copy() for s, p in self.players.items()},
                           {s: cards.copy() for s, cards in self.boards.items()}, self.active, self.force.copy())

    def row(self, seat):
        return vector(self.players[seat], self.boards[seat].values(), active=self.active == seat,
                      rivals=[(p["life"], self.force[s]) for s, p in self.players.items()
                              if s != seat and p["life"] > 0 and p.get("poison", 0) < 10])

    def probabilities(self, weights):
        live = {s for s,p in self.players.items() if p["life"] > 0 and p.get("lib_n", 0) >= 0 and p.get("poison", 0) < 10}
        rows = {s: self.row(s) for s in self.players if s in live}
        return predict(rows, weights) if rows else {}

    def replace(self, owner, ref, card=None):
        if owner not in self.boards:
            return
        previous = self.boards[owner].pop(ref, None)
        if previous:
            self.force[owner] -= attacking_power(previous)
        if card is not None:
            self.boards[owner][ref] = card
            self.force[owner] += attacking_power(card)

    def resolve(self, board, candidate):
        """One-ply approximation for features we can identify. Ignore unmodeled effects."""
        me = self.players[self.actor]
        card = source(board, candidate)
        ops = operations(board, candidate)
        ref = card.get("id")
        choices = candidate.choices
        if candidate.kind in ("cast", "play_land"):
            if card.get("zone") == "hand":
                me["hand_n"] = max(0, me.get("hand_n", 0)-1)
            if temporary_cast(board, candidate):
                ops = {}  # Its immediate reward is already priced by the selected option.
            elif ref and any(t in card.get("t", "") for t in (*PERMANENT, "Land")):
                self.replace(self.actor, ref, {**card, "zone": "bf"})
                # Activated and future trigger effects are not cast effects.
                ops = card.get("effects", {}).get("spell:front", {})
                if "Aura" in card.get("t", ""):
                    ops = operations(board, candidate)
        if candidate.kind == "activate":
            costs = candidate.action.get("cost_summary") or {}
            if costs.get("sac_self"):
                self.replace(self.actor, ref)
            elif costs.get("tap") and ref in self.boards[self.actor]:
                self.replace(self.actor, ref, {**card, "tap": 1})
            me["life"] -= number(costs.get("life"))
            if any(c.get("k") == "sacrifice_one" for c in costs.get("choose_cost", ())):
                for paid in choices.get("cost_cards", ()):
                    self.replace(self.actor, paid)
        for field in ("convoke_cards", "improvise_cards", "tap_cost_cards"):
            for paid in choices.get(field, ()):
                if paid in self.boards[self.actor]:
                    self.replace(self.actor, paid, {**self.boards[self.actor][paid], "tap": 1})
        if COUNTERS.intersection(ops):
            return
        refs = targets(candidate)
        facts = description(card, candidate.action.get("ability"), choices.get("modes", ()))
        for paid in choices.get("sacrifice_cards", ()):
            self.replace(self.actor, paid)
        me["life"] += number(facts.get("controller_life")) - number(facts.get("life_payment"))
        players = [r for r in refs if r in self.players]
        if "draw" in ops:
            who = self.players[players[0] if players else self.actor]
            amount = max(0, number(ops["draw"]))
            who["lib_n"] = who.get("lib_n", 90) - amount
            who["hand_n"] = who.get("hand_n", 0) + amount
        for seat, player in self.players.items():
            if seat != self.actor:
                player["life"] -= number(ops.get("damage_each_opponent")) + number(ops.get("lose_life_each_opponent"))
        for target in refs:
            if target in self.players:
                self.players[target]["life"] -= number(ops.get("damage")) + number(ops.get("lose_life"))
                continue
            owner = board.controller.get(target)
            victim = self.boards.get(owner, {}).get(target)
            if victim is not None:
                self.players[owner]["life"] += max(0, number(victim.get("p"))) * number(facts.get("life_to_target_controller"))
                self._target(owner, target, victim, ops, choices)
            elif "reanimate" in ops and board.cards.get(target, {}).get("zone") == "gy":
                restored = board.cards[target]
                me["life"] -= number(restored.get("mv")) * number(facts.get("pay_mana_value"))
                self.replace(self.actor, target, {**restored, "zone": "bf", "summoning_sick": 1})

    def _target(self, owner, ref, card, ops, choices):
        if EXILE.intersection(ops) or LIFT.intersection(ops):
            self.replace(owner, ref)
            if LIFT.intersection(ops) and not card.get("tok"):
                self.players[owner]["hand_n"] = self.players[owner].get("hand_n", 0) + 1
        elif "gain_control" in ops:
            self.replace(owner, ref)
            self.replace(self.actor, ref, card)
        elif DISABLE.intersection(ops):
            self.replace(owner, ref, {**card, "p": 0, "tap": 1})
        elif DESTROY.intersection(ops) or "damage" in ops:
            amount = choices.get("damage_allocation", {}).get(ref, number(ops.get("damage")))
            if ("indestructible" not in keywords(card) and
                    (DESTROY.intersection(ops) or 0 < number(card.get("q")) <= amount + number(card.get("dmg")))):
                self.replace(owner, ref)
        elif PUMP.intersection(ops):
            change = max((number(ops[k]) for k in PUMP if k in ops), default=0)
            self.replace(owner, ref, None if number(card.get("q")) + change <= 0 else
                         {**card, "p": number(card.get("p")) + change, "q": number(card.get("q")) + change})


class ValueEstimate:
    def __init__(self, board, weights):
        self.table = PublicTable.from_board(board)
        self.weights = weights
        self.start = self.table.probabilities(weights)

    def improvement(self, board, choices):
        simulated = self.table.child()
        for action in choices:
            simulated.resolve(board, action)
        end = simulated.probabilities(self.weights)
        if board.seat not in end:
            return -100.
        if len(end) == 1:
            return 100.
        return log(max(.0001, end[board.seat]) / max(.0001, self.start.get(board.seat, 0)))

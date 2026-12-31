"""Relate the current hand and table to a seat's own anonymous deck profile."""
from __future__ import annotations

from collections import Counter

from .local_ai_forecast import visible_ops
from .local_ai_gameplan import plan_value, tags
from .local_ai_intent import facts, gear_value, matches
from .local_ai_observation import keywords, number, power
from .local_ai_profile import roles
from .local_ai_synergy import payoff_value


def _body(card):
    return "p" in card or "Creature" in card.get("t", "")


def _ready(card):
    return (_body(card) and not card.get("tap") and "defender" not in keywords(card)
            and (not card.get("summoning_sick") or "haste" in keywords(card)))


def _tags(cards):
    supply, demand = Counter(), Counter()
    for card in cards:
        produces, wants = roles(card)
        supply.update(produces)
        demand.update(wants)
    return supply, demand


def anthem_applies(query, card):
    types = set(card.get("t", "").lower().split())
    return (("token" not in query or bool(query["token"]) == bool(card.get("tok")))
            and set(query.get("colors_all", ())).issubset(card.get("colors", ()))
            and set(query.get("keywords_all", ())).issubset(keywords(card))
            and set(query.get("types_all", ())).issubset(types)
            and set(query.get("subtypes_all", ())).issubset(types))


def anthem_power(allies, unit):
    return sum(number(row.get("anthem_power")) for ally in allies for row in facts(ally)
               if row.get("anthem") and anthem_applies(row["anthem"], unit))


def token_value(board, card):
    reward = 0.
    for note in facts(card):
        if not note.get("tokens") or note.get("trigger") not in (None, "permanent.enter.self"):
            continue
        token = {"tok": True, "t": " ".join(note.get("token_types", ())), "k": note.get("token_keywords", ()),
                 "colors": note.get("token_colors", ())}
        bonus = anthem_power(board.boards[board.seat], token)
        body = 1.6 * number(note.get("token_power")) + number(note.get("token_toughness"))
        evasion = 1.6 if keywords(token) & {"flying", "menace"} else 0
        reward += min(8, note["tokens"]) * (body + 2 * bonus + evasion + 1.5)
    return min(34., reward)


def _land_count(board, seat):
    return sum("Land" in card.get("t", "") for card in board.boards[seat])


def _commander(board):
    return [board.cards[r["id"]] for r in board.me.get("cmd", ()) if r.get("id") in board.cards]


class TurnGoals:
    """Re-evaluate every decision. An uncastable payoff contributes only weak future value."""

    def __init__(self, board):
        self.board = board
        self.own = board.boards[board.seat]
        self.ready = [card for card in self.own if _ready(card)]
        self.bodies = [card for card in self.own if _body(card)]
        self.support, self.payoffs = _tags(self.own)
        self.hand, self.future = _tags([*board.hand, *_commander(board)])
        profile = getattr(board, "profile", {})
        self.links = profile.get("links", {})
        self.plans = profile.get("plans", {})
        self.board_tags = Counter()
        self.hand_tags = Counter()
        self.signals = {}
        self.supply = profile.get("supply", {})
        self.target_mana = profile.get("target_mana", 4)
        self.enemies = [s for s in board.players if s != board.seat]
        self.worst = max((board.future_damage[s] for s in self.enemies), default=0)
        self.life = min((board.players[s]["life"] for s in self.enemies), default=40)
        self.in_danger = self.worst >= board.me["life"] and self.worst > 0
        self.stance = ("defend" if self.in_danger else "race" if sum(map(power, self.ready)) * 2 >= self.life
                       else "develop" if board.lands < self.target_mana else "convert")
        self._scores = {}
        self.triggers = [note for ally in self.own for note in facts(ally) if note.get("own_cast")]

    def affinity(self, card):
        """A present partner is stronger evidence than a deck-wide density."""
        key = card.get("id") or card.get("cid")
        if key and key in self._scores:
            return self._scores[key]
        produced, wanted = roles(card)
        in_hand = card.get("zone") in ("hand", "cmd")
        # Count real relationships, not the same card presented on both sides.
        prior = min(3., sum(self.links.get(k, 0.) for k in produced | wanted))
        ready = sum(min(2, self.payoffs[k]) for k in produced)
        # A known cast partner gets priced once, after buying the plan.
        linked = any(n.get("own_cast") or n.get("trigger") == "creature.enter" for n in facts(card))
        soon = 0 if in_hand and linked else sum(
            min(2, max(0, self.hand[k] - (in_hand and k in produced))) for k in wanted)
        future = sum(min(1, max(0, self.future[k] - (in_hand and k in wanted))) for k in produced)
        value = prior + min(4., ready * 1.7) + min(4., soon * 1.6 + future * .55)
        if self.stance == "defend" and ("interaction" in produced or "body" in produced):
            value += 2.5
        if self.stance == "race" and ("pressure" in produced or "reach" in produced):
            value += 2.
        if "ramp" in produced:
            if self.board.lands < self.target_mana:
                value += min(5., .4 * self.supply.get("ramp", 0) + 1.)
            else:
                value -= min(6., self.board.lands - self.target_mana + 2.)
        if self.plans:
            if not self.signals:
                for group, tally in ((self.own, self.board_tags), (self.board.hand, self.hand_tags)):
                    for item in group:
                        found = self.signals[item["id"]] = tags(item)
                        tally.update(found)
            attributes = self.signals.get(key)
            if attributes is None:
                attributes = tags(card)
            value += plan_value(attributes, self.plans, self.board_tags, self.hand_tags, defensive=self.in_danger)
        if key:
            self._scores[key] = value
        return value

    def productive_cast(self, card):
        """A cast trigger can develop a board even when the spell only hits a player."""
        return any(matches(note, card) for note in self.triggers)

    def ahead_of_land(self, card):
        if not getattr(self.board, "can_play_land", False):
            return False
        for tag in facts(card):
            if tag.get("trigger") == "land.enter":
                return True
            if tag.get("catch_up") and any(_land_count(self.board, s) > self.board.lands for s in self.enemies):
                return True
        return False

    def _immediate_growth(self, card):
        score = 0.
        for note in facts(card):
            if note.get("trigger") == "land.enter" and any(
                    f.get("destination") == "battlefield" for ally in self.own for f in facts(ally)):
                score += 16.
            if note.get("anthem"):
                friendly = sum(anthem_applies(note["anthem"], c) for c in self.bodies)
                other = sum(anthem_applies(note["anthem"], c) for s in self.enemies
                            for c in self.board.boards[s]) if note.get("universal") else 0
                score += (friendly - other) * (2 * number(note.get("anthem_power")) +
                                               number(note.get("anthem_health")))
            if note.get("free_attach") and self.ready:
                # The trigger needs a body already in play and is worth more before combat.
                score += 5 + max(0., gear_value(self.board, card)) * .5
        return min(22., score)

    def value(self, card):
        value = self.affinity(card) + token_value(self.board, card) + self._immediate_growth(card)
        value += payoff_value(self.board, card)
        follow = getattr(self.board, "follow_up", None)
        if follow and follow[1] == card.get("id") and not self.in_danger:
            engine = self.board.cards.get(follow[0], {})
            if self.order_bonus(engine, card):
                value += 2
        committed = getattr(self.board, "commitment", None)
        if committed and card.get("cid") == committed:
            # Do not spend mana just because we once wanted a particular card.
            useful = (self.bodies or not _equipment(card)) and not self.in_danger
            if useful:
                value += 7
        if _equipment(card) and not self.bodies:
            value -= 6
        if (self.in_danger and _body(card) and not card.get("summoning_sick")
                and any("p" in c and "flying" in keywords(c) for s in self.enemies for c in self.board.boards[s])
                and keywords(card) & {"flying", "reach"}):
            value += 4
        return value

    def order_bonus(self, first, second):
        """Estimate concrete triggers of a following cast or permanent entry."""
        reward = 0.
        for key, note in first.get("forecast", {}).items():
            event = note.get("trigger")
            ops = first.get("effects", {}).get(key, {})
            if note.get("own_cast") and matches(note, second):
                reward += 3 * bool("draw" in ops) + 4 * bool("create_token" in ops)
                reward += 3 * number(ops.get("damage_each_opponent"))
            if event == "creature.enter" and _body(second):
                reward += 3 * bool("life" in ops or "place_counters" in ops or "draw" in ops)
                if "life" in ops and self.future.get("life"):
                    reward += 3
            if event == "life.gained" and "life" in visible_ops(second):
                reward += 2
        return min(12., reward)


def _equipment(card):
    return "Equipment" in card.get("t", "")


def goals(board):
    if not hasattr(board, "_goals"):
        board._goals = TurnGoals(board)
    return board._goals


def remember_selection(history, board, reply):
    """Keep at most one disclosed, selected-to-hand nonland for two turns of this seat."""
    if board.kind != "semantic.search" or reply.automatic_fallback:
        return
    if (board.context.get("search_spec") or {}).get("destination") != "hand":
        return
    cards = [board.cards[r] for r in reply.choices.get("search_cards", ()) if r in board.cards]
    if len(cards) == 1 and cards[0].get("cid") and "Land" not in cards[0].get("t", ""):
        history.commitment = (cards[0]["cid"], history.turn + 2 * len(board.players))

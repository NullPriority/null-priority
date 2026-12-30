"""Small typed positions. No names, printed rules text, or deck-specific conditions."""
from types import SimpleNamespace
from unittest import TestCase

from quorune.local_ai_cast_outcomes import cast_outcome, temporary_cast
from quorune.local_ai_dynamics import PublicTable
from quorune.local_ai_features import _scalars
from quorune.local_ai_horizon import Horizon
from quorune.local_ai_planning import Play, strategic_score
from quorune.local_ai_scoring import Candidate


def body(ref):
    return {"id": ref, "t": "Creature", "p": 3, "q": 3, "zone": "bf"}


def position(*, friendly=False, life=4):
    allies = [body("ally")] if friendly else []
    groups = {"A": allies, "B": [body("left"), body("right")]}
    players = {"A": {"life": life, "hand_n": 1, "lib_n": 40}, "B": {"life": 20}}
    return SimpleNamespace(seat="A", boards=groups, players=players, me=players["A"],
                           turn={"active": "A", "phase": "precombat_main"}, stack=[], combat={},
                           controller={c["id"]: s for s, rows in groups.items() for c in rows},
                           cards={c["id"]: c for rows in groups.values() for c in rows},
                           hand=[], castable=set(), mana_sources=set(),
                           future_damage={"A": 3 * len(allies), "B": 6})


def clear(board, **extra):
    spec = {"controller_relation": "any", "query": {"zones": ["battlefield"], "types_all": ["creature"]}}
    spec.update(extra)
    facts = _scalars([{"op": "destroy_all", "set": spec}])
    candidate = Candidate({"kind": "cast", "id": "clear"}, {}, {"destroy_all": 0})
    return cast_outcome(board, candidate, {}, candidate.effects, facts, 0)


def alternative(board, option="evoke", amount=2):
    card = dict(body("source"), k=["Evoke"], zone="hand",
                forecast={"entry": {"trigger": "permanent.enter.self"}},
                effects={"entry": {"draw": amount, "_engine": 1}})
    board.cards["source"] = card
    board.hand = [card]
    board.castable.add("source")
    choice = Candidate({"kind": "cast", "id": "offer", "card": "source",
                        "cost_options": [{"kind": "alternate", "id": option, "label": "arbitrary"},
                                         {"kind": "mana", "id": "normal"}]},
                       {"cost_option": option}, {"draw": amount, "_engine": 1})
    return card, choice


class CastOutcomes(TestCase):
    def test_clear_prevents_a_lethal_return_when_we_are_empty(self):
        self.assertGreater(clear(position())[0], 136)
        self.assertGreater(clear(position(), controller_relation="opponents")[0], 136)
        self.assertIsNone(clear(position(life=12)))
        self.assertIsNone(clear(position(friendly=True)))

    def test_no_false_rescue_from_partial_or_conditional_removal(self):
        for condition in ({"controller_relation": "actor"}, {"random_survivor": "one"},
                          {"mana_value_filter": {"maximum": 2}}, {"exclude_source": True}):
            with self.subTest(condition=condition):
                self.assertIsNone(clear(position(), **condition))
        for extra in ({"tapped": False}, {"subtypes_any": ["dog"]}, {"token": True}, {"excluded_types": ["land"]}):
            query = {"zones": ["battlefield"], "types_all": ["creature"], **extra}
            with self.subTest(filter=extra):
                self.assertIsNone(clear(position(), query=query))

    def test_no_urgent_bonus_if_a_lethal_attacker_remains_or_deaths_are_risky(self):
        for tag in ("indestructible", "undying", "persist", "shield"):
            board = position(life=2)
            threat = body("survivor")
            if tag == "shield":
                threat["ctr"] = {tag: 1}
            else:
                threat["k"] = [tag]
            board.boards["B"].append(threat)
            self.assertIsNone(clear(board))
        board = position()
        board.boards["B"][0]["forecast"] = {"death": {"trigger": "creature.dies"}}
        self.assertIsNone(clear(board))

    def test_urgent_clear_is_not_an_out_of_turn_or_multiplayer_override(self):
        board = position()
        board.stack = [{"id": "pending"}]
        self.assertIsNone(clear(board))
        board.stack.clear()
        board.turn["active"] = "B"
        self.assertIsNone(clear(board))
        board.turn["active"] = "A"
        board.players["C"] = {"life": 20}
        self.assertIsNone(clear(board))

    def test_evoke_reuses_one_shot_reward_without_collecting_permanent_credit_twice(self):
        board = position()
        card, choice = alternative(board)
        # No opt-in before Navigator inspects this offer, as for the baseline.
        self.assertEqual(14, strategic_score(board, choice, 10., "baseline")[0])
        result = cast_outcome(board, choice, card, choice.effects, {}, 0)
        self.assertEqual(10., result[0])
        self.assertEqual(result, strategic_score(board, choice, *result))
        self.assertTrue(temporary_cast(board, choice))
        regular = Candidate(choice.action, {"cost_option": "normal"}, choice.effects)
        self.assertIsNone(cast_outcome(board, regular, card, regular.effects, {}, 0))
        self.assertFalse(temporary_cast(board, regular))
        self.assertFalse(temporary_cast(position(), choice))

    def test_horizon_and_multi_action_estimate_exclude_the_temporary_body(self):
        board = position()
        card, choice = alternative(board)
        normal = Candidate(choice.action, {"cost_option": "normal"}, choice.effects)
        cast_outcome(board, choice, card, choice.effects, {}, 0)
        for option, kept in ((choice, False), (normal, True)):
            with self.subTest(kept=kept):
                table = PublicTable.from_board(board)
                table.resolve(board, option)
                self.assertEqual(kept, "source" in table.boards["A"])
                line = Play.describe(board, (10., option, ""))
                horizon = Horizon(board, [line], {})
                added, *_ = horizon._engine_line([line], {"source"})
                self.assertEqual(kept, card in added)

    def test_entry_synergy_remains_when_the_body_is_sacrificed(self):
        board = position()
        card, choice = alternative(board, option="evoke-hybrid-1")
        cast_outcome(board, choice, card, choice.effects, {}, 0)
        board.boards["A"].append({"id": "reward", "t": "Enchantment",
                                  "forecast": {"on": {"trigger": "creature.enter", "controller_event": True}},
                                  "effects": {"on": {"damage_each_opponent": 1}}})
        line = Play.describe(board, (10., choice, ""))
        horizon = Horizon(board, [line], {})
        added, gain, *_ = horizon._engine_line([line], {"source"})
        self.assertEqual([], added)
        self.assertEqual(3, gain)

    def test_evoke_needs_the_typed_option_and_a_live_entry_trigger(self):
        for tag in ("ordinary", "evoke-unknown", "evoke-hybrid-0", "evoke-hybrid-one"):
            board = position()
            card, choice = alternative(board, option=tag)
            self.assertIsNone(cast_outcome(board, choice, card, choice.effects, {}, 0))
            self.assertFalse(temporary_cast(board, choice))
        board = position()
        card, choice = alternative(board)
        choice.action["cost_options"][0]["kind"] = "mana"
        self.assertIsNone(cast_outcome(board, choice, card, choice.effects, {}, 0))
        choice.action["cost_options"][0]["kind"] = "alternate"
        board.boards["B"][0]["forecast"] = {"static": {"silences_entry": True}}
        self.assertIsNone(cast_outcome(board, choice, card, choice.effects, {}, 0))
        self.assertFalse(temporary_cast(board, choice))

    def test_do_not_treat_excessive_draw_as_a_profitable_evoke(self):
        board = position()
        board.me["lib_n"] = 1
        card, choice = alternative(board, amount=2)
        self.assertLess(cast_outcome(board, choice, card, choice.effects, {}, 0)[0], 0)

"""What changes when the pilot gains or loses an actual partner?"""
from unittest import TestCase

from quorune.local_ai_forecast import counter_value
from quorune.local_ai_next import NextPilot
from quorune.local_ai_routes import hand_opportunity, library_pair, repeat_draw, send_to_grave
from test_local_ai import choose, decision
from test_local_ai_objectives import projected, setup
from test_local_ai_policy import issue, spell


class VisibleWindowTests(TestCase):
    def test_uninvolved_player_can_answer_a_public_winning_pair_and_leave_an_answer_alone(self):
        obs, hero, payoff, enabler = setup()
        hero["hand"] = [spell("answer", "{U}", 1, {"counter_stack_target": 0})]
        obs["state"]["players"]["D"]["in"] = True
        stack = obs["state"]["stack"] = [
            {**enabler, "id": "fuel", "kind": "spell", "ctl": "B"},
            {**payoff, "id": "trig", "kind": "triggered_ability", "ctl": "B"},
        ]
        board = projected(obs)
        self.assertGreater(counter_value(board, "fuel"), 100)
        request = decision("priority", ["pass", issue("answer", ["fuel"], price={"U": 1})])
        self.assertEqual("answer", choose(NextPilot(), obs, request).action_id)
        stack.insert(0, {**spell("neutral", "{U}", 1, {"counter_stack_target": 0}),
                         "kind": "spell", "ctl": "C", "targets": ["fuel"]})
        self.assertLess(counter_value(projected(obs), "neutral"), -100)
        stack[1]["ctl"] = "C"
        self.assertLess(abs(counter_value(projected(obs), "neutral")), 100)

    def test_protect_own_visible_win_and_do_not_treat_unknown_hands_as_wins(self):
        obs, hero, payoff, enabler = setup()
        hero["hand"] = []
        obs["state"]["players"]["B"]["hand"] = [enabler, payoff]
        obs["state"]["stack"] = [
            {**spell("challenge", "{U}", 1, {"counter_stack_target": 0}),
             "kind": "spell", "ctl": "B", "targets": ["fuel"]},
            {**enabler, "id": "fuel", "kind": "spell", "ctl": "A"},
            {**payoff, "id": "trig", "kind": "triggered_ability", "ctl": "A"},
        ]
        board = projected(obs)
        self.assertNotIn("pay", board.cards)
        self.assertGreater(counter_value(board, "challenge"), 100)
        obs["state"]["stack"].pop()
        self.assertLess(abs(counter_value(projected(obs), "challenge")), 100)

    def test_draw_at_life_cost_rechecks_every_grant_and_declines_at_the_boundary(self):
        obs, hero, *_ = setup()
        hero["hand"] = []
        obs["deck_profile"]["maximum_cost"] = 7
        source = {**spell("draw", "{4}", 4, {"fixed_library_selection": 0}, plan_signals=["life_draw"]),
                  "ctl": "A", "kind": "spell"}
        obs["state"]["stack"] = [source]
        schema = {"field": "choice", "legal_values": ["repeat", "stop"]}
        request = decision("semantic.choice", [dict(id="choose", action="choose", choice_schema=schema)], stack="draw")
        self.assertEqual("repeat", choose(NextPilot(), obs, request).choices["choice"])
        hero["life"] = 12
        self.assertEqual("stop", choose(NextPilot(), obs, request).choices["choice"])
        hero.update(life=30, lib_n=2)
        self.assertEqual("stop", choose(NextPilot(), obs, request).choices["choice"])
        field = {"name": "choice", "control": "select", "options": [{"value": "repeat"}]}
        self.assertIsNone(repeat_draw(projected(obs), field, source))

    def test_do_not_presume_a_graveyard_return_spell_is_available(self):
        obs, hero, *_ = setup()
        obs["deck_profile"]["plans"] = {"reanimation": 1}
        body = {"id": "large", "t": "Creature", "mv": 7, "zone": "hand"}
        ally = spell("return", "{B}", 1, {"reanimate": 0})
        hero["hand"] = [body, ally]
        hero["bf"] = []
        self.assertEqual(0, send_to_grave(projected(obs), body, [ally]))
        hero["bf"] = [dict(id="land", t="Land", produced_mana=["B"])]
        self.assertGreater(send_to_grave(projected(obs), body, [ally]), 0)
        self.assertEqual(0, send_to_grave(projected(obs), body, []))

    def test_partial_pair_and_solitary_enabler_do_not_predict_a_finish(self):
        obs, hero, payoff, enabler = setup()
        board = projected(obs)
        self.assertEqual(("pay", "cost"), library_pair(board, board.hand))
        self.assertEqual((), library_pair(board, [payoff]))
        self.assertGreater(hand_opportunity(board, board.hand, [], 2), hand_opportunity(board, [payoff], [], 2))
        self.assertEqual(0, hand_opportunity(board, board.hand, [], 1))
        obs["deck_profile"] = {}
        self.assertEqual((), library_pair(projected(obs), hero["hand"]))

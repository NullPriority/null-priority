"""Mana development uses known colors and board pressure, with no future draws assumed."""
from unittest import TestCase

from quorune.local_ai_next import NextPilot
from quorune.local_ai_reserve import spare_response
from quorune.local_ai_scoring import Candidate
from test_local_ai import creature, decision, position, choose
from test_local_ai_horizon import land
from test_local_ai_objectives import projected
from test_local_ai_policy import issue, spell


class EarlyDropsTests(TestCase):
    def setUp(self):
        self.packet = position()
        self.packet["state"]["turn"].update(seq=1, phase="precombat_main", step="main")
        self.me = self.packet["state"]["players"]["A"]
        self.me.update(bf=[], hand=[], life=20)

    def pick(self, first, second, spells):
        self.me["hand"] = [first, second, *spells]
        drops = [dict(id=c["id"], action="play_land", card=c["id"]) for c in [first, second]]
        return choose(NextPilot(), self.packet, decision("priority", ["pass", *drops])).action_id

    def test_delay_idle_gear_to_open_two_colors_without_delaying_a_good_creature(self):
        for color, missing in (("U", "R"), ("G", "W"), ("R", "B")):
            fast = land("fast", color)
            slow = {**land("slow", color, missing), "forecast": {"a": {"enters_tapped": True}},
                    "effects": {"b": {"scry": 1}}}
            one = spell("removal", "{" + missing + "}", 1, {"damage": 3})
            one["colors"] = [missing]
            ref = {**spell("equipment", "{1}", 1, {}), "t": "Artifact Equipment"}
            self.assertEqual("slow", self.pick(fast, slow, [ref, one]))
            body = creature("early", 2, 1, m="{" + color + "}", mv=1)
            self.assertEqual("fast", self.pick(fast, slow, [body, one]))
            self.assertEqual("fast", self.pick(slow, fast, [body, one]))

    def test_counterspell_reserve_needs_two_distinct_blue_sources(self):
        body = creature("play", 2, 2, m="{2}", mv=2)
        held = spell("answer", "{U}{U}", 2, {"counter_stack_target": 1})
        self.me["hand"] = [body, held]
        self.packet["state"]["players"]["B"]["hand_n"] = 2
        self.me["bf"] = [land("a1", "U", "G"), land("a2", "G"), land("a3", "G"), land("a4", "G")]
        play = Candidate(issue("play", price={"GENERIC": 2}), {"cost_option": "normal"}, {})
        def benefit():
            return spare_response(projected(self.packet), play, body)
        self.assertEqual(0, benefit())
        self.me["bf"][-1] = land("a4", "U")
        self.assertGreater(benefit(), 0)
        body["forecast"] = {"tax": {"cost_relation": "all_players", "noncreature_cost": 1}}
        self.assertEqual(0, benefit())
        body.pop("forecast")
        play.choices["discard_cards"] = ["answer"]
        self.assertEqual(0, benefit())

    def test_compensating_opponent_is_not_a_token_plan_and_costs_more_without_a_guard(self):
        from quorune.local_ai_gameplan import tags
        from quorune.local_ai_profile import roles
        from quorune.local_ai_reserve import compensation_cost
        answer = spell("answer", "{U}", 1, {"destroy": 0, "create_token": 0}, compensation=(3, 3))
        self.assertNotIn("tokens", tags(answer))
        self.assertTrue({"body", "tokens"}.isdisjoint(roles(answer)[0]))
        enemy = creature("target", 3, 3, k=["Flying"])
        self.packet["state"]["players"]["B"]["bf"] = [enemy]
        self.assertGreater(compensation_cost(projected(self.packet), enemy, (3, 3)), 0)
        self.me["bf"] = [creature("guard", 1, 4)]
        self.assertEqual(0, compensation_cost(projected(self.packet), enemy, (3, 3)))
        self.me["bf"] = []
        enemy["cmd"] = True
        self.assertEqual(0, compensation_cost(projected(self.packet), enemy, (3, 3)))

    def test_prefer_a_repeatable_block_when_under_pressure(self):
        from quorune.local_ai_reserve import guard_bonus
        self.me.update(life=7)
        del self.packet["state"]["players"]["C"]
        enemy = self.packet["state"]["players"]["B"]
        enemy["bf"] = [creature("large", 3, 3), creature("other", 3, 3), creature("small", 1, 1, k=["Flying"])]
        small = creature("cheap", 0, 0, k=["Flying"])
        durable = creature("wall", 1, 4)
        board = projected(self.packet)
        self.assertGreater(guard_bonus(board, durable, 0), guard_bonus(board, small, 1))
        self.assertGreater(guard_bonus(board, small, 4), guard_bonus(board, small, 1))
        enemy["bf"][0]["k"] = ["Flying"]
        enemy["bf"][1]["k"] = ["Flying"]
        self.assertEqual(0, guard_bonus(projected(self.packet), durable, 0))
        self.me["life"] = 35
        self.assertEqual(0, guard_bonus(projected(self.packet), small, 4))

    def test_ramp_is_urgent_when_short_but_an_available_land_or_a_race_changes_that(self):
        from quorune.local_ai_reserve import scarce_land
        self.me["bf"] = [land("i", "U"), land("f", "G")]
        self.me["hand"] = [creature("need", 4, 4, mv=4, m="{2}{G}{G}")]
        spell_ = spell("grow", "{1}{G}", 2, {"search": 1}, plan_signals=("land_ramp",))
        board = projected(self.packet)
        self.assertGreater(scarce_land(board, spell_), 0)
        board.can_play_land = True
        self.assertEqual(0, scarce_land(board, spell_))
        self.me["life"] = 2
        self.assertEqual(0, scarce_land(projected(self.packet), spell_))

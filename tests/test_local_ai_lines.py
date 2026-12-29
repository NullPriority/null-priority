"""Changing one visible constraint changes the value of the same play."""
from unittest import TestCase

from quorune.local_ai_next import NextPilot
from quorune.local_ai_outlook import combat_change
from quorune.local_ai_scoring import Candidate
from quorune.local_ai_strategy import token_value
from test_local_ai import choose, creature, decision, position, target
from test_local_ai_policy import issue, spell


class LinkedPlays(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        del self.state["players"]["C"]
        self.me = self.state["players"]["A"]
        self.enemy = self.state["players"]["B"]
        self.me.update(life=12)
        self.enemy.update(life=12)
        self.turn = self.state["turn"]
        self.turn.update(phase="precombat_main", step="main")
        self.pilot = NextPilot()

    def test_land_payoff_has_to_be_available_before_the_drop(self):
        source = creature("engine", 3, 3, mv=5, forecast={"trigger:1": {"trigger": "land.enter"}},
                          effects={"trigger:1": {"life": 1, "draw": 1}})
        self.me["hand"] = [source, {"id": "drop", "t": "Land", "produced_mana": ["G"]}]
        land = {"id": "land", "action": "play_land", "card": "drop"}
        req = decision("priority", ["pass", land, issue("engine")])
        self.assertEqual("engine", choose(self.pilot, self.obs, req).action_id)
        self.assertEqual("land", choose(self.pilot, self.obs, decision("priority", ["pass", land])).action_id)
        source["forecast"].clear()
        self.assertEqual("land", choose(self.pilot, self.obs, req).action_id)

    def test_token_evaluation_depends_on_keyword_match(self):
        self.me["bf"].append({"id": "anthem", "forecast": {"static": {
            "anthem": {"keywords_all": ["flying"]}, "anthem_power": 1, "anthem_health": 1,
        }}})
        board = self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)
        body = dict(tokens=3, token_power=1, token_toughness=1)
        air = {"forecast": {"spell:front": dict(body, token_keywords=["flying"])}}
        ground = {"forecast": {"spell:front": body}}
        self.assertGreater(token_value(board, air), token_value(board, ground))

    def test_temporal_buff_prefers_a_new_attacker_if_haste_is_actually_granted(self):
        self.me["bf"].append(creature("new", 6, 6, summoning_sick=1, k=["Trample"]))
        self.turn.update(step="beginning_combat", phase="combat")
        trigger = dict(id="trigger", ctl="A", kind="triggered_ability",
                       effects={"trigger:1": {"place_counters": 1, "grant_keyword_until_end_of_turn": 0}},
                       forecast={"trigger:1": {"granted": "haste"}})
        self.state["stack"] = [trigger]
        schema = {"groups": [target(["a", "new"])]}
        req = decision("semantic.target", [dict(id="choose", action="choose", target_schema=schema)],
                       stack="trigger", target_schema=schema)
        self.assertEqual(["new"], choose(self.pilot, self.obs, req).choices["targets"]["t"])
        trigger["forecast"].clear()
        self.assertEqual(["a"], choose(self.pilot, self.obs, req).choices["targets"]["t"])

    def test_hold_a_useful_spell_even_if_its_body_is_small(self):
        self.me.update(mana={"R": 1}, hand=[spell("burn", "{R}", 1, {"damage": 3}),
                                             creature("body", 10, 10, mv=5, m="{G}{G}{G}{G}{G}")])
        self.enemy["life"] = 3
        req = decision("cleanup.discard", ["discard"], count=1, hand=[{"id": r} for r in ("burn", "body")])
        reply = choose(self.pilot, self.obs, req)
        self.assertEqual(["body"], reply.choices["cards"])

    def test_save_the_board_in_response_to_destruction(self):
        self.me["bf"].append(creature("extra", 2, 3))
        self.me["hand"] = [spell("all", "{1}{G}", 2,
                                 {"modify_all_matching_permanents_until_end_of_turn": 0},
                                 team=["indestructible"])]
        request = decision("priority", ["pass", issue("all")])
        self.assertEqual("pass", choose(self.pilot, self.obs, request).action_id)
        self.state["stack"] = [{"id": "wipe", "kind": "spell", "ctl": "B",
                                "effects": {"spell:front": {"destroy_all": 0}}}]
        self.assertEqual("all", choose(self.pilot, self.obs, request).action_id)

    def test_remove_the_attacker_that_cannot_be_covered(self):
        self.enemy["bf"] = [creature("big", 10, 10), creature("air", 2, 2, k=["Flying"])]
        self.me.update(hand=[spell("answer", "{B}", 1, {"destroy": 0})], life=2)
        self.turn.update(active="B", phase="combat", step="declare_attackers")
        self.state["combat"] = {"atk": {"air": "A", "big": "A"}, "blk": {}}
        req = decision("priority", ["pass", issue("answer", ["big", "air"])])
        self.assertEqual(["air"], choose(self.pilot, self.obs, req).choices["targets"]["t"])

    def test_removing_a_blocker_does_not_restore_normal_damage(self):
        self.me["bf"] = [creature("trample", 6, 6, k=["trample"]), creature("other", 10, 10)]
        self.enemy.update(life=6, bf=[creature("one", 0, 3), creature("two", 2, 4)])
        self.turn.update(phase="combat", step="declare_blockers")
        self.state["combat"] = {"atk": {"trample": "B", "other": "B"}, "blk": {"trample": ["one"], "other": ["two"]}}
        board = self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)
        bounce = Candidate({"id": "return", "action": "cast"}, {}, {"bounce": 0})
        self.assertIsNone(combat_change(board, bounce, {}, ["two"], bounce.effects, {}))
        self.assertGreater(combat_change(board, bounce, {}, ["one"], bounce.effects, {})[0], 300)

    def test_a_second_cast_must_be_paid_with_remaining_mana(self):
        self.enemy["life"] = 5
        self.me.update(mana={"G": 1, "R": 5},
                       hand=[spell("buff", "{G}", 1, {"modify_stats_until_end_of_turn": 3}),
                             spell("sweep", "{3}{R}{R}", 5, {"creature_power_damage": 0}, power_sweep=True)])
        request = decision("priority", ["pass", issue("sweep", ["a"], price={"R": 2, "GENERIC": 3}),
                                        issue("buff", ["a"], price={"G": 1})])
        self.assertEqual("buff", choose(self.pilot, self.obs, request).action_id)
        self.me["mana"]["R"] -= 1
        self.assertNotEqual("buff", choose(self.pilot, self.obs, request).action_id)

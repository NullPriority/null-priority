"""A rescue must change the outcome after all of its own costs."""
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai_next import NextPilot
from quorune.local_ai_outlook import _hits
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


class SurvivalTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        del self.state["players"]["C"]
        self.me, self.them = (self.state["players"][s] for s in "AB")
        self.turn = self.state["turn"]
        self.turn.update(active="B", phase="combat", step="declare_blockers")
        self.state["combat"] = {"atk": {"b": "A"}, "blk": {}}
        self.them["bf"] = [creature("b", 7, 6, k=["Flying"])]
        self.body = creature("a", 3, 3, forecast={
            "ability:dash": {"blockers_require": "haste"},
            "ability:cash": {"controller_life": 2, "sacrifices": True},
        }, effects={"ability:dash": {"grant_declaration_restriction_until_end_of_turn": 0},
                    "ability:cash": {"life": 0}})
        self.me["bf"] = [self.body]
        self.enter = dict(id="dash", action="activate", ability="dash", source="a", cost_summary={"m": {"GENERIC": 1}})
        self.cash = dict(id="cash", action="activate", ability="cash", source="a",
                         cost_summary={"m": {"GENERIC": 2}, "sac_self": 1, "tap": 1})
        self.pilot = NextPilot()

    def pick(self, *options):
        req = decision("priority", ["pass", *options])
        original = deepcopy(self.obs)
        reply = choose(self.pilot, self.obs, req)
        self.assertEqual(original, self.obs)
        self.assertFalse(reply.automatic_fallback)
        return reply.action_id

    def test_survive_after_blocks_without_wasting_mana_on_an_expired_window(self):
        self.assertEqual("cash", self.pick(self.enter, self.cash))
        self.assertIn("survive", self.pilot.last_metrics["reason"])
        self.turn["seq"] += 1
        self.them["bf"][0]["p"] = 5
        self.assertEqual("pass", self.pick(self.enter, self.cash))

    def test_life_does_not_rescue_poison_or_commander_lethal(self):
        self.them["bf"][0].update(cmd=True, cmd_id="identity")
        self.me["cmd_dmg"] = [dict(cid="identity", amount=14)]
        self.assertEqual("pass", self.pick(self.cash))
        self.me.update(poison=3, cmd_dmg=[])
        self.them["bf"][0]["k"] = ["Infect"]
        self.assertEqual("pass", self.pick(self.cash))

    def test_tapped_blocker_is_still_blocking_and_sacrificing_it_can_let_trample_through(self):
        self.state["combat"]["blk"] = {"b": ["a"]}
        self.them["bf"][0].update(p=9, k=["Trample"])
        self.body.update(tap=1)
        board = self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)
        self.assertEqual((True, 6), _hits(board, "A", [self.them["bf"][0]], [self.body],
                                         assigned={"b": ["a"]}))
        self.body.pop("tap")
        self.assertEqual("pass", self.pick(self.cash))

    def test_keep_the_next_grant_when_blocking_changes_a_sacrifice(self):
        self.turn["step"] = "declare_attackers"
        req = decision("priority", ["pass", self.cash], yield_modes=["none", "until_public_change"])
        reply = choose(self.pilot, self.obs, req)
        self.assertEqual(("pass", {}), (reply.action_id, reply.choices))
        self.turn["step"] = "declare_blockers"
        self.assertEqual("cash", choose(self.pilot, self.obs, req).action_id)

    def test_self_evasion_applies_only_before_blocks_against_affected_guards(self):
        self.turn.update(active="A", step="declare_attackers")
        self.state["combat"]["atk"] = {"a": "B"}
        self.them.update(life=3)
        self.them["bf"][0]["k"] = ["haste"]
        self.assertEqual("pass", self.pick(self.enter))
        self.them["bf"][0]["k"] = []
        self.assertEqual("dash", self.pick(self.enter))
        self.assertIn("last available block", self.pilot.last_metrics["reason"])
        self.turn.update(seq=8, step="declare_blockers")
        self.assertEqual("pass", self.pick(self.enter))

    def test_use_narrow_removal_first_and_count_its_own_life_cost(self):
        self.turn.update(active="A", phase="precombat_main", step="main")
        self.state["combat"] = {}
        self.them["bf"][0]["p"] = 4
        self.me["hand"] = [spell("wide", "{1}{B}", 2, {"destroy": 0}),
                           spell("narrow", "{1}{B}", 2, {"destroy": 0})]
        self.assertEqual("narrow", self.pick(issue("wide", ["a", "b"]), issue("narrow", ["b"])))
        self.me["hand"] = [spell("taxed", "{B}", 1, {"destroy": 0}, life_payment=2)]
        self.them["bf"].append(creature("other", 5, 5, k=["Flying"]))
        self.assertEqual("pass", self.pick(issue("taxed", ["b"])))
        self.them["bf"][1]["p"] = 3
        self.assertEqual("taxed", self.pick(issue("taxed", ["b"])))

    def test_learned_scores_only_apply_with_two_seats_left(self):
        self.assertEqual("cash", self.pick(self.cash))
        self.assertTrue(self.pilot.last_metrics["learned"])
        self.state["players"]["C"] = {"life": 20, "bf": []}
        self.turn["seq"] += 1
        self.assertEqual("cash", self.pick(self.cash))
        self.assertFalse(self.pilot.last_metrics["learned"])

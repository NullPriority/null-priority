"""Evaluate the benefit of a real change in the lanes an opponent can cover."""
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai_next import NextPilot
from quorune.local_ai_outlook import _grant, combat_change
from quorune.local_ai_scoring import Candidate
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


class TeamEffectTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        del self.state["players"]["C"]
        self.me, self.them = (self.state["players"][key] for key in "AB")
        self.turn = self.state["turn"]
        self.turn.update(step="beginning_combat", phase="combat")
        self.pilot = NextPilot()
        self.them.update(life=4, bf=[creature("wall", 1, 7, colors=["G"])])
        self.me["bf"] = [creature("a", 4, 4, colors=["W"])]
        self.shield = spell("shield", "{W}", 1, {"modify_all_matching_permanents_until_end_of_turn": 0},
                            team=(), team_protection=True, team_colors=("W",))
        self.me["hand"] = [self.shield]
        self.req = decision("priority", ["pass", issue("shield")])

    def test_match_only_eligible_attackers_and_real_blockers(self):
        original = deepcopy(self.obs)
        self.assertEqual("shield", choose(self.pilot, self.obs, self.req).action_id)
        self.assertEqual(self.obs, original)
        self.me["bf"][0]["colors"] = ["B"]
        self.assertEqual("pass", choose(self.pilot, self.obs, self.req).action_id)
        self.me["bf"][0].update(colors=["W"], k=["Flying"])
        self.assertEqual("pass", choose(self.pilot, self.obs, self.req).action_id)

    def test_choose_only_an_offered_color_and_confirm_grant_before_use(self):
        self.me["hand"].clear()
        self.state["stack"] = [{**self.shield, "kind": "spell", "ctl": "A"}]
        schema = {"field": "choice", "legal_values": list("WUBRG")}
        req = decision("semantic.choice", [dict(id="choose", action="choose", choice_schema=schema)],
                       stack="shield", operation="choose_option")
        self.assertEqual({"choice": "G"}, choose(self.pilot, self.obs, req).choices)
        self.state["stack"].clear()
        self.assertFalse(self.pilot.history.read(self.obs, self.req, True).shield_colors)
        self.me["bf"][0]["k"] = ["Protection"]
        self.assertEqual({"a": "G"}, self.pilot.history.read(self.obs, self.req, True).shield_colors)
        self.turn["seq"] += 1
        self.assertFalse(self.pilot.history.read(self.obs, self.req, True).shield_colors)

    def test_do_not_count_evasion_after_blocks_or_pump_after_combat(self):
        self.state["combat"] = {"atk": {"a": "B"}, "blk": {"a": ["wall"]}}
        self.turn["step"] = "declare_blockers"
        self.assertEqual("pass", choose(self.pilot, self.obs, self.req).action_id)

    def test_group_power_pump_changes_lethal_even_with_a_summoning_sick_source(self):
        self.me["bf"].append(creature("new", 6, 2, summoning_sick=True))
        self.me["hand"] = [spell("grow", "{G}", 1, {"modify_all_matching_permanents_until_end_of_turn": 0},
                                 team=("trample",), team_maximum_power=True)]
        self.them["life"] = 3
        self.assertEqual("grow", choose(self.pilot, self.obs, decision("priority", ["pass", issue("grow")])).action_id)
        self.assertIn("lethal", self.pilot.last_metrics["reason"])

    def test_moving_equipment_accounts_for_the_previous_wearer_and_printed_abilities(self):
        gear = dict(id="gear", at="a", t="Artifact — Equipment",
                    forecast={"static": {"adds": ["trample", "flying"], "add_power": 3}})
        first = creature("a", 5, 4, k=["Flying", "Trample"], printed_keywords=("flying",))
        second = creature("b2", 2, 4)
        group = [first, second, gear]
        self.assertEqual({"flying"}, set(_grant(first, gear, 0, group, detach=True)["k"]))
        self.me["bf"] = group
        self.them.update(life=8, bf=[])
        board = self.pilot.history.read(self.obs, self.req, True)
        action = Candidate(dict(id="equip", action="activate", source="gear"), {}, {"attach": 0})
        result = combat_change(board, action, gear, ["b2"], action.effects, {})
        self.assertTrue(result is None or result[0] < 100)
        self.assertEqual(5, first["p"])

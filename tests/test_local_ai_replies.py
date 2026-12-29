"""A single blocker can die only once before the next untap."""
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai import Budget
from quorune.local_ai_horizon import pivotal_guards
from quorune.local_ai_next import NextPilot
from quorune.local_ai_next_combat import Combat, exchange
from quorune.local_ai_replies import exposure
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


class Replies(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        self.me, self.first, self.other = (self.state["players"][s] for s in "ABC")
        self.me.update(life=5, bf=[creature("guard", 2, 2)])
        self.first.update(life=4, bf=[creature("r1", 5, 5)])
        self.other.update(life=8, bf=[creature("r2", 5, 5)])
        self.pilot = NextPilot()

    def table(self):
        req = decision("combat.blockers", ["block"])
        board = self.pilot.history.read(self.obs, req, True)
        return Combat(board, Budget(1000, 2048, lambda: False, False), {})

    def test_two_turn_race_compares_survival_with_and_without_the_same_guard(self):
        del self.state["players"]["C"]
        self.me.update(life=15, bf=[creature("carrier", 5, 5, k=["Flying", "Lifelink", "First strike"]),
                                    creature("guard", 1, 2), creature("second", 1, 2), creature("third", 1, 1)])
        self.first.update(life=9, hand_n=2, bf=[
            creature("giant", 13, 13, k=["Trample"]), creature("beast", 5, 6, k=["Trample"]),
            creature("leader", 5, 4, k=["Trample"], tap=True)])
        def prefers_attack():
            battle = self.table()
            return battle.attack_value({"carrier": "B"}) > battle.attack_value({})
        self.assertTrue(prefers_attack())
        self.first["life"] = 13
        self.assertFalse(prefers_attack())
        self.first["life"] = 9
        self.me["bf"][0]["k"].remove("Lifelink")
        self.assertFalse(prefers_attack())
        self.me["bf"][0]["k"].append("Lifelink")
        self.first["bf"][0]["p"] = 15
        self.assertFalse(prefers_attack())

    def test_tapped_reach_and_surplus_defense_change_the_next_attack(self):
        del self.state["players"]["C"]
        self.me["bf"][0].update(k=["Flying"])
        self.first.update(life=4, bf=[creature("opponent", 5, 5, k=["Reach"], tap=True)])
        def forced():
            return self.table()._fragile_defense({"guard": "B"}, set(), 2)
        self.assertFalse(forced())
        self.first["bf"][0]["k"] = []
        self.assertTrue(forced())
        self.me["bf"].append(creature("extra", 1, 1))
        self.assertFalse(forced())
        self.me["bf"].pop()
        self.state["players"]["C"] = self.other
        self.assertFalse(forced())

    def test_distinguish_single_attack_from_stress_when_a_guard_dies(self):
        duel, pressure = self.table().counterattack({}, set())
        self.assertEqual(0, duel)
        self.assertGreater(pressure, 0.)
        self.me["bf"][0]["k"] = ["Indestructible"]
        self.assertEqual((0, 0.), self.table().counterattack({}, set()))
        self.me["bf"][0]["k"] = []
        self.assertEqual((0, 0.), self.table().counterattack({}, {"B"}))
        self.me["bf"].append(creature("spare", 1, 1))
        self.assertEqual((0, 0.), self.table().counterattack({}, set()))

    def test_first_striker_does_not_die_to_a_guard_killed_in_the_first_step(self):
        del self.state["players"]["C"]
        self.me.update(life=2, bf=[creature("guard", 2, 1, k=["First strike"])])
        self.first.update(life=2, bf=[creature("r1", 2, 2)])
        combat = self.table()
        result = exchange(combat.units["guard"], [combat.units["r1"]])
        self.assertEqual(frozenset({"r1"}), result.casualties)
        self.assertEqual(0., result.lost)
        self.assertEqual((0, 0.), combat.counterattack({"guard": "B"}, set(), gone=result.casualties))
        self.assertGreater(combat.attack_value({"guard": "B"}), combat.attack_value({}))
        self.first["bf"][0].update(p=2, q=4)
        combat = self.table()
        self.assertLess(combat.attack_value({"guard": "B"}), combat.attack_value({}))

    def test_owner_and_controller_both_matter_for_a_stolen_lethal_attacker(self):
        self.first.update(life=20)
        self.first["bf"][0].update(owner="C")
        self.other.update(life=3, bf=[])
        self.state["players"]["D"] = {"life": 1, "bf": []}
        self.state["combat"] = {"atk": {"r1": "A"}, "blk": {}}
        self.state["turn"].update(active="B", step="declare_attackers", phase="combat")
        self.me.update(bf=[], hand=[spell("answer", "{R}", 1, {"damage": 3})])
        req = decision("priority", ["pass", issue("answer", ["B", "C", "D"])])
        self.assertEqual(["C"], choose(self.pilot, self.obs, req).choices["targets"]["t"])

    def test_do_not_add_lethal_damage_using_an_eliminated_rival(self):
        self.me.update(life=15, poison=9, bf=[])
        self.other["bf"][0]["k"] = ["Infect"]
        combat = self.table()
        self.assertGreaterEqual(exposure(combat, [], set(), set())[0], 15)
        self.assertEqual((5, 0.), exposure(combat, [], {"C"}, set()))

    def test_costly_trigger_body_can_be_worth_more_than_the_larger_guard(self):
        del self.state["players"]["C"]
        self.first["life"] = 5
        trigger = creature("engine", 1, 2, effects={"x": {"damage_each_opponent": 2}},
                           forecast={"x": {"own_cast": True, "cast_types": ["instant"]}})
        self.me["bf"].extend([trigger, dict(id="red", t="Land", tap=1, produced_mana=["R"])])
        self.me["hand"] = [spell("burn", "{R}", 1, {"damage": 3})]
        self.assertEqual({"engine"}, pivotal_guards(self.table().b))
        self.me["bf"][-1]["produced_mana"] = ["U"]
        self.assertFalse(pivotal_guards(self.table().b))

    def test_choose_damage_destination_by_the_combination_with_trample_and_lifelink(self):
        del self.state["players"]["C"]
        self.first.update(life=6, bf=[creature("r1", 2, 3, k=["Lifelink"])])
        self.me.update(bf=[creature("guard", 6, 6, k=["Trample"])],
                       hand=[spell("spell", "{R}", 1, {"damage": 3})])
        self.state["turn"].update(phase="combat", step="declare_blockers")
        self.state["combat"] = {"atk": {"guard": "B"}, "blk": {"guard": ["r1"]}}
        req = decision("priority", ["pass", issue("spell", ["B", "r1"])])
        original = deepcopy(self.obs)
        self.assertEqual(["r1"], choose(self.pilot, self.obs, req).choices["targets"]["t"])
        self.assertEqual(original, self.obs)
        self.first["life"] = 7
        self.first["bf"][0].update(q=2, k=[])
        self.assertEqual(["B"], choose(self.pilot, self.obs, req).choices["targets"]["t"])

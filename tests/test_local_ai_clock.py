"""A useful line must win the race with the cards and colors this seat actually sees."""
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai_clock import hold_for_haste, mistimed_boost
from quorune.local_ai_next import NextPilot
from quorune.local_ai_scoring import Candidate
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


def lands(symbols):
    return [dict(id=f"land{i}", t="Basic Land", produced_mana=[s]) for i, s in enumerate(symbols)]


class ClockTests(TestCase):
    def setUp(self):
        self.packet = position()
        self.state = self.packet["state"]
        self.turn = self.state["turn"]
        self.turn.update(step="main", phase="precombat_main")
        del self.state["players"]["C"]
        self.me, self.rival = (self.state["players"][s] for s in "AB")
        self.me.update(life=7, bf=lands("GGGR"))
        self.rival.update(life=5, bf=[])
        self.pilot = NextPilot()

    def board(self):
        return self.pilot.history.read(self.packet, decision("priority", ["pass"]), True)

    def test_reachable_haste_threat_justifies_mana_over_a_larger_body(self):
        producer = creature("mana", 1, 1, m="{G}", mv=1, produced_mana=["G"],
                            forecast={"ability": {"mana_source": True}})
        body = creature("body", 4, 4, m="{2}{G}{G}", mv=4,
                        forecast={"entry": {"trigger": "permanent.enter.self"}},
                        effects={"entry": {"draw": 2, "_engine": 1}})
        finisher = creature("quick", 5, 5, m="{4}{R}", mv=5, k=["Haste"])
        self.me["hand"] = [producer, body, finisher]
        req = decision("priority", ["pass", issue("body", price={"GENERIC": 2, "G": 2}),
                                   issue("mana", price={"G": 1})])
        before = deepcopy(self.packet)
        self.assertEqual("mana", choose(self.pilot, self.packet, req).action_id)
        self.assertGreater(self.pilot.last_metrics["continuations"], 0)
        self.assertEqual(before, self.packet)
        self.assertEqual("body", choose(NextPilot(look_ahead=False), self.packet, req).action_id)
        finisher["m"] = "{4}{U}"
        self.assertEqual("body", choose(self.pilot, self.packet, req).action_id)
        # Even with the correct color the mana creature cannot attack and pay.
        finisher.update(m="{4}{R}", p=4)
        self.assertEqual("body", choose(self.pilot, self.packet, req).action_id)

    def test_immediate_damage_cannot_be_earned_from_the_same_spell_again(self):
        reward = creature("reward", 2, 2, mv=3, m="{2}{R}",
                          forecast={"cast": {"own_cast": True, "trigger": "spell.cast",
                                             "cast_types": ["instant", "sorcery"]}},
                          effects={"cast": {"damage_each_opponent": 2, "_engine": 1}})
        self.me.update(bf=lands("RRR"), hand=[reward, creature("rush", 1, 1, m="{R}", mv=1, k=["Haste"]),
                                              spell("burn", "{1}{R}", 2, {"damage": 3}, targets_players=True)])
        self.rival["life"] = 6
        req = decision("priority", ["pass", issue("burn", ["B"], price={"GENERIC": 1, "R": 1}),
                                   issue("rush", price={"R": 1}),
                                   issue("reward", price={"GENERIC": 2, "R": 1})])
        self.assertEqual("reward", choose(self.pilot, self.packet, req).action_id)
        self.rival["life"] = 3
        self.assertEqual("burn", choose(self.pilot, self.packet, req).action_id)

    def test_development_accounts_for_the_actual_blockers(self):
        self.me.update(bf=lands("UUGG"), hand=[creature("wing", 2, 2, k=["Flying"], mv=3, m="{2}{U}"),
                                               creature("ground", 4, 4, mv=4, m="{2}{G}{G}")])
        wall = creature("wall", 0, 8, k=["Defender"])
        self.rival.update(life=4, bf=[wall])
        req = decision("priority", ["pass", issue("wing", price={"GENERIC": 2, "U": 1}),
                                   issue("ground", price={"GENERIC": 2, "G": 2})])
        self.assertEqual("wing", choose(self.pilot, self.packet, req).action_id)
        wall.update(p=2, q=4, k=["Reach"])
        self.assertEqual("ground", choose(self.pilot, self.packet, req).action_id)

    def test_future_commander_uses_the_visible_tax(self):
        general = creature("leader", 3, 2, mv=4, m="{2}{B}{B}", k=["Haste", "Flying"], cmd=True)
        self.me["life"] = 3
        self.rival.update(cmd=[general], bf=[*lands("BBBB"), creature("guard", 2, 2)])
        # Give the other lands distinct public references.
        for land in self.rival["bf"][:4]:
            land["id"] += "_other"
        answer = spell("answer", "{1}{R}", 2, {"damage": 3})
        move = Candidate(issue("answer", ["guard"]), {"targets": {"t": ["guard"]}}, {"damage": 3})
        for tax, expected in ((0, True), (2, False), (0, True)):
            general.update(cmd_tax=tax)
            self.assertEqual(expected, hold_for_haste(self.board(), move, answer, ["guard"], move.effects))
        self.me["bf"].append(creature("flyer", 1, 1, k=["Flying"]))
        self.assertFalse(hold_for_haste(self.board(), move, answer, ["guard"], move.effects))

    def test_do_not_buff_a_creature_that_is_being_tapped_before_attackers(self):
        self.turn.update(step="beginning_combat", phase="combat")
        self.me["bf"].extend([creature("first", 2, 2), creature("second", 2, 2)])
        self.state["stack"] = [dict(id="effect", ctl="B", kind="activated_ability", targets=["first"],
                                    effects={"ability:x": {"tap": 0}})]
        boost = spell("bigger", "{G}", 1, {"modify_stats_until_end_of_turn": 3})
        effect = boost["effects"]["spell:front"]
        self.assertTrue(mistimed_boost(self.board(), boost, ["first"], effect))
        self.assertFalse(mistimed_boost(self.board(), boost, ["second"], effect))
        self.state["stack"][0]["effects"]["ability:x"]["damage"] = 3
        self.assertFalse(mistimed_boost(self.board(), boost, ["first"], effect))
        self.state["stack"].clear()
        self.turn["step"] = "combat_damage"
        self.state["combat"] = {"first_strike_step": 0, "damage_step": 1}
        self.assertTrue(mistimed_boost(self.board(), boost, ["first"], effect))
        self.state["combat"]["first_strike_step"] = 1
        self.assertFalse(mistimed_boost(self.board(), boost, ["first"], effect))

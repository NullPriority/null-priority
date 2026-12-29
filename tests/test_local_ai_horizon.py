"""Change one public resource. The reachable plan should change for that reason."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai_budget import resources
from quorune.local_ai_horizon import Horizon, available_payments
from quorune.local_ai_next import NextPilot
from quorune.local_ai_planning import Play
from quorune.local_ai_scoring import Candidate
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


def land(ref, *colors):
    return dict(id=ref, t="Land", produced_mana=list(colors))


def play(ref, **extra):
    move = Candidate(issue(ref), dict(cost_option="normal", **extra), {})
    return Play(12, move, "", Counter(GENERIC=1), frozenset((ref,)), frozenset(), frozenset())


class HorizonTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        del self.state["players"]["C"]
        self.me, self.them = (self.state["players"][s] for s in "AB")
        self.them.update(life=20, bf=[])
        self.state["turn"].update(step="main", phase="precombat_main")
        self.engine = dict(id="engine", t="Enchantment", mv=2, m="{2}",
                           forecast={"cast": {"own_cast": True, "trigger": "spell.cast", "cast_types": ("artifact",)}},
                           effects={"cast": {"draw": 1, "_engine": 1}})
        self.ally = dict(id="ally", t="Artifact", mv=1, m="{U}")
        self.me["hand"] = [self.engine, self.ally]
        self.me["bf"] = [land("s1", "G"), land("s2", "G"), land("s3", "G")]
        self.pilot = NextPilot()

    def board(self):
        return self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)

    def test_distinguish_no_blue_a_blue_source_and_one_used_twice(self):
        line = (play("engine"), play("ally"))
        cost = Counter(GENERIC=2, U=1)
        board = self.board()
        self.assertIsNone(available_payments(board, line, cost))
        one = Horizon(board, [], {})
        self.assertEqual((0., None), one._continuation([self.engine], [], {"engine"}))
        self.me["bf"][-1] = land("s3", "U", "G")
        board = self.board()
        payment = available_payments(board, line, cost)
        self.assertIsNotNone(payment)
        self.assertIsNone(available_payments(board, line, Counter(U=2, GENERIC=1)))
        horizon = Horizon(board, [], {})
        result = horizon.evaluate(line, cost, payment)
        self.assertEqual(5, result.value)
        self.assertIsNone(result.partner)
        self.assertEqual(0, horizon.evaluate(tuple(reversed(line)), cost, payment).value)
        self.assertIsNone(available_payments(board, (play("engine", convoke_cards=["s3"]), play("ally")), cost))
        self.assertIsNone(available_payments(board, (play("engine", sacrifice_cards=["s3"]), play("ally")), cost))
        self.assertIsNone(available_payments(board, (play("engine", discard_cards=["ally"]), play("ally")), cost))

    def test_a_single_future_land_only_pays_one_colored_pip_and_never_a_discarded_one(self):
        self.me["hand"].append(land("next", "U"))
        board = self.board()
        sources = resources(board)
        self.assertTrue(sources.can_untap_into(Counter(U=1, GENERIC=3)))
        self.assertFalse(sources.can_untap_into(Counter(U=2)))
        self.assertFalse(sources.can_untap_into(Counter(U=1), {"next"}))
        self.assertIsNone(sources.pay(Counter(U=1)))
        self.assertEqual((2.9, ("engine", "ally")),
                         Horizon(board, [], {})._continuation([self.engine], [], {"engine"}))

    def test_deferring_a_live_pair_only_earns_the_new_trigger(self):
        self.me.update(hand=[self.ally], bf=[self.engine, land("blue", "U")])
        req = decision("priority", ["pass", issue("ally", price={"U": 1})])
        board = self.pilot.history.read(self.obs, req, True)
        horizon = Horizon(board, [], {})
        self.assertEqual((0., None), horizon._continuation([self.engine], [], set()))
        second = {**self.engine, "id": "second"}
        self.assertEqual((2.9, ("second", "ally")),
                         horizon._continuation([self.engine, second], [second], {"second"}))
        self.me["bf"][-1]["tap"] = 1
        self.assertEqual((2.9, ("engine", "ally")),
                         Horizon(self.board(), [], {})._continuation([self.engine], [], set()))

    def test_avoid_tapping_the_only_guard_but_allow_an_equivalent_land(self):
        self.me.update(life=4, bf=[creature("guard", 2, 2, produced_mana=["U"])], hand=[self.ally])
        self.them["bf"] = [creature("power", 5, 5, k=["Trample"])]
        spell_offer = issue("ally", price={"U": 1})
        tap = dict(id="tap", action="activate", source="guard", ability="ab1", mana_ability=True)
        original = deepcopy(self.obs)
        req = decision("priority", ["pass", tap, spell_offer])
        answer = choose(self.pilot, self.obs, req)
        self.assertEqual("pass", answer.action_id)
        self.assertIn("blocker", answer.reason)
        self.assertEqual(self.obs, original)
        self.me["bf"].append(land("island", "U"))
        extra = {**tap, "id": "other", "source": "island"}
        req = decision("priority", ["pass", tap, extra, spell_offer])
        self.assertEqual("ally", choose(self.pilot, self.obs, req).action_id)

    def test_plan_expires_if_the_enabler_disappears_or_control_changes(self):
        self.me["bf"].append(land("back", "U"))
        req = decision("priority", ["pass", issue("engine", price={"GENERIC": 2})])
        self.assertEqual("engine", choose(self.pilot, self.obs, req).action_id)
        self.assertGreater(self.pilot.last_metrics["continuations"], 0)
        self.me["hand"].remove(self.engine)
        self.me["bf"].append(self.engine)
        self.assertEqual(("engine", "ally"), self.board().follow_up)
        self.me["bf"].remove(self.engine)
        self.them["bf"].append(self.engine)
        self.assertIsNone(self.board().follow_up)
        self.me["bf"].append(self.them["bf"].pop())
        self.assertIsNone(self.board().follow_up)

    def test_mulligan_unproductive_acceleration_but_keep_a_real_fixer(self):
        self.me["bf"] = []
        mana = {"mana_source": True, "mana_colors": ("G",)}
        self.me["hand"] = [
            land("l1", "G"), land("l2", "G"),
            dict(id="rock", t="Artifact", mv=2, m="{2}", forecast={"a": mana}),
            creature("two", 2, 2, m="{1}{R}", mv=2), creature("three", 3, 3, mv=3, m="{1}{R}{G}"),
            creature("four", 4, 4, m="{2}{R}{R}", mv=4), spell("six", "{5}{R}", 6, {"draw": 2}),
        ]
        req = decision("mulligan.declare", ["keep", "mulligan"], mulligan_reason_required=False)
        self.assertEqual("mulligan", choose(self.pilot, self.obs, req).action_id)
        mana["mana_colors"] = ("R",)
        self.assertEqual("keep", choose(self.pilot, self.obs, req).action_id)

    def test_matching_a_flexible_source_is_independent_of_order(self):
        self.me["bf"] = [land("a1", "B", "U"), land("a2", "R", "U"), land("a3", "R", "U")]
        for _ in range(2):
            funds = resources(self.board())
            self.assertEqual({"a1", "a2", "a3"}, funds.pay(Counter(B=1, U=2)))
            self.assertIsNone(funds.pay(Counter(B=2, R=1)))
            self.me["bf"].reverse()

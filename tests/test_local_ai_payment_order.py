"""Before a paid line, float only an issued reversible, single-color land activation."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai_next import NextPilot
from quorune.local_ai_payment_order import tap_for_line
from quorune.local_ai_scoring import Candidate
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue


def tap(ref):
    tag = dict(kind="pure_tap", fixed_output=True, has_side_effect=False, spends_mana=False,
               reversible_if_unspent=True)
    return dict(id="tap-" + ref, action="activate", source=ref, ability="tap", mana_ability=True,
                cost_summary={"tap": 1}, mana_tag=tag)


def basic(ref, color):
    return dict(id=ref, t="Basic Land", produced_mana=[color])


class PaymentOrderTests(TestCase):
    def setUp(self):
        self.packet = position()
        self.state = self.packet["state"]
        del self.state["players"]["C"]
        self.state["turn"].update(step="main", phase="precombat_main")
        self.state["players"]["B"].update(life=20, bf=[])
        self.me = self.state["players"]["A"]
        self.me.update(life=20, bf=[basic(x, "G" if x in "ab" else "R") for x in "abcd"],
                       hand=[creature(x, 2, 2, m="{1}{G}", mv=2) for x in ("one", "two")])
        self.pilot = NextPilot()
        self.price = Counter(GENERIC=1, G=1)

    def request(self):
        return decision("priority", ["pass", *[tap(c["id"]) for c in self.me["bf"] if not c.get("tap")],
                                     *[issue(c["id"], price=dict(self.price)) for c in self.me["hand"]]])

    def test_two_casts_keep_one_colored_pip_each_and_recheck_floating_mana(self):
        packet = deepcopy(self.packet)
        reply = choose(self.pilot, self.packet, self.request())
        self.assertEqual("tap-c", reply.action_id)
        self.assertEqual({}, reply.choices)
        self.assertEqual(packet, self.packet)
        self.me["bf"][2]["tap"] = True
        self.me["mana"] = {"R": 1}
        self.assertIn(choose(self.pilot, self.packet, self.request()).action_id, {"one", "two"})

    def test_no_prelude_when_there_is_no_affordable_follow_up(self):
        self.me["bf"][1]["produced_mana"] = ["R"]
        self.assertIn(choose(self.pilot, self.packet, self.request()).action_id, {"one", "two"})
        self.me["bf"][1]["produced_mana"] = ["G"]
        self.me["hand"].pop()
        self.assertEqual("one", choose(self.pilot, self.packet, self.request()).action_id)

    def test_no_extra_tap_in_response_to_a_rival_or_using_untrusted_costs(self):
        for reason in ("side_effect", "not_reversible", "unknown", "life", "body", "opponent", "stack", "fields"):
            with self.subTest(reason=reason):
                packet = deepcopy(self.packet)
                state = packet["state"]
                candidate = Candidate(tap("c"), {}, {})
                tag = candidate.action["mana_tag"]
                if reason == "side_effect":
                    tag["has_side_effect"] = True
                elif reason == "not_reversible":
                    tag["reversible_if_unspent"] = False
                elif reason == "unknown":
                    del candidate.action["mana_tag"]
                elif reason == "life":
                    candidate.action["cost_summary"]["life"] = 1
                elif reason == "body":
                    state["players"]["A"]["bf"][2]["p"] = 2
                elif reason == "opponent":
                    state["turn"]["active"] = "B"
                elif reason == "stack":
                    state["stack"] = [dict(id="on-stack", ctl="B")]
                else:
                    candidate.choices["mana"] = ["R"]
                board = self.pilot.history.read(packet, self.request(), True)
                self.assertIsNone(tap_for_line(board, [candidate], self.price, self.price))

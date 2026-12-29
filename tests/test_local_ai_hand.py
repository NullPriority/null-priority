"""A mandatory payment is valued by the cards left in hand."""
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai_next import NextPilot
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


class HandTests(TestCase):
    def setUp(self):
        self.obs = position()
        del self.obs["state"]["players"]["C"]
        self.me = self.obs["state"]["players"]["A"]
        self.obs["state"]["turn"].update(phase="precombat_main", step="main")
        self.me["bf"] = [dict(id="l" + c, t="Land", produced_mana=[c]) for c in "RG"]
        self.me["hand"] = [spell("dig", "{1}{R}", 2, {"draw": 2}),
                           spell("removal", "{W}", 1, {"exile": 0}),
                           dict(id="source", t="Land", produced_mana=["W"]),
                           dict(id="extra", t="Land", produced_mana=["G"]),
                           creature("distant", 6, 6, mv=8, m="{5}{B}{B}{B}")]
        self.pilot = NextPilot()

    def selection(self, legal):
        spec = dict(count=1, destination="graveyard", legal_refs=legal, payment="discard",
                    type="object_ref_array", zone="hand")
        offer = issue("dig", fields={"discard_cards": spec})
        req = decision("priority", ["pass", offer])
        original = deepcopy(self.obs)
        reply = choose(self.pilot, self.obs, req)
        self.assertEqual(original, self.obs)
        self.assertEqual("dig", reply.action_id)
        return reply.choices["discard_cards"]

    def test_keep_live_answer_and_only_castable_color(self):
        self.assertEqual(["distant"], self.selection(["removal", "source", "extra", "distant"]))
        self.assertEqual(["extra"], self.selection(["removal", "source", "extra"]))

    def test_respect_constrained_domain_even_though_other_cards_cost_less_to_discard(self):
        self.assertEqual(["removal"], self.selection(["removal"]))

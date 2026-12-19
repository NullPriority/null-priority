import unittest
from unittest.mock import patch

import test_hand_exile_evoke as evoke
from quorune.cost_payments import pay_for_cost
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.stack_controller_payment_cost import _ReferencedManaCost


class PaymentTests(unittest.TestCase):
    def world(self):
        cls = type("DebitFixture", (evoke.HandExileEvokeRuntimeTests,), {})
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls().world(280078, mana={"G": 2, "C": 3})[0]

    def test_preflight(self):
        game = self.world()
        before = authoritative_state_hash(game.state)
        request = {"pay": "manual", "mana": [{"source": "unused"}]}
        with patch.object(game.engine, "_activate_mana_plan") as activate:
            for fields in ({"payment": []}, {"payment": {"G": True}},
                           {"snow_payment": {"G": 1}}, {"payment": {"G": -1}},
                           {"pay": "auto", "reserve": False},
                           {"allow_mana_abilities": False}):
                with self.subTest(fields=fields), self.assertRaises(GameRuleError):
                    pay_for_cost(game.engine, "A", {"G": 1}, dict(request, **fields))
            activate.assert_not_called()
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_locked(self):
        game = self.world()
        price = {"G": 1, "GENERIC": 3}
        step = {"source": "fixture", "choices": ["original"]}

        def change_price(*args, **kwargs):
            price.update(GENERIC=0)

        with patch.object(game.engine, "_activate_mana_plan", side_effect=change_price):
            paid = pay_for_cost(game.engine, "A", price, {
                "pay": "manual", "payment": {"G": 1, "C": 3}, "mana": [step]})
        step["choices"].clear()
        self.assertEqual(["original"], paid.activations[0]["choices"])
        self.assertEqual(3, paid.spent["C"])
        later = pay_for_cost(game.engine, "A", price, {"allow_mana_abilities": False})
        self.assertEqual(0, later.spent["C"])
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.assertEqual(3, paid.spent["C"])

    def test_zone_debit(self):
        from test_impl248_18 import ReferencedCostTests

        game = self.world()
        ref = ReferencedCostTests()
        ref.setUp()
        ref.spell.x_value = 3
        ref.data["mana_cost"] = "{X}{G}"
        for zone, generic in (("stack", 3), ("hand", 0)):
            ref.card.zone = zone
            spell = ref.spell if zone == "stack" else None
            price = _ReferencedManaCost.read(ref.host, ref.card, spell=spell).ordinary_payment()
            payment_opts = {"allow_mana_abilities": False}
            if generic == 3:
                payment_opts.update(pay="manual", payment={"G": 1, "C": 3})
            receipt = pay_for_cost(game.engine, "A", price, payment_opts)
            self.assertEqual(1, receipt.spent["G"])
            self.assertEqual(generic, receipt.spent["C"])
            if spell:
                ref.state.stack.pop()
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def test_tax_replay(self):
        cls = type("TaxFixture", (evoke.HandExileEvokeRuntimeTests,), {})
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        f = cls()
        game, spell, pitch, *_ = f.world(280079, mana={"C": 1}, extra=("Sphere of Resistance",))
        f.checkpoint(game)
        request = {"action_id": f.offer(game, spell)["id"], "pay": "manual",
                   "cost_option": "evoke", "exile_cards": [pitch.ref],
                   "allow_mana_abilities": False}
        f.reject(game, dict(request, payment={"C": True}))
        result = game.act("pilot:A", dict(request, payment={"C": 1}))
        self.assertTrue(result.ok, result.summary)
        for session in (game, f.replay(game, load=True)):
            self.assertEqual("exile", session.state.cards[pitch.object_id].zone)
            self.assertEqual(0, session.state.players["A"].mana_pool["C"])

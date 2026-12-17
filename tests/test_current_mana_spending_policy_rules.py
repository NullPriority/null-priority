"""CR 118.14. Use the same permission context as the cast owner."""

import unittest

import test_gonti_native as fixtures
from quorune.mana_restrictions import granted_spell_mana_spend_context, spell_mana_spend_context
from quorune.mana_spending_model import ManaSpendingPolicy
from quorune.rules.casting.spell_mana_payments import cast_cost_option_mana_spend_context
from quorune.semantic_runtime.mana_spending import current_mana_spending_policy


class PermissionSpendTests(unittest.TestCase):
    fixture = fixtures.GontiNativeTests

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_only_selected_exiled_spell_can_spend_green_for_colorless(self):
        fixture = self.fixture()
        game = fixture.session(2413212)
        host = game.engine
        gonti = fixture.add(host, fixtures.GONTI, zone="hand")
        spike = fixture.add_top(game, "Lava Spike")[0]
        ordinary = fixture.add(host, "Murder", zone="hand")
        fixture.ready(game, gonti, spike, ordinary, mana={"B": 2, "C": 2, "G": 1})
        fixture.choose_for_cast(game, gonti, spike, reserve={"G": 1})
        fixture.assert_selected_visibility(game, spike)
        context = cast_cost_option_mana_spend_context(host, "A", fixture.current(game, spike), "Sorcery")
        policy = current_mana_spending_policy(host, "A", context)
        self.assertIsNotNone(policy)
        remaining, actual = policy.pay({"G": 1}, {"C": 1}, {"G": 1})
        self.assertEqual((0, 1, 0), (remaining["G"], actual["G"], actual["C"]))
        for payer, other in (
            ("B", context),
            ("A", cast_cost_option_mana_spend_context(host, "A", ordinary, "Instant")),
            ("A", granted_spell_mana_spend_context(spell_mana_spend_context("Sorcery"), "A", color_only=True)),
        ):
            modes = current_mana_spending_policy(host, payer, other) or ManaSpendingPolicy(frozenset())
            with self.assertRaises(ValueError):
                modes.pay({"G": 1}, {"C": 1}, {"G": 1})
        fixture.manual_cast(game, spike, {"G": 1}, targets=["D"])
        fixture.resolve_top(game)
        self.assertEqual(37, game.state.players["D"].life)
        fixture.replay(game, load=True)

import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune.rules.casting import costs, static_modifiers
from quorune.cost_payments import pay_for_cost
from quorune.errors import GameRuleError


class PriceTests(unittest.TestCase):
    def test_mandatory(self):
        def quote(rows, response):
            option = {}
            with patch.object(costs, "legacy_additional_cost_candidates", return_value=["a", "b"]):
                valid = costs._apply_additional_costs(
                    None, "A", None, option, rows, response, hint=False,
                    choice_schema={}, spend_context=None, exclude_sources=set())
            return option if valid else None

        discard = {"kind": "discard"}
        sacrifice = {"kind": "sacrifice"}
        choices = {"discard_cards": ["a"], "sacrifice_cards": ["b"]}
        valid = quote([discard, sacrifice], choices)
        self.assertEqual([discard, sacrifice], valid["additional_costs"])
        self.assertEqual([0, 1], [row["index"] for row in valid["selected_additional_costs"]])
        for malformed in ({}, dict(discard, count=True), dict(discard, count=0)):
            self.assertIsNone(quote([malformed, sacrifice], choices))
        for bad in ("a", ["b"], [True], {"a": 1}, []):
            self.assertIsNone(quote([discard, sacrifice], dict(choices, discard_cards=bad)))
        self.assertIsNone(quote([discard, discard], choices))

    def test_repair279_costs_PriceTests_exile(self):
        option = {"exile_candidates": ["a", "b"], "selected_additional_costs": [
            {"kind": "discard", "cards": ["b"]}]}
        for response in ({"exile_card": "a"}, {"exile_cards": ["a"]}):
            self.assertEqual("a", costs._hand_exile_selection(response, option))
        for bad in ("a", ["a", "b"], ["b"], [1], {}, None):
            self.assertIsNone(costs._hand_exile_selection({"exile_cards": bad}, option))

    def test_repair279_costs_PriceTests_price(self):
        host = Mock()
        host._mana_vector.side_effect = lambda raw: {"GENERIC": 0, **raw}
        host._alternate_cost_condition_met.return_value = True
        host.semantics.runtime_handler_programs_for_oracle.return_value = ()
        card = NS(zone="hand", oracle_id="oracle")
        schema = {"alternate_costs": [{"id": "alt", "requirements": {"GENERIC": 1}}],
                  "optional_costs": [{"id": "kick", "requirements": {"GENERIC": 2}}]}
        from quorune.rules.casting.option_expansion import expand_optional_mana_costs
        base = costs.declared_alternative_base_options(host, "A", card, schema, commander_tax=2)
        ordinary, kicked = expand_optional_mana_costs(host, card, base, schema)
        self.assertEqual("alt", kicked["base_cost_option"])
        modifiers = [NS(generic_adjustment=3, generic_reduction=0)]
        with patch.object(static_modifiers, "active_fixed_spell_cost_reductions", return_value=modifiers),              patch.object(static_modifiers, "compiled_self_spell_cost_reduction_specs", return_value=[object()]),              patch.object(static_modifiers, "evaluated_self_reduction", return_value={"GENERIC": 7}):
            static_modifiers.apply_cast_static_reductions(host, "A", card, kicked, program=None)
        self.assertEqual(1, kicked["requirements"]["GENERIC"])
        self.assertEqual(3, ordinary["requirements"]["GENERIC"])
        self.assertEqual(1, schema["alternate_costs"][0]["requirements"]["GENERIC"])
        host._alternate_cost_condition_met.return_value = False
        self.assertFalse(costs.declared_alternative_base_options(host, "A", card, schema, commander_tax=2))

    def test_invalid_steps(self):
        for bad in ("a", [None], {"source": "a"}, [["a"]]):
            with self.assertRaisesRegex(GameRuleError, "array"):
                pay_for_cost(None, "A", {"B": 1}, {"pay": "manual", "mana": bad})

    def test_funding(self):
        import test_hand_exile_evoke as evoke
        fixture = type("LivePrice", (evoke.HandExileEvokeRuntimeTests,), {})
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        f = fixture()
        game, spell, pitch, *_ = f.world(279079, mana={"C": 1}, extra=("Sphere of Resistance",))
        f.checkpoint(game)
        request = {"action_id": f.offer(game, spell)["id"], "pay": "auto", "cost_option": "evoke",
                   "exile_cards": [pitch.ref], "allow_mana_abilities": False}
        f.reject(game, dict(request, mana=[{"source": "invalid"}]))
        result = game.act("pilot:A", request)
        self.assertTrue(result.ok, result.summary)
        for session in (game, f.replay(game, load=True)):
            self.assertEqual("exile", session.state.cards[pitch.object_id].zone)
            self.assertEqual(0, session.state.players["A"].mana_pool["C"])

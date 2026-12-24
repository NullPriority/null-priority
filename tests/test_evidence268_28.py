'''Boundary checks for disguise, plot and Spree under the November rules.'''

import scenario_protocol_fixture as scenario
from types import SimpleNamespace
import unittest

from common import advance_fixture_turn
from quorune.record import authoritative_state_hash
from quorune.rules.casting.spree_costs import with_spree_mode_cost_options
from quorune.util import mana_cost_to_vector
import test_fixed_zone_cast_lifecycles as lifecycle
import test_morph_rules as morph
import test_spree_mode_costs as spree


class KeywordBoundaryTests(unittest.TestCase):
    def fixture(self, suite):
        suite.setUpClass()
        self.addCleanup(suite.tearDownClass)
        return suite()

    def test_disguise_cannot_be_borrowed_by_another_card_in_hand(self):
        fixture = self.fixture(morph.FixedManaMorphRuntimeTests)
        game = fixture.session(26816803, players=4)
        hellion = fixture.add_card(game, name="Riftburst Hellion", ref="PERMITTED")
        spell = fixture.add_card(game, name="Murder", ref="ORDINARY")
        engine = game.engine
        engine.state.players["B"].mana_pool.update({"C": 3})
        fixture.prepare_priority(game)
        offers = {row["id"] for row in engine._priority_action_hints("B")["actions"]}
        prefix = f"cast-{morph.DISGUISE_CAST_METHOD}:"
        self.assertIn(prefix + hellion.ref, offers)
        self.assertNotIn(prefix + spell.ref, offers)
        before = authoritative_state_hash(engine.state)
        rejected = game.act("pilot:B", {"action_id": prefix + spell.ref})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": prefix + hellion.ref})
        self.assertEqual("stack", engine.state.cards[hellion.object_id].zone)
        self.assertEqual("hand", engine.state.cards[spell.object_id].zone)
        self.assertEqual(0, sum(engine.state.players["B"].mana_pool.values()))

    def test_only_the_later_plot_cast_goes_on_the_stack(self):
        fixture = self.fixture(lifecycle.FixedZoneCastLifecycleRuntimeTests)
        game = fixture.session(26817002, players=4)
        engine = game.engine
        card = fixture.add_card(game, name="Plot Lifecycle Fixture", ref="TWO-STAGES")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        fixture.prepare_main(game)
        stage = fixture.action(engine, card=card, action="stage_cast_lifecycle")
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": stage["id"], "pay": "auto"})
        self.assertFalse(engine.state.stack)
        self.assertEqual("exile", engine.state.cards[card.object_id].zone)
        self.assertEqual(0, sum(engine.state.players["A"].mana_pool.values()))
        advance_fixture_turn(engine)
        fixture.prepare_main(game)
        cast = fixture.action(engine, card=card, action="cast")
        result = game.act("pilot:A", {"action_id": cast["id"], "cost_option": "plot", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, len(engine.state.stack))
        self.assertEqual("stack", engine.state.cards[card.object_id].zone)
        self.assertEqual(0, sum(engine.state.players["A"].mana_pool.values()))

    def test_spree_plus_signs_do_not_charge_for_zero_price_modes(self):
        text = spree.TEXT.replace("{1}", "{0}").replace("{2}{B}", "{0}")
        ir = spree.SpreeModeCostCompilerTests().compile(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        program = SimpleNamespace(cost_schema=node.cost, target_schema=node.target_schema, coverage=node.mechanics)
        base = {"id": "normal", "kind": "normal", "requirements": mana_cost_to_vector("{W}")[0]}
        for selected in (["mode_1"], ["mode_2"], ["mode_1", "mode_2"]):
            with self.subTest(selected=selected):
                option, = with_spree_mode_cost_options(program, node.cost, [base], {"modes": selected}, hint=False)
                self.assertEqual(mana_cost_to_vector("{W}")[0], option["requirements"])
                self.assertEqual(selected, option["spree_modes"])
        self.assertEqual([], with_spree_mode_cost_options(program, node.cost, [base], {"modes": []}, hint=False))

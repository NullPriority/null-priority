import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.abilities import ActivatedAbility
from quorune.activation_cost_modifiers import ActivationManaReduction, activation_cost_prices
from quorune.replacement.immutable import FrozenMap


class Close218CostTests(unittest.TestCase):
    def test_untap_requires_currently_tapped(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        game = make_session(db, first, second, players=2, seed=2180201)
        keep_all(game)
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "A"
        engine.state.priority_passes = []
        engine.state.stack.clear()
        source = find_fixture_card(engine, "A", "Goblin Engineer")
        engine.move_card(source.object_id, "battlefield", controller="A", tapped=False, log=False)
        source.acquired_control_turn_count = -1
        ability = ActivatedAbility(ability_id="ab-untap", line_index=0,
            oracle_line="{Q}: Draw a card.", cost_text="{Q}", effect_text="Draw a card.",
            zones=("battlefield",), mana={}, untap_source=True)
        for tapped in (False, True, False):
            source.tapped = tapped
            expected = ("payable", None) if tapped else ("unavailable", "untap_cost_unavailable")
            self.assertEqual(expected, engine._ability_availability("A", source, ability))

    def test_absent_component_discount_only_reaches_generic(self):
        for symbol in ("C", "U"):
            for generic, expected in ((4, 2), (1, 0), (0, 0)):
                discount = ActivationManaReduction(FrozenMap({symbol: 2}))
                price, = activation_cost_prices({"GENERIC": generic, "G": 3}, (), own_reductions=(discount,))
                self.assertEqual((expected, 3, 0), tuple(price.requirements[k] for k in ("GENERIC", "G", symbol)))

    def test_matching_component_precedes_generic_spillover(self):
        for symbol in ("C", "U"):
            for amount, expected in ((1, (1, 3)), (2, (0, 3)), (4, (0, 1)), (8, (0, 0))):
                discount = ActivationManaReduction(FrozenMap({symbol: amount}))
                base = {"GENERIC": 3, symbol: 2, "B": 1}
                price, = activation_cost_prices(base, (), own_reductions=(discount,))
                self.assertEqual((*expected, 1), tuple(price.requirements[k] for k in (symbol, "GENERIC", "B")))
                self.assertEqual((price,), activation_cost_prices(base, (), own_reductions=(discount,)))

    def test_lore_jump_excludes_previous_and_past_final(self):
        from tests import test_saga_counter_progression as fixtures
        from quorune.saga_progression import dispatch_saga_chapters

        class LocalSagaFixture(fixtures.SagaCounterProgressionTests):
            pass

        LocalSagaFixture.setUpClass()
        self.addCleanup(LocalSagaFixture.tearDownClass)
        helper = LocalSagaFixture()
        engine = helper.session(2180202, players=4).engine
        record = helper.register_ordinary_saga_chapters(engine)
        saga = helper.add_saga(engine, seat="B", ref="jump", zone="battlefield", oracle_id=record.oracle_id)
        for old, new, events in ((0, 2, [1, 2]), (2, 2, []), (2, 4, [3]), (4, 5, [])):
            saga.counters["lore"] = new
            batch = []
            dispatch_saga_chapters(engine, saga, previous_lore=old, trigger_batch=batch)
            self.assertCountEqual([f"saga.chapter.{i}" for i in events],
                                  [item.normalized_event_id for item in batch])

import unittest

from quorune.activation_cost_modifiers import ActivationManaReduction, activation_cost_prices
from quorune.characteristic_evaluation import type_parts
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap


class ClosureTests(unittest.TestCase):
    def test_closure_w218_02_ClosureTests_untap_requires_currently_tapped(self):
        from tests import test_all_kind_counter_doubling as controls

        class Fixture(controls.AllKindCounterTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        helper = Fixture()
        for tapped in (True, False):
            session = helper.session(223021)
            source = helper.add(session.engine, "Gilder Bairn")
            source.acquired_control_turn_count = -1
            source.tapped = tapped
            target = helper.add(session.engine, "Generic Bound Body", seat="B")
            target.counters["charge"] = 1
            helper.prepare(session, mana={"U": 1, "C": 2})
            helper.checkpoint(session)
            if tapped:
                action = next(a for a in helper.actions(session)
                              if a["id"].startswith("activate:" + source.ref + ":"))
                command = {"action_id": action["id"], "targets": [target.ref], "pay": "auto"}
                result = session.act("pilot:A", dict(command))
                self.assertTrue(result.ok, result.summary)
                self.assertFalse(session.state.cards[source.object_id].tapped)
                self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
            else:
                self.assertIn(source.ref, command["action_id"])
                self.assertEqual([target.ref], command["targets"])
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", dict(command)).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))

    def test_final_level_persists_above_threshold_and_revokes_on_descent(self):
        from tests import test_leveler_bands as controls

        class Fixture(controls.LevelerBandRuntimeTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        helper = Fixture()
        session = helper.session(223022)
        engine = session.engine
        beast = helper.add_card(session, name="Beastbreaker of Bala Ged", ref="beast")
        beast.counters["charge"] = 9
        for level, size, trample in ((2, 4, False), (17, 6, True), (3, 4, False), (0, 2, False)):
            beast.counters["level"] = level
            self.assertEqual((size, size), tuple(engine._numeric_stat(beast.object_id, stat)
                                                  for stat in ("power", "toughness")))
            self.assertEqual(trample, "Trample" in engine._effective_card_data(beast)["keywords"])

    def test_type_sections_are_distinct_and_optional(self):
        self.assertEqual(({"artifact"}, set(), set()), type_parts("Artifact"))
        self.assertEqual(
            ({"artifact", "creature"}, {"human", "wizard"}, {"legendary"}),
            type_parts("Legendary Artifact Creature — Human Wizard"),
        )

    def test_paid_five_colors_preserves_red_mana_cost_on_stack(self):
        from tests import test_global_alternative_costs as controls

        class Fixture(controls.GlobalAlternativeCostTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        helper = Fixture()
        session = helper.session(223023)
        source = helper.add(session.engine, "Fist of Suns", zone="hand")
        bolt = helper.add(session.engine, "Lightning Bolt", zone="hand", ref="grant-bolt")
        price = dict.fromkeys("WUBRG", 1)
        helper.prepare(session, mana={**price, "C": 3})
        helper.checkpoint(session)
        helper.cast(session, source, {"C": 3})
        self.assertIsNone(helper.resolve(session))
        helper.cast(session, bolt, price, ["B"], grant=True)
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        spell = session.state.cards[bolt.object_id]
        self.assertEqual("stack", spell.zone)
        self.assertEqual("{R}", session.engine._effective_card_data(spell)["mana_cost"])
        self.assertIsNone(helper.resolve(session))
        self.assertEqual(37, session.state.players["B"].life)

    def test_closure_w218_02_ClosureTests_absent_component_discount_only_reaches_generic(self):
        for symbol in ("C", "U"):
            for generic, expected in ((4, 2), (1, 0), (0, 0)):
                discount = ActivationManaReduction(FrozenMap({symbol: 2}))
                price, = activation_cost_prices({"GENERIC": generic, "G": 3}, (), own_reductions=(discount,))
                self.assertEqual((expected, 3, 0), tuple(price.requirements[k] for k in ("GENERIC", "G", symbol)))

    def test_closure_w218_02_ClosureTests_matching_component_precedes_generic_spillover(self):
        for symbol in ("C", "U"):
            for amount, expected in ((1, (1, 3)), (2, (0, 3)), (4, (0, 1)), (8, (0, 0))):
                discount = ActivationManaReduction(FrozenMap({symbol: amount}))
                base = {"GENERIC": 3, symbol: 2, "B": 1}
                price, = activation_cost_prices(base, (), own_reductions=(discount,))
                self.assertEqual((*expected, 1), tuple(price.requirements[k] for k in (symbol, "GENERIC", "B")))
                self.assertEqual((price,), activation_cost_prices(base, (), own_reductions=(discount,)))

    def test_closure_w218_02_ClosureTests_lore_jump_excludes_previous_and_past_final(self):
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
                                  [engine.semantics.get(item.semantic_key).event for item in batch])

        # Dispatch both labels of one printed line, then resolve each collected
        # stack item independently. Ordering choices are covered by APNAP tests.
        engine = helper.session(223024, players=4).engine
        record = helper.register_ordinary_saga_chapters(engine)
        saga = helper.add_saga(engine, seat="A", ref="shared-line", zone="battlefield",
                               oracle_id=record.oracle_id)
        saga.counters["lore"] = 3
        batch = []
        dispatch_saga_chapters(engine, saga, previous_lore=1, trigger_batch=batch)
        self.assertCountEqual(["saga.chapter.2", "saga.chapter.3"],
                              [engine.semantics.get(item.semantic_key).event for item in batch])
        initial = len(engine.state.players["A"].zones["hand"])
        engine.state.stack.extend(batch)
        for count in (1, 2):
            item = engine.state.stack[-1]
            program = engine.semantics.get(item.semantic_key)
            engine._begin_resolve_item(item, program.effects, program.destination)
            self.assertEqual(initial + count, len(engine.state.players["A"].zones["hand"]))
        self.assertFalse(engine.state.stack)

    def test_printed_zero_requires_a_cast_and_absent_cost_is_not_zero(self):
        from tests import test_cast_mana_value_source_growth as growth
        from tests import test_global_alternative_costs as alternatives

        class Costs(growth.CastManaValueSourceGrowthTests):
            pass

        class Missing(alternatives.GlobalAlternativeCostTests):
            pass

        Costs.setUpClass()
        self.addCleanup(Costs.tearDownClass)
        helper = Costs()
        game = helper.session(223025)
        zero = helper.add(game.engine, "Ornithopter", zone="hand")
        second = helper.add(game.engine, "Ornithopter", zone="hand", ref="second-ornithopter")
        positive = helper.add(game.engine, "Grizzly Bears", zone="hand")
        helper.prepare(game, mana={})
        helper.checkpoint(game)
        helper.priority(game, "A")
        self.assertEqual("{0}", game.engine._effective_card_data(zero)["mana_cost"])
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn("cast:" + zero.ref, [row["id"] for row in actions])
        self.assertNotIn("cast:" + positive.ref, [row["id"] for row in actions])
        self.assertFalse(game.state.stack)
        self.assertEqual("hand", zero.zone)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        helper.cast_for(game, "A", zero)
        self.assertEqual("stack", game.state.cards[zero.object_id].zone)
        self.assertEqual(1, len(game.state.stack))
        helper.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn("cast:" + second.ref, [row["id"] for row in actions])
        self.assertEqual("hand", second.zone)
        helper.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[zero.object_id].zone)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))

        Missing.setUpClass()
        self.addCleanup(Missing.tearDownClass)
        other = Missing()
        game = other.session(223026)
        absent = other.add(game.engine, "Ancestral Vision", zone="hand")
        other.prepare(game, mana={})
        other.checkpoint(game)
        other.priority(game, "A")
        self.assertFalse(game.engine._effective_card_data(absent)["mana_cost"])
        self.assertIsNone(other.cast_row(game, absent))
        self.assertEqual("hand", absent.zone)
        self.assertFalse(game.state.stack)

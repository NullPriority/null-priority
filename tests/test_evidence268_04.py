"""Cross-check printed symbols against actual payments and runtime identities."""

import unittest

from quorune.record import authoritative_state_hash
from quorune.rules.casting.face_queries import printed_phyrexian_cast_options
from quorune.util import mana_cost_to_vector, pay_mana_from_pool


class PrintedSymbolsTests(unittest.TestCase):
    def fixture(self, case):
        class Scene(case):
            pass

        self.addCleanup(Scene.doClassCleanups)
        Scene.setUpClass()
        self.addCleanup(Scene.tearDownClass)
        return Scene()

    def test_bound_x_and_digit_accept_each_mana_type(self):
        options = printed_phyrexian_cast_options("{1}{X}{G/P}", x_value=1, commander_tax=0)
        price, = [row["requirements"] for row in options if row["requirements"].get("G") == 1]
        self.assertEqual(2, price["GENERIC"])
        for symbol in "WUBRGC":
            with self.subTest(symbol=symbol):
                pool = dict.fromkeys("WUBRGC", 0)
                pool["G"] = 1
                pool[symbol] += 2
                original = pool.copy()
                for declared in (None, original.copy()):
                    left, spent = pay_mana_from_pool(pool, price, payment=declared)
                    self.assertEqual(dict.fromkeys("WUBRGC", 0), left)
                    self.assertEqual(original, spent)
                    self.assertEqual(original, pool)
                short = original.copy()
                short[symbol] -= 1
                before = short.copy()
                with self.assertRaises(ValueError):
                    pay_mana_from_pool(short, price)
                self.assertEqual(before, short)

    def test_colorless_is_not_an_interchangeable_generic_slot(self):
        price, residual = mana_cost_to_vector("{C}{1}")
        self.assertEqual([], residual)
        for symbol in "WUBRG":
            with self.subTest(symbol=symbol):
                pool = {"C": 1, symbol: 2}
                with self.assertRaises(ValueError):
                    pay_mana_from_pool(pool, price, payment={symbol: 2})
                with self.assertRaises(ValueError):
                    pay_mana_from_pool({symbol: 2}, price)
                self.assertEqual({"C": 1, symbol: 2}, pool)
                left, spent = pay_mana_from_pool(pool, price)
                self.assertEqual((0, 1, 1, 1), (left["C"], left[symbol], spent["C"], spent[symbol]))

    def test_twice_funded_source_costs_require_a_new_transition(self):
        from tests import test_all_kind_counter_doubling as counters

        scene = self.fixture(counters.AllKindCounterTests)
        for name, tapped, mana, reason in (
            ("Gilder Bairn", True, {"U": 2, "C": 4}, "untap_cost_unavailable"),
            ("Zimone, Paradox Sculptor", False, {"U": 2, "G": 2}, "source_tapped"),
        ):
            with self.subTest(name=name):
                game = scene.session(268041 + int(tapped))
                source = scene.add(game.engine, name)
                source.acquired_control_turn_count = -1
                source.tapped = tapped
                target = scene.add(game.engine, "Generic Bound Body")
                target.counters["charge"] = 1
                scene.prepare(game, mana=mana)
                action = next(row for row in scene.actions(game)
                              if row["id"].startswith("activate:" + source.ref + ":"))
                ability = next(a for a in game.engine._activated_abilities(source)
                               if action["id"] == f"activate:{source.ref}:{a.ability_id}")
                command = {"action_id": action["id"], "targets": [target.ref], "pay": "auto"}
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                current = game.state.cards[source.object_id]
                self.assertEqual(not tapped, current.tapped)
                self.assertEqual(sum(mana.values()) // 2, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual(("unavailable", reason),
                                 game.engine._ability_availability("A", current, ability))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_final_band_revokes_on_counter_loss_and_reappears(self):
        from tests import test_leveler_bands as levels

        scene = self.fixture(levels.LevelerBandRuntimeTests)
        game = scene.session(268043)
        body = scene.add_card(game, name="Beastbreaker of Bala Ged", ref="high-level")
        for count, size, trample in ((12, 6, True), (3, 4, False), (0, 2, False), (4, 6, True)):
            with self.subTest(count=count):
                body.counters["level"] = count
                self.assertEqual((size, size), tuple(game.engine._numeric_stat(body.object_id, stat)
                                                     for stat in ("power", "toughness")))
                self.assertEqual(trample, "Trample" in game.engine._effective_card_data(body)["keywords"])

    def test_grouped_chapters_only_cross_new_thresholds(self):
        from tests import test_saga_counter_progression as sagas
        from quorune.saga_progression import dispatch_saga_chapters

        scene = self.fixture(sagas.SagaCounterProgressionTests)
        for previous, current, expected in ((0, 1, [1]), (1, 3, [2, 3]), (2, 2, [])):
            with self.subTest(previous=previous, current=current):
                engine = scene.session(268044, players=4).engine
                saga = scene.add_permanent(engine, seat="A", name="Grouped Chapter Fixture", ref="threshold")
                saga.counters["lore"] = current
                batch = []
                dispatch_saga_chapters(engine, saga, previous_lore=previous, trigger_batch=batch)
                self.assertCountEqual([f"saga.chapter.{n}" for n in expected],
                                      [engine.semantics.get(item.semantic_key).event for item in batch])

    def test_ticket_symbols_reach_only_the_effect_controller(self):
        from tests import test_fixed_player_counter_placement_effects as counters

        scene = self.fixture(counters.FixedPlayerCounterPlacementRuntimeTests)
        game = scene.session(268045)
        for text, expected in (("You get {TK}{TK}.", {"ticket": 2}),
                               ("You get {E}.", {"ticket": 2, "energy": 1})):
            template = counters.fixed_player_counter_placement_effect_template(text)
            self.assertIsNotNone(template)
            effect, = template.effects
            plan = counters.FixedPlayerCounterPlacementHandler().lower(
                dict(effect, source="departed-source"), scene.context(actor="C"),
            )
            counters.execute_intent_plan(game.engine, plan)
            for seat in "ABCD":
                self.assertEqual(expected if seat == "C" else {},
                                 counters.player_counter_snapshot(game.state.players[seat]))

    def test_matching_graveyard_artifact_token_is_not_a_card(self):
        from tests import test_object_identity as objects

        scene = self.fixture(objects.ObjectIdentityAndTokenLifecycleTests)
        engine = scene.make_engine(268046)
        original = scene.card(engine, "A", "Sol Ring")
        token_ref, = engine.create_token("A", name="Ring Replica", characteristics={"type_line": "Token Artifact"})
        replica = scene.card(engine, "A", "Ring Replica")
        for obj in (original, replica):
            engine.move_card(obj.object_id, "graveyard", log=False)
        group = objects.TargetGroup.from_mapping({"zones": ["graveyard"], "categories": ["card"], "count": 1})
        choices = engine._target_candidates("A", group)
        self.assertIn(original.ref, choices)
        self.assertNotIn(token_ref, choices)
        self.assertTrue(original.is_card_object)
        self.assertFalse(replica.is_card_object)

    def test_class_offer_requires_predecessor_and_main_phase(self):
        from tests import test_class_lifecycle as classes

        scene = self.fixture(classes.ClassLifecycleRuntimeTests)
        game = scene.session(268047)
        source = scene.add_class(game)
        scene.prepare_priority(game)
        abilities = scene.class_abilities(game.engine, source)
        second = abilities[2]
        third = abilities[3]
        self.assertEqual(("payable", None), game.engine._ability_availability("A", source, second))
        self.assertNotIn(f"activate:{source.ref}:{third.ability_id}", scene.action_ids(game))
        game.state.phase = "beginning"
        game.state.step = "draw"
        game.engine.permissions.invalidate_current()
        self.assertEqual(("unavailable", "sorcery_timing"),
                         game.engine._ability_availability("A", source, second))

"""An announced X sets layer 7b for the resolving controller's current creatures."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_gain_and_get_sets as gain_controls


class BiomassMutationTests(InheritedNativeFixture, unittest.TestCase):
    advance = gain_controls.GainAndGetSetTests.advance

    setUpClass = native_fixture.native_database_setup(
        filename='biomass-mutation.sqlite3',
        sources=('bound-effect-program-cards.json', 'attached-protection-cards.json', 'biomass-mutation-cards.json'),
        deck_name='Base stats',
        commander='Generic Bound Commander',
        land='Generic Bound Plains',
        cleanup_temporary=True,
        cleanup_database=True,
    )

    @classmethod
    def tearDownClass(cls):
        pass

    def test_announced_x_base_effect_demands_its_cost_and_exact_recipients(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.resolution_characteristic_model import DERIVED_CHARACTERISTIC_CAPABILITY
        from quorune.replacement.immutable import thaw_value

        game = self.session(751190)
        source = self.add(game.engine, "Biomass Mutation", zone="hand")
        self.assert_closed(game, source)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if DERIVED_CHARACTERISTIC_CAPABILITY in row.capability_dependencies)
        effect, = program.effects
        self.assertIsNone(program.target_schema)
        self.assertEqual("$controller", effect["predicate"]["controller"])
        changed = thaw_value(effect)
        changed["predicate"]["controller"] = "$target.0"
        self.assertFalse(bind_semantic_program_runtime(
            replace(program, effects=(changed,)), capability_registry=self.registry,
            profile="commander_review",
        )["strict"])
        original = self.db.lookup("Biomass Mutation", fuzzy=False)
        for variant in (
            replace(original, mana_cost="{G/U}{G/U}"),
            replace(original, oracle_text=original.oracle_text.replace("you control", "your opponents control")),
            replace(original, oracle_text=original.oracle_text.replace("end of turn", "your next turn")),
        ):
            with self.subTest(text=variant.oracle_text, cost=variant.mana_cost):
                ir = compile_oracle_card(variant, capability_registry=self.registry, capability_profile="commander_review")
                self.assertTrue(ir.material_residuals)

    def test_biomass_mutation_uses_mixed_hybrid_payment_and_freezes_the_current_creatures(self):
        game = self.session(751191)
        source = self.add(game.engine, "Biomass Mutation", zone="hand")
        body = self.add(game.engine, "Grizzly Bears", ref="current-biomass")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-biomass")
        later = self.add(game.engine, "Grizzly Bears", zone="hand", ref="later-biomass")
        game.state.cards[body.object_id].counters["+1/+1"] = 1
        scenario.prepare_checkpoint(self, game, source, mana={"G": 1, "U": 1, "C": 4})
        command = {"action_id": f"cast:{source.ref}", "x": 4, "pay": "auto"}
        before = authoritative_state_hash(game.state)
        for invalid in ({**command, "x": True}, {**command, "x": 5}, {**command, "targets": [foreign.ref]}):
            self.assertFalse(game.act("pilot:A", invalid).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(4, game.state.stack[-1].x_value)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual((5, 5), tuple(game.engine._numeric_stat(body.object_id, stat)
                                      for stat in ("power", "toughness")))
        self.assertEqual(2, game.engine._numeric_stat(foreign.object_id, "power"))
        self.assertEqual(2, game.engine._numeric_stat(later.object_id, "power"))
        self.advance(game, lambda current: current.state.active_player == "B"
                     and current.state.phase == "precombat_main")
        self.assertEqual(3, game.engine._numeric_stat(body.object_id, "power"))
        self.replay(game, load=True)

    def test_biomass_mutation_with_zero_x_performs_state_based_actions(self):
        game = self.session(751192)
        source = self.add(game.engine, "Biomass Mutation", zone="hand")
        body = self.add(game.engine, "Grizzly Bears", ref="zero-base")
        survivor = self.add(game.engine, "Grizzly Bears", ref="zero-base-counter")
        game.state.cards[survivor.object_id].counters["+1/+1"] = 1
        scenario.prepare_checkpoint(self, game, mana={"U": 2})
        accepted = game.act("pilot:A", {"action_id": f"cast:{source.ref}", "x": 0, "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[body.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[survivor.object_id].zone)
        self.assertEqual(1, game.engine._numeric_stat(survivor.object_id, "toughness"))
        self.replay(game, load=True)

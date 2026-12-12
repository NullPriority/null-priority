from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_attack_legendary_coattacker import CAPABILITY
from scripts.build_test_database import build_fixture_database


class LegendaryCoattackerDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "legendary-coattacker-draw.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/glimmer-lens-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("One source and a legendary coattacker", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_original_draw_requires_its_source_subject_and_legendary_coparticipant(self):
        record = self.db.lookup("Merry, Esquire of Rohan", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                ability, = (node for node in ir.faces[0].nodes if node.event == "creature.attacks")
                self.assertIn(CAPABILITY, ability.capability_dependencies)
                with patch("quorune.native_rules.native.legendary_coattacker_draw_subject", return_value="Pippin"):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_declaration_draws_once_across_two_defenders_and_requires_both_attackers(self):
        for index, mode in enumerate(("both", "nonlegendary", "source_absent")):
            with self.subTest(mode=mode):
                game = self.session(38150011 + index)
                source = self.add(game.engine, "Merry, Esquire of Rohan")
                legendary = self.add(game.engine, "Isamaru, Hound of Konda", ref="merry-legendary")
                ordinary = self.add(game.engine, "Grizzly Bears", ref="merry-ordinary")
                for card in (source, legendary, ordinary):
                    card.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                before = len(game.state.players["A"].draw_history)

                attacks = {
                    "both": [(source, "B"), (legendary, "C")],
                    "nonlegendary": [(source, "B"), (ordinary, "C")],
                    "source_absent": [(legendary, "B")],
                }[mode]
                self.attack(game, attacks)
                expected = int(mode == "both")
                self.assertEqual(expected, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + expected, len(game.state.players["A"].draw_history))
                self.replay(game, load=True)


    def test_equipped_draw_requires_the_equipped_attacker_and_a_distinct_declared_creature(self):
        from quorune.attachments import attach_objects

        for index, mode in enumerate(("different_defenders", "alone", "equipped_not_declared")):
            with self.subTest(mode=mode):
                game = self.session(38150021 + index)
                source = self.add(game.engine, "Glimmer Lens", seat="B")
                attached = self.add(game.engine, "Grizzly Bears", ref="lens-attached")
                first = self.add(game.engine, "Grizzly Bears", ref="lens-first-other")
                second = self.add(game.engine, "Grizzly Bears", ref="lens-second-other")
                for creature in (attached, first, second):
                    creature.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                attach_objects(game.state.cards, source, attached, source_timestamp=source.zone_timestamp,
                               players=game.state.players)
                self.prepare(game)
                self.checkpoint(game)
                before = {seat: len(game.state.players[seat].draw_history) for seat in ("A", "B")}
                declarations = {
                    "different_defenders": [(attached, "B"), (first, "C"), (second, "D")],
                    "alone": [(attached, "B")],
                    "equipped_not_declared": [(first, "C"), (second, "D")],
                }
                self.attack(game, declarations[mode])
                expected = int(mode == "different_defenders")
                self.assertEqual(expected, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before["B"] + expected, len(game.state.players["B"].draw_history))
                self.assertEqual(before["A"], len(game.state.players["A"].draw_history))
                self.replay(game, load=True)

    def test_equipped_draw_requires_the_native_minimum_coattacker_grammar(self):
        from dataclasses import replace

        record = self.db.lookup("Glimmer Lens", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        changed = replace(record, oracle_text=record.oracle_text.replace("at least one", "exactly one"))
        self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

import scenario_protocol_fixture as scenario
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_attack_legendary_coattacker import SOURCE_TEMPLATE
from scripts.build_test_database import build_fixture_database


class DeclaredCoattackerDrawTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="declared-coattacker-draw.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "legendary-coattacker-draw-cards.json",
            "declared-coattacker-draw-cards.json",
        ),
        deck_name="One source and a coattacker",
        land="Generic Bound Plains",
    )

    def test_requires_source_and_minimum_one_other_creature(self):
        record = self.db.lookup("Sokka, Lateral Strategist", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "creature.attacks")
        self.assertEqual(SOURCE_TEMPLATE, trigger.template_id)
        for before, after in (("Sokka", "Someone Else"), ("at least one", "exactly one"),
                              ("other creature", "other Ally"), ("a card", "two cards")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_declaration_draws_once_even_across_defenders_and_multiple_ordinary_attackers(self):
        for index, mode in enumerate(("pair", "three", "alone", "absent")):
            with self.subTest(mode=mode):
                game = self.session(38150131 + index)
                source = self.add(game.engine, "Sokka, Lateral Strategist")
                first = self.add(game.engine, "Grizzly Bears", ref="first-coattacker")
                second = self.add(game.engine, "Grizzly Bears", ref="second-coattacker")
                for card in (source, first, second):
                    card.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game, source)
                before = len(game.state.players["A"].draw_history)
                declarations = {
                    "pair": [(source, "B"), (first, "B")],
                    "three": [(source, "B"), (first, "C"), (second, "D")],
                    "alone": [(source, "B")],
                    "absent": [(first, "C"), (second, "D")],
                }
                self.attack(game, declarations[mode])
                expected = int(mode in ("pair", "three"))
                self.assertEqual(expected, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + expected, len(game.state.players["A"].draw_history))
                self.replay(game, load=True)

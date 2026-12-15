"""Boomerang Basics draws from the committed original controller of its return."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.return_controlled_draw import return_controlled_draw_node_dependencies
from scripts.build_test_database import build_fixture_database


BOOMERANG = "Boomerang Basics"
COMMANDER = "Isamaru, Hound of Konda"


class BoomerangBasicsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "shared-card-records.json": {"Unsummon"},
        }
        files = [ROOT / "tests/fixtures/boomerang-basics-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            rows = data["cards"]
            if isinstance(rows, dict):
                rows = [rows[name] for name in sorted(names)]
            cards = [row for row in rows if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "boomerang-basics.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(BOOMERANG, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_boomerang_draws_for_a_borrowed_original_and_skips_foreign_or_stale_targets(self):
        for case in ("borrowed", "foreign", "stale"):
            with self.subTest(case=case):
                game = self.session(9073277 + len(case))
                spell = self.add(game.engine, BOOMERANG, zone="hand", ref="boom-basics-spell")
                original = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand",
                                    ref="boom-basics-target")
                game.engine.move_card(original.object_id, "battlefield",
                                      controller="B" if case == "foreign" else "A",
                                      reason="Fixture original creature")
                response = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="boom-basics-response")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"U": 1})
                game.state.players["C"].mana_pool["U"] = 1
                self.checkpoint(game)
                self.cast_for(game, "A", spell, [game.state.cards[original.object_id].ref])
                hand = len(game.state.players["A"].zones["hand"])
                if case == "stale":
                    self.cast_for(game, "C", response, [game.state.cards[original.object_id].ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.settle(game)
                self.assertEqual(hand + int(case == "borrowed"), len(game.state.players["A"].zones["hand"]))
                returned = game.state.cards[original.object_id]
                self.assertEqual(("hand", "B"), (returned.zone, returned.owner))
                self.assertIn(returned.object_id, game.state.players["B"].zones["hand"])
                self.replay(game, load=True)

    def test_boomerang_requires_the_exact_original_nonland_return_and_conditional_draw(self):
        import _quorune_rules_native as native

        card = self.db.lookup(BOOMERANG, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, = ir.faces[0].nodes
        effect, = spell.effects
        self.assertTrue(return_controlled_draw_node_dependencies(effect, spell.target_schema))
        self.assertFalse(return_controlled_draw_node_dependencies(effect, {**spell.target_schema, "types_none": []}))
        matcher = native.DestructionCompiler.return_controlled_permanent_draw_text
        self.assertFalse(matcher(card.oracle_text.replace("controlled", "owned")))
        original = native.DestructionCompiler

        class WithdrawControlledDraw:
            def __getattr__(self, name):
                return getattr(original, name)

            def return_controlled_permanent_draw_text(self, _):
                return False

        with patch.object(native, "DestructionCompiler", WithdrawControlledDraw()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

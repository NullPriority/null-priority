"""One spell X drives both doubled stat loss and one simultaneous rad result."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import CastXAmountSpec
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


FALLOUT = "Nuclear Fallout"


class NuclearFalloutTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "nuclear-fallout-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "nuclear-fallout.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(FALLOUT, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_nuclear_fallout_doubles_stat_loss_but_gives_each_player_only_x_rad(self):
        for x in (0, 2):
            with self.subTest(x=x):
                game = self.session(311865 + x)
                fallout = self.add(game.engine, FALLOUT, zone="hand", ref="fallout-spell")
                fragile = self.add(game.engine, "Hill Giant", seat="B", ref="fallout-three-toughness")
                survivor = self.add(game.engine, "Colossapede", seat="C", ref="fallout-five-toughness")
                self.assert_closed(game, fallout)
                self.prepare(game, mana={"B": 2, **({"C": x} if x else {})})
                self.checkpoint(game)
                offer = self.action(game, "A", fallout)
                result = game.act("pilot:A", {"action_id": offer["id"], "x": x, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(x, game.state.stack[-1].x_value)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual({seat: x for seat in "ABCD"},
                                 {seat: game.state.players[seat].counters.get("rad", 0) for seat in "ABCD"})
                self.assertEqual("graveyard" if x else "battlefield", game.state.cards[fragile.object_id].zone)
                self.assertEqual((5 - 2 * x, 5 - 2 * x), tuple(
                    game.engine._numeric_stat(survivor.object_id, stat) for stat in ("power", "toughness")
                ))
                self.replay(game, load=True)

    def test_nuclear_fallout_preserves_the_three_symbolic_slots_and_rejects_changed_recipients(self):
        row = self.db.lookup(FALLOUT, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        stats, rad = node.effects
        doubled = CastXAmountSpec(coefficient=-2, schema_version=2).to_dict()
        self.assertEqual(doubled, stats["power"])
        self.assertEqual(doubled, stats["toughness"])
        self.assertEqual((CastXAmountSpec().to_dict(), "each-player"), (rad["amount"], rad["subjects"]))
        changed = replace(row, oracle_text=row.oracle_text.replace("Each player", "Each opponent"))
        self.assertNotEqual("exact", compile_card(changed).status)

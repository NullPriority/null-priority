"""Mirelurk Queen observes committed nonland Mill globally once per turn."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.counter_state import player_counter_snapshot
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.committed_nonland_mill import MILL_EVENT, committed_mill_draw_counter_effects
from quorune.rules.trigger_limits import TriggerLimitSpec
from scripts.build_test_database import build_fixture_database


QUEEN = "Mirelurk Queen"
COMMANDER = "Isamaru, Hound of Konda"


class MirelurkQueenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "state-qualified-zone-cards.json": {"Thought Scour"},
        }
        files = [ROOT / "tests/fixtures/mirelurk-queen-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "mirelurk-queen.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(QUEEN, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_queen_uses_committed_foreign_mill_and_ignores_the_second_same_turn_mill(self):
        game = self.session(9343447)
        queen = self.add(game.engine, QUEEN, zone="hand", ref="mirelurk-original")
        spells = [self.add(game.engine, "Thought Scour", seat="B", zone="hand", ref=f"mirelurk-mill-spell-{index}")
                  for index in range(2)]
        milled = [self.add(game.engine, "Grizzly Bears", seat="D", zone="library", ref=f"mirelurk-milled-{index}")
                  for index in range(4)]
        self.assert_closed(game, queen)
        self.prepare(game, mana={"C": 6, "U": 2, "B": 2})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.cast_for(game, "A", queen)
        self.resolve_top(game)
        self.target(game, "A", ["C"])
        self.settle(game)
        self.assertEqual(2, player_counter_snapshot(game.state.players["C"]).get("rad"))
        turn = game.state.turn_sequence
        hand = len(game.state.players["A"].zones["hand"])
        for index, spell in enumerate(spells):
            self.cast_for(game, "B", spell, ["D"])
            self.resolve_top(game)
            self.assertEqual(1 if index == 0 else 0, self.trigger_count(game, queen))
            game = self.replay(game, load=True)
            self.settle(game)
            self.assertEqual(turn, game.state.turn_sequence)
            self.assertEqual(1, game.state.cards[queen.object_id].counters.get("+1/+1"))
            self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in milled))
        self.replay(game, load=True)

    def test_queen_needs_the_exact_committed_mill_and_once_per_turn_shape(self):
        import _quorune_rules_native as native

        card = self.db.lookup(QUEEN, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == MILL_EVENT)
        self.assertEqual((committed_mill_draw_counter_effects(), TriggerLimitSpec().to_dict()),
                         (trigger.effects, trigger.trigger_limit))
        self.assertIsNone(trigger.target_schema)
        compiler = native.OutcomeTemplates

        class WithdrawMillDraw:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def committed_nonland_mill_draw_counter_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawMillDraw()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

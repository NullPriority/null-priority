"""Final Act resolves ordinary stack modes and all opposing player counter kinds."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.counter_removal import ALL_OPPONENT_COUNTERS_CAPABILITY
from quorune.counter_state import player_counter_snapshot
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FinalActPlayerCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "final-act-player-counters.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/final-act-player-counters-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Final Act modes", [DeckEntry(commander, 1, "commander"),
                                                      DeckEntry("Plains", 30)], [commander])

    def test_five_modes_require_the_native_counter_leaf_under_each_supported_profile(self):
        from _quorune_rules_native import DestructionCompiler

        record = self.db.lookup("Final Act", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = ir.faces[0].nodes
                self.assertEqual((1, 5), (spell.target_schema["min_modes"], spell.target_schema["max_modes"]))
                self.assertIn(ALL_OPPONENT_COUNTERS_CAPABILITY, spell.capability_dependencies)
                with patch("_quorune_rules_native.DestructionCompiler", wraps=DestructionCompiler) as native:
                    native.is_all_opponents_lose_counters.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_cast_all_five_modes_moves_three_permanent_types_and_only_opponents_lose_counters(self):
        game = self.session(62948200)
        spell = self.add(game.engine, "Final Act", zone="hand", ref="final-act-spell")
        body = self.add(game.engine, "Grizzly Bears", seat="B", ref="final-act-creature")
        walker = self.add(game.engine, "Basri Ket", seat="C", ref="final-act-planeswalker")
        battle = self.add(game.engine, "Invasion of Zendikar", seat="D", ref="final-act-battle")
        grave = self.add(game.engine, "Plains", zone="graveyard", ref="final-act-grave-land")
        walker.counters["loyalty"] = 3
        walker.annotations["loyalty_initialized"] = True
        battle.counters["defense"] = 3
        battle.battle_protector = "C"
        game.state.players["A"].energy = 1
        game.state.players["B"].poison = 3
        game.state.players["B"].counters["experience"] = 2
        game.state.players["C"].energy = 4
        game.state.players["D"].counters["rad"] = 1
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 4, "B": 2})
        self.checkpoint(game)

        action = self.action(game, "A", spell)
        command = {"action_id": action["id"], "pay": "auto", "targets": []}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "modes": ["mode_5", "mode_5"]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {**command, "modes": [f"mode_{index}" for index in range(1, 6)]})
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        for card in (body, walker, battle, grave):
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual({"energy": 1}, player_counter_snapshot(game.state.players["A"]))
        self.assertTrue(all(player_counter_snapshot(game.state.players[seat]) == {} for seat in "BCD"))
        self.replay(game, load=True)

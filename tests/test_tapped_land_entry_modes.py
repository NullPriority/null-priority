"""Commit both Tiller Engine modes through real tapped land entries."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.entry_permanent_results import TAPPED_LAND_ENTRY_MODAL_CAPABILITY
from scripts.build_test_database import build_fixture_database


class TappedLandEntryModeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "tapped-land-entry-modes.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/tapped-land-entry-modes-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Tapped land modes", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_exact_tapped_land_entry_modal_text_and_native_owner(self):
        record = self.db.lookup("Tiller Engine", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertIn(TAPPED_LAND_ENTRY_MODAL_CAPABILITY, node.capability_dependencies)
                wrong = replace(record, oracle_text=record.oracle_text.replace("nonland permanent", "permanent"))
                self.assertNotEqual("exact", compile_oracle_card(wrong, **options).status)
                with patch("quorune.native_rules.native.native_tapped_land_entry_modal_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_played_land_can_untap_itself_or_tap_only_an_opponents_nonland_permanent(self):
        for mode in ("mode_1", "mode_2"):
            with self.subTest(mode=mode):
                game = self.session(62945100 + int(mode[-1]))
                engine = self.add(game.engine, "Tiller Engine", ref="tiller-mode-source")
                orb = self.add(game.engine, "Orb of Dreams", seat="C", ref="tiller-mode-orb")
                land = self.add(game.engine, "Plains", zone="hand", ref="tiller-mode-entrant")
                wrong_land = self.add(game.engine, "Forest", seat="B", ref="tiller-mode-opponent-land")
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="tiller-mode-opponent-creature")
                for card in (engine, orb):
                    self.assert_closed(game, card)
                self.prepare(game, mana=0)
                game.state.players["A"].land_plays_remaining = 1
                self.checkpoint(game)

                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(row for row in actions
                              if row["id"].startswith("play-land:") and row.get("card") == land.ref)
                result = game.act("pilot:A", {"action_id": action["id"]})
                self.assertTrue(result.ok, result.summary)
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.until(game, lambda state: state.state.pending_decision is not None
                           and state.state.pending_decision.kind == "semantic.target")

                def tap_mode(ref):
                    return {"action_id": "choose", "modes": ["mode_2"], "targets": [ref]}

                before = authoritative_state_hash(game.state)
                for seat, command in (("D", tap_mode(target.ref)), ("A", tap_mode(wrong_land.ref)),
                                      ("A", tap_mode(engine.ref))):
                    self.assertFalse(game.act("pilot:" + seat, command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                command = ({"action_id": "choose", "modes": ["mode_1"], "targets": []}
                           if mode == "mode_1" else tap_mode(target.ref))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(mode == "mode_2", game.state.cards[land.object_id].tapped)
                self.assertEqual(mode == "mode_2", game.state.cards[target.object_id].tapped)
                self.assertFalse(game.state.cards[wrong_land.object_id].tapped)
                self.replay(game, load=True)

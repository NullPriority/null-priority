import json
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
from quorune.rules.chosen_opponent_hand_surplus import CAPABILITY
from scripts.build_test_database import build_fixture_database


class EntryChosenOpponentHandSurplusTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "entry-chosen-opponent-hand-surplus.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/entry-chosen-opponent-hand-surplus-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Choose an opponent for a hand comparison", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_untargeted_entry_requires_the_exact_native_choice(self):
        record = self.db.lookup("Sandstone Oracle", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "permanent.enter.self")
                self.assertIn(CAPABILITY, trigger.capability_dependencies)
                self.assertIsNone(trigger.target_schema)
                with patch("quorune.native_rules.native.is_entry_chosen_opponent_hand_surplus_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_entry_chooses_any_active_opponent_and_draws_only_the_selected_surplus(self):
        for opponent in ("B", "C"):
            with self.subTest(opponent=opponent):
                game = self.session(33990011 + ord(opponent))
                source = self.add(game.engine, "Sandstone Oracle", zone="hand")
                for seat in "AB":
                    player = game.state.players[seat]
                    opening = [identity for identity in player.zones["hand"] if identity != source.object_id]
                    for identity in opening[2:]:
                        player.zones["hand"].remove(identity)
                        player.zones["library"].append(identity)
                        game.state.cards[identity].zone = "library"
                private = game.state.cards[game.state.players["C"].zones["hand"][0]]
                self.prepare(game, mana={"C": 7})
                self.assert_closed(game, source)
                self.checkpoint(game)
                self.cast(game, "A", source)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                trigger, = (item for item in game.state.stack if item.source_object_id == source.object_id)
                self.assertFalse(trigger.targets)
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))

                before = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
                self.assertEqual(before["A"], before["B"])
                self.assertGreater(before["C"], before["A"])
                stable = authoritative_state_hash(game.state)
                for principal, invalid in (("pilot:C", opponent), ("pilot:A", "A")):
                    self.assertFalse(game.act(principal, {"action_id": "choose", "choice": invalid}).ok)
                    self.assertEqual(stable, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                accepted = game.act("pilot:A", {"action_id": "choose", "choice": opponent})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(max(0, before[opponent] - before["A"]) + before["A"],
                                 len(game.state.players["A"].zones["hand"]))
                self.assertEqual(tuple(before[seat] for seat in "BCD"),
                                 tuple(len(game.state.players[seat].zones["hand"]) for seat in "BCD"))
                self.replay(game, load=True)

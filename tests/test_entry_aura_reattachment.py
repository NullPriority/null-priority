"""An Aura may move to the original entrant without targeting it."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.attachment_actions import ENTRY_AURA_REATTACHMENT_CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class EntryAuraReattachmentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "entry-aura-reattachment.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/entry-aura-reattachment-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Entry Aura", [DeckEntry(commander, 1, "commander"),
                                               DeckEntry("Plains", 30)], [commander])

    def test_native_exact_untargeted_creature_entry_attachment(self):
        record = self.db.lookup("Shielded by Faith", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = [node for node in ir.faces[0].nodes if node.kind == "triggered_ability"]
                self.assertIn(ENTRY_AURA_REATTACHMENT_CAPABILITY, trigger.capability_dependencies)
                self.assertIsNone(trigger.target_schema)
                mutant = replace(record, oracle_text=record.oracle_text.replace("a creature enters", "a land enters"))
                self.assertNotEqual("exact", compile_oracle_card(mutant, **options).status)
                with patch("quorune.native_rules.native.native_entry_aura_reattachment_body", return_value=None):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_opponent_hexproof_entrant_allows_the_controller_to_move_or_keep_the_aura(self):
        for choice in ("apply", "decline"):
            with self.subTest(choice=choice):
                game = self.session(62945600 + int(choice == "apply"))
                aura = self.add(game.engine, "Shielded by Faith", ref="entry-aura-source")
                original = self.add(game.engine, "Grizzly Bears", ref="entry-aura-original")
                entrant = self.add(game.engine, "Gladecover Scout", seat="B", zone="hand", ref="entry-aura-entrant")
                attach_objects(game.state.cards, aura, original, players=game.state.players,
                               source_timestamp=game.engine._next_zone_timestamp())
                self.assert_closed(game, aura)
                self.prepare(game, active="B", mana=0)
                game.state.players["B"].mana_pool["G"] = 1
                self.checkpoint(game)

                self.cast(game, "B", entrant)
                self.resolve_top(game)
                pending = self.resolve(game)
                self.assertIsNotNone(pending)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                self.assertEqual("offer_optional_effect", pending.continuation["effect"]["op"])
                self.assertEqual(original.object_id, game.state.cards[aura.object_id].attached_to)

                command = {"action_id": "choose", "choice": choice}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                enchanted = entrant if choice == "apply" else original
                other = original if choice == "apply" else entrant
                self.assertEqual(enchanted.object_id, game.state.cards[aura.object_id].attached_to)
                self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[enchanted.object_id]))
                self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[other.object_id]))
                self.assertIn("hexproof", game.engine._combat_keywords(game.state.cards[entrant.object_id]))
                self.replay(game, load=True)

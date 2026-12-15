import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class DestroyManifestDreadRecipientTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "destroy-manifest-dread-recipient.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/destroy-manifest-dread-recipient-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Target controller Manifest dread", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_ordinary_destroy_then_manifest_dread_uses_exact_target_controller(self):
        record = self.db.lookup("Unwanted Remake", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = ir.faces[0].nodes
                destroy, followup = spell.effects
                self.assertEqual("destroy", destroy["op"])
                self.assertEqual("dread", followup["mode"])
                self.assertEqual("target_controller_information", followup["player"]["kind"])
                with patch.object(native, "DestructionCompiler", wraps=native.DestructionCompiler) as owner:
                    owner.is_destroy_then_target_controller_manifest_dread.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_legal_target_controller_manifests_even_when_destruction_fails(self):
        for mode in ("destroyed", "indestructible", "illegal"):
            with self.subTest(mode=mode):
                game = self.session(38140010 + len(mode))
                spell = self.add(game.engine, "Unwanted Remake", zone="hand")
                target = self.add(game.engine, "Darksteel Myr" if mode == "indestructible" else "Grizzly Bears",
                                  seat="B", ref="remake-target")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                first = self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref="remake-manifest")
                second = self.add(game.engine, "Island", seat="B", zone="library", ref="remake-remainder")
                for card in (first, second):
                    card.known_to = []
                    card.revealed_to = []
                self.assert_closed(game, spell)
                self.prepare(game, mana={"W": 1})
                game.state.players["B"].mana_pool["U"] = 1
                self.checkpoint(game)
                self.cast(game, "A", spell, [target.ref])

                if mode == "illegal":
                    self.cast_for(game, "B", bounce, [target.ref])
                    self.resolve_top(game)
                    self.assertIsNone(self.resolve(game))
                    self.assertTrue(all(game.state.cards[c.object_id].zone == "library" for c in (first, second)))
                    self.replay(game, load=True)
                    continue

                choice = self.resolve(game)
                self.assertEqual(("semantic.choice", ["B"]), (choice.kind, choice.actors))
                self.assertEqual("graveyard" if mode == "destroyed" else "battlefield",
                                 game.state.cards[target.object_id].zone)
                for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(principal, full=True))
                    self.assertNotIn(first.ref, packet)
                    self.assertNotIn(second.ref, packet)
                command = {"action_id": "choose", "card": first.ref}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                accepted = game.act("pilot:B", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[first.object_id]
                self.assertEqual(("battlefield", "B", True), (card.zone, card.controller, card.face_down))
                self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
                self.replay(game, load=True)

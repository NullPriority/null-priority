from dataclasses import replace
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
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.noncast_entry_illusion_copy import CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Preston, the Vanisher"


class NoncastEntryIllusionCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "noncast-entry-illusion-copy.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/noncast-entry-illusion-copy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Uncast entry Illusion copy", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_illusion_entry_requires_the_exact_native_qualifier_and_exception(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "creature.enter")
                self.assertIn(CAPABILITY, trigger.capability_dependencies)
                self.assertIsNone(trigger.target_schema)
                altered = replace(record, oracle_text=record.oracle_text.replace("0/1 white Illusion", "0/2 white Illusion"))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
                with patch.object(native, "TokenCopyCompiler", wraps=native.TokenCopyCompiler) as owner:
                    owner.is_noncast_illusion_entry_copy_text.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_normal_cast_is_excluded_and_reanimated_entrant_keeps_its_bounced_copy_values(self):
        game = self.session(34040012)
        source = self.add(game.engine, CARD)
        cast = self.add(game.engine, "Grizzly Bears", zone="hand", ref="preston-cast-bear")
        entry = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="preston-uncast-bear")
        spell = self.add(game.engine, "Reanimate", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "G": 1, "B": 1})
        self.checkpoint(game)

        self.cast(game, "A", cast)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[cast.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))

        self.cast(game, "A", spell, [entry.ref])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[entry.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "B", bounce, [entry.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[entry.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual(("A", "Grizzly Bears"), (token.controller, game.engine.display_name(token.object_id)))
        types, subtypes, _ = game.engine._effective_type_parts(token)
        self.assertIn("creature", types)
        self.assertEqual({"illusion"}, set(subtypes))
        self.assertEqual({"W"}, set(game.engine._effective_card_data(token).get("colors", ())))
        self.assertEqual((0, 1), tuple(game.engine._numeric_stat(token.object_id, field)
                                       for field in ("power", "toughness")))
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

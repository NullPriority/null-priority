"""Public reveal, optional land and subtype, simultaneous moves and random bottom."""
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.library_battlefield_templates import library_battlefield_selection_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


TEXT = (
    "Reveal the top six cards of your library. You may put up to one land card from among them "
    "onto the battlefield tapped and up to one Elf card from among them into your hand. "
    "Put the rest on the bottom of your library in a random order."
)


class RevealedLandHandTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixture = root / "reveal.json"
        base = dict(cmc=3, color_identity=["G"], colors=["G"], keywords=[], layout="normal",
                    legalities={"commander": "legal"}, mana_cost="{2}{G}", released_at="2024-11-15")
        fixture.write_text(json.dumps({
            "schema_version": 1, "fixture_kind": "public_exact-list_card_data", "source": "Reveal role controls",
            "rulings": [], "cards": [
                dict(base, oracle_id="e4bfe005-7c4e-4178-ae41-a28eb2352ad1", name="Bounty of Skemfar",
                     type_line="Sorcery", oracle_text=TEXT),
                dict(base, oracle_id="00000000-0000-4000-8000-000000006747", name="Generic Reveal Elf",
                     type_line="Creature — Elf", oracle_text="", power="2", toughness="2"),
            ],
        }), encoding="utf-8")
        database = root / "reveal.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Public land and hand", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_split_reveal_rejects_changed_order_destination_and_unrecognized_type(self):
        self.assertIsNotNone(library_battlefield_selection_effect_template(TEXT))
        for other in (TEXT.replace("random", "chosen"), TEXT.replace("tapped", "untapped"),
                      TEXT.replace("Elf", "unknown"), TEXT.replace("and up to", "or up to")):
            self.assertIsNone(library_battlefield_selection_effect_template(other), other)

    def test_cast_public_land_and_elf_options_rollback_and_replay(self):
        for entry, take in ((1, 2), (1, 0), (0, 2), (0, 0)):
            with self.subTest(entry=entry, take=take):
                game = self.session(674701 + entry + take)
                spell = self.add(game.engine, "Bounty of Skemfar", zone="hand")
                names = ["Generic Bound Plains", "Generic Reveal Elf"] + ["Generic Bound Body"] * 5
                cards = [self.add(game.engine, name, zone="library", ref=f"split:A:{i}")
                         for i, name in enumerate(names)]
                for card in reversed(cards):
                    game.engine.move_card(card.object_id, "library", position="top", log=False)
                self.assert_closed(game, spell)
                self.prepare(game, mana={"G": 3})
                self.checkpoint(game)
                self.cast(game, "A", spell)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                for card in cards[:6]:
                    self.assertTrue(set("ABCD") <= set(game.state.cards[card.object_id].known_to))
                self.assertNotIn("B", game.state.cards[cards[6].object_id].known_to)
                before = authoritative_state_hash(game.state)
                for seat, bad in (("B", "1, hand 2"), ("A", "2, hand 1"), ("A", "1, hand 1"), ("A", "7, hand 2")):
                    result = game.act("pilot:" + seat, {"action_id": "choose", "choice": "Battlefield " + bad})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "choice": f"Battlefield {entry}, hand {take}"})
                self.assertTrue(result.ok, result.summary)
                library = game.state.players["A"].zones["library"]
                rest = {card.object_id for i, card in enumerate(cards[:6], 1) if i not in (entry, take)}
                self.assertEqual(rest, set(library[:len(rest)]))
                self.assertEqual(cards[6].object_id, library[-1])
                if entry:
                    land = game.state.cards[cards[0].object_id]
                    self.assertEqual("battlefield", land.zone)
                    self.assertTrue(land.tapped)
                if take:
                    self.assertEqual("hand", game.state.cards[cards[1].object_id].zone)
                self.replay(game, load=True)

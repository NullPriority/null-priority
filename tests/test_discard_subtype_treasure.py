from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class DiscardSubtypeTreasureTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "discard-subtype-treasure.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/vehicle-and-excluded-color-cards.json",
            ROOT / "tests/fixtures/discard-subtype-treasure-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Discard subtype Treasure", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_exact_controller_and_discarded_card_subtype_union(self):
        record = self.db.lookup("Mary Read and Anne Bonny", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (n for n in ir.faces[0].nodes if n.event == "card.discarded")
        self.assertEqual({"all": [
            {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
            {"field": "subtypes", "op": "contains_any", "value": ["island", "pirate", "vehicle"]},
        ]}, node.event_condition)
        for before, after in (("or Vehicle", "and Vehicle"), ("Island", "unknown subtype")):
            changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
            self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_actual_loot_creates_one_tapped_treasure_for_each_supported_subtype_only(self):
        for index, name in enumerate(("Island", "Mary Read and Anne Bonny", "Silent Submersible", "Forest")):
            with self.subTest(discard=name):
                game = self.session(336631 + index)
                source = self.add(game.engine, "Mary Read and Anne Bonny", ref="looter")
                card = self.add(game.engine, name, zone="hand", ref="discard-card")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
                activated = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(activated.ok, activated.summary)
                self.assertEqual(["A"], self.resolve(game).actors)
                choice = {"action_id": "choose", "cards": [card.ref]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", choice).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                chosen = game.act("pilot:A", choice)
                self.assertTrue(chosen.ok, chosen.summary)
                self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                tokens = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
                self.assertEqual(int(name != "Forest"), len(tokens))
                if tokens:
                    token, = tokens
                    self.assertEqual(("A", True, "Treasure Token"), (token.controller, token.tapped, token.printed_name))
                self.replay(game, load=True)

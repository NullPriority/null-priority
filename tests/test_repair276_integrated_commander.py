import unittest
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import patch

from quorune.commander_cast_counts import command_zone_tax, record_commander_cast
from quorune.deck import DeckDefinition, DeckEntry
from quorune.draft import CommanderBuild, DraftSession, Product
from quorune.model import GameState
from quorune.session import CommanderSession, SemanticRegistry
from quorune.variant_setup import Profile
from tests import test_impl248_20 as fixtures
from tests.test_draft import SEATS, boosters, finish


class PhysicalDraft(unittest.TestCase):
    def setUp(self):
        db = self.db = fixtures.DraftConstructionTests()
        db.setUp()
        db.pinned_reads = nullcontext
        db.cards["Wastes"] = replace(db.cards["Spell"], name="Wastes", oracle_id="wastes",
                                     type_line="Basic Land")
        db.by_oracle_id = lambda key: db.cards[key.title()]
        rounds = tuple(tuple(replace(pack, product=Product.COMMANDER_MASTERS, cards=tuple(
            replace(card, english_name="Lead") for card in pack.cards
        )) for pack in row) for row in boosters(Profile.COMMANDER, 2))
        self.draft = finish(DraftSession.open(Profile.COMMANDER, SEATS, rounds, seed=9))
        self.builds = tuple(CommanderBuild(actor, DeckDefinition(actor, [
            DeckEntry("Lead", 2), DeckEntry("Lead", board="commander"), DeckEntry("Wastes", 57),
        ], ["Lead", "Lead"]), basics=("wastes",) * 57) for actor in SEATS)

    def open_table(self):
        with patch("quorune.session._compile_session_rules", return_value=SemanticRegistry()):
            return CommanderSession.create_private_commander_draft(self.db, self.draft, self.builds)

    def test_repair276_integrated_commander_PhysicalDraft_opening(self):
        first = self.open_table().state
        again = self.open_table().state
        for actor in SEATS:
            zones = first.players[actor].zones
            self.assertEqual(len(zones["hand"]), 7)
            self.assertEqual([first.cards[key].ref for key in zones["hand"]],
                             [again.cards[key].ref for key in again.players[actor].zones["hand"]])
            self.assertTrue(all(not first.cards[key].known_to for key in zones["library"]))
            self.assertEqual([first.cards[key].ref for key in zones["command"]],
                             [actor + "01", actor + "03"])
        self.draft = replace(self.draft, history=(("pick", ()),) + self.draft.history)
        with self.assertRaises(ValueError):
            self.open_table()

    def test_tax(self):
        state = self.open_table().state
        a, b = state.players["A"].zones["command"]
        record_commander_cast(state, "A", state.cards[b])
        restored = GameState.from_dict(state.to_dict())
        self.assertEqual([command_zone_tax(restored, "A", restored.cards[key]) for key in (a, b)], [0, 2])
        restored.players["A"].commander_casts["lead"] = 1
        with self.assertRaises(ValueError):
            command_zone_tax(restored, "A", restored.cards[a])

    def test_repair276_integrated_commander_PhysicalDraft_pool(self):
        deck = self.builds[0].deck
        deck.entries.append(DeckEntry("Mate", board="companion"))
        with self.assertRaisesRegex(ValueError, "auxiliary"):
            self.draft.prepare_commander(self.db, self.builds)
        deck.entries.pop()
        name = "The Prismatic Piper"
        self.db.cards[name] = replace(self.db.cards["Lead"], name=name, oracle_id="added")
        deck.entries[1].name = name
        deck.commanders[1] = name
        self.builds = (replace(self.builds[0], additions=(name,)), *self.builds[1:])
        with self.assertRaisesRegex(ValueError, "sealed manifest"):
            self.open_table()

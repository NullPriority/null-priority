import unittest
from dataclasses import replace

from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import CommanderBuild, Product
from quorune.model import CardInstance
from quorune.rules.variant_setup import prepare_draft
from quorune.variant_setup import Profile
from tests import test_repair278_host as fixtures
from tests.test_draft import SEATS, finish


class Review(unittest.TestCase):
    def test_repair282_color_Review_physical(self):
        host = fixtures.Host()
        host.setUp()
        db = host.db
        name = "The Prismatic Piper"
        text = f"If {name} is your commander, choose a color before the game begins. {name} is the chosen color."
        record = db.cards[name] = replace(db.cards["Lead"], name=name, oracle_id="piper", oracle_text=text)
        rounds = tuple(tuple(replace(pack, product=Product.COMMANDER_MASTERS)
                             for pack in row) for row in host.rounds)
        draft = finish(prepare_draft(db, Profile.COMMANDER, SEATS, rounds, seed=9))

        def build(seat):
            choices = tuple(CommanderColorDeclaration(
                IdentitySnapshot.declare(record, f"commander:{seat}:{n}", c), c,
            ) for n, c in enumerate("UR", 1))
            return CommanderBuild(seat, DeckDefinition(seat, [
                DeckEntry("Wastes", 58), DeckEntry(name, 2, board="commander"),
            ], []), (name, name), ("wastes",) * 58, choices)

        builds = tuple(map(build, SEATS))
        reviews = draft.review_commander_colors(db, builds, sealed_rounds=rounds)
        self.assertEqual(reviews, draft.review_commander_colors(db, builds, sealed_rounds=rounds))
        self.assertEqual(len(reviews), 2 * len(SEATS))
        card = CardInstance("original", "A59", "piper", name, "A", "A", "command",
                            is_commander=True, commander_designation_id="commander:A:1",
                            initial_identity=IdentitySnapshot.capture(record))
        fact = reviews[0].reveal(card, record)
        twin = replace(card, object_id="other", ref="A60", commander_designation_id="commander:A:2")
        self.assertEqual(reviews[1].reveal(twin, record).color, "R")
        for zone in ("battlefield", "graveyard", "library", "exile"):
            card = replace(card, zone=zone)
            self.assertEqual(fact.linked_color(card, record, text.casefold()), "U")
        for wrong in (twin, replace(card, object_id="copy"), replace(card, is_token=True)):
            with self.assertRaises(ValueError):
                fact.linked_color(wrong, record, text.casefold())
        with self.assertRaises(ValueError):
            fact.linked_color(card, record, "another paragraph")
        with self.assertRaises(ValueError):
            reviews[0].reveal(card, record)
        with self.assertRaisesRegex(ValueError, "sealed manifest"):
            draft.review_commander_colors(db, builds, sealed_rounds=host.rounds)
        with self.assertRaisesRegex(ValueError, "Preview declarations"):
            draft.start_commander_review(db, builds)

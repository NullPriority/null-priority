import unittest
from dataclasses import replace

from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import CommanderBuild, Product
from quorune.model import CardInstance
from quorune.rules.variant_setup import prepare_draft
from quorune.variant_setup import Profile
from tests import test_repair278_host as fixtures
from fake_runtime_support import make_prismatic_piper_fixture_host
from tests.test_draft import SEATS, finish


class Review(unittest.TestCase):
    def test_repair282_color_Review_physical(self):
        piper = make_prismatic_piper_fixture_host(fixtures)
        host, db, name, text, record, rounds, draft, builds = (
            piper.host, piper.db, piper.name, piper.text, piper.record, piper.rounds, piper.draft, piper.builds
        )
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

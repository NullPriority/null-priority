import unittest
from dataclasses import replace

from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import CommanderBuild, Product
from quorune.rules.variant_setup import prepare_draft
from quorune.variant_setup import Profile
from tests import test_repair278_host as fixtures
from fake_runtime_support import make_prismatic_piper_fixture_host
from tests.test_draft import SEATS, finish


class Registration(unittest.TestCase):
    def test_repair283_registration_Registration_placement(self):
        piper = make_prismatic_piper_fixture_host(fixtures)
        db, name, text, record, rounds, draft, builds = (
            piper.db, piper.name, piper.text, piper.record, piper.rounds, piper.draft, piper.builds
        )
        def place():
            return draft.review_color_placements(db, builds, sealed_rounds=rounds)

        placements = place()
        self.assertEqual(placements, place())
        first, second = placements[:2]
        self.assertEqual([first.source, second.source], [("supplement", "0"), ("supplement", "1")])
        self.assertNotIn(name, repr(first))
        self.assertEqual((first.card.ref, second.card.ref), ("A59", "A60"))
        self.assertEqual((first.reveal.color, second.reveal.color), ("U", "R"))
        moved = replace(first.card, zone_change_counter=3, zone="command")
        self.assertEqual(first.reveal.linked_color(moved, record, text.casefold()), "U")
        with self.assertRaises(ValueError):
            first.reveal.review.reveal(moved, record)
        with self.assertRaises(ValueError):
            first.reveal.linked_color(second.card, record, text.casefold())
        builds = (*builds[:-1], replace(builds[-1], additions=(name,)))
        with self.assertRaisesRegex(ValueError, "drafted pool"):
            place()
        db.cards["Piper"] = record
        from quorune.rules.variant_setup import PhysicalCopy
        rounds = tuple(tuple(replace(pack, cards=tuple(
            PhysicalCopy(c.uid, "piper") for c in pack.cards
        )) for pack in row) for row in rounds)
        draft = finish(prepare_draft(db, Profile.COMMANDER, SEATS, rounds, seed=9))
        builds = tuple(replace(b, additions=(name,)) for b in builds)
        mixed = place()
        self.assertEqual(mixed[1].source, ("pick", draft.pools()[0][0].uid))
        with self.assertRaises(ValueError):
            second.reveal.linked_color(mixed[1].card, record, text.casefold())

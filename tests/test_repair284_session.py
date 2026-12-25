import unittest
from dataclasses import replace
from unittest.mock import patch, MagicMock

from quorune.draft import DraftSession, Instruction, Build
from quorune.session import CommanderSession
from quorune.rules.variant_setup import DraftProgram, prepare_draft
from tests.test_draft import boosters, submit
from tests.test_impl255_02 import DraftCatalog, REVEAL, manifest, run_draft
from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import CommanderBuild, Product
from quorune.rules.variant_setup import prepare_draft
from quorune.variant_setup import Profile
from tests import test_repair278_host as fixtures
from fake_runtime_support import make_prismatic_piper_fixture_host
from tests.test_draft import SEATS, finish



class Session(unittest.TestCase):
    def test_votes(self):
        profile = Profile.CONSPIRACY_DRAFT
        seats = ("1-1-0", "1-0-0", "C", "D")
        draft = DraftSession.open(profile, seats, boosters(profile, 2), seed=4,
            instructions=tuple((uid, Instruction.REVEAL_PICK_NUMBER) for uid in seats[:2]))
        pending = submit(draft, seats)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            pending.settle(tuple((seat, seats[:2]) for seat in seats[:2]))
        self.assertEqual(pending.settle().view(), pending.settle().view())

    def test_packet(self):
        from tests.test_impl255_02 import SEATS as players
        db = DraftCatalog()
        programs = (DraftProgram("note", REVEAL, Instruction.REVEAL_PICK_NUMBER),)
        rows = manifest("note")
        draft = run_draft(prepare_draft(db, Profile.CONSPIRACY_DRAFT, players, rows,
                                        seed=2, programs=programs))
        builds = tuple(Build(s, (), ("land",) * 40) for s in players)
        host = MagicMock()
        host.projector.packet.return_value = {}
        with patch.object(CommanderSession, "create_private_match", return_value=host) as opener:
            with self.assertRaises(ValueError):
                CommanderSession.create_private_conspiracy_draft(db, draft, builds,
                    sealed_rounds=rows, programs=())
            opener.assert_not_called()
            game = CommanderSession.create_private_conspiracy_draft(db, draft, builds,
                sealed_rounds=rows, programs=programs)
        with patch("quorune.session.characteristic_read_frame"):
            for full in (True, False):
                self.assertEqual(CommanderSession.packet(game, "pilot:A", full=full),
                                 {"draft_notes": draft.notes})
        self.assertEqual(host.projector.packet.return_value, {})

    def test_repair284_session_Session_placement(self):
        piper = make_prismatic_piper_fixture_host(fixtures)
        db, text, record, rounds, draft, builds = (
            piper.db, piper.text, piper.record, piper.rounds, piper.draft, piper.builds
        )
        def place():
            return draft.review_color_placements(db, builds, sealed_rounds=rounds)

        placements = place()
        self.assertEqual(placements, place())
        with self.assertRaisesRegex(ValueError, "sealed manifest"):
            CommanderSession.create_private_commander_draft(db, draft, builds)
        rounds = tuple(tuple(replace(pack, uid="other-" + pack.uid) for pack in row)
                       for row in rounds)
        draft = finish(prepare_draft(db, Profile.COMMANDER, SEATS, rounds, seed=9))
        other = place()[0]
        self.assertEqual(other.source, placements[0].source)
        with self.assertRaises(ValueError):
            placements[0].reveal.linked_color(other.card, record, text.casefold())

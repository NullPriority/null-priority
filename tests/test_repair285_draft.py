import unittest
from unittest.mock import MagicMock
from dataclasses import replace

from quorune.session import CommanderSession
from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import CommanderBuild, Product
from quorune.rules.variant_setup import prepare_draft
from quorune.variant_setup import Profile
from tests import test_repair278_host as fixtures
from tests.test_draft import SEATS, finish



class DraftReplay(unittest.TestCase):
    def test_planar_save(self):
        from quorune.session import GameRuleError
        host = MagicMock()
        host.state._scheme_registration = None
        for table, profile in ((None, "Planechase"), (object(), "ordinary")):
            host.state.planar_table = table
            host.state.config.format_name = profile
            with self.assertRaisesRegex(GameRuleError, "planar"):
                CommanderSession.save(host, None)

    def test_private_sources(self):
        from quorune.draft import DraftPreparation, Note
        from quorune.conspiracies import ConspiracyTable
        from tests.test_conspiracies import _prepare, SEATS
        placement, choice = _prepare()
        plan = DraftPreparation(placement, tuple(("Island",) * 40 for _ in SEATS),
                                (Note(SEATS[0], "Island", 1),))
        with self.assertRaisesRegex(ValueError, "bindings"):
            ConspiracyTable(plan)
        table = ConspiracyTable(replace(plan, note_sources=("private-source",)), (choice,))
        self.assertNotIn("private-source", str(table.view()))

    def test_repair285_draft_DraftReplay_journal(self):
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

        encoded = draft.checkpoint_colors(db, builds, sealed_rounds=rounds)
        restored = draft.restore_colors(encoded, db, builds, sealed_rounds=rounds)
        self.assertEqual(tuple(p.reveal.color for p in restored), ("U", "R") * len(SEATS))
        for bad in (encoded[:-1], bytearray(encoded), encoded.replace(b'"U"', b'"G"')):
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                draft.restore_colors(bad, db, builds, sealed_rounds=rounds)
        with self.assertRaises(ValueError):
            restored[0].reveal.linked_color(restored[1].card, record, text.casefold())

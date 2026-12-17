import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from quorune.deck import MatchBoards, MatchSetup
from quorune.draft import Build, Instruction
from quorune.rules.variant_setup import DraftProgram, prepare_draft
from quorune.session import CommanderSession
from quorune.variant_setup import Profile
from tests import test_impl255_02 as sealed
from tests import test_repair286_draft as fixtures


class Identity(unittest.TestCase):
    def setUp(self):
        db = sealed.DraftCatalog()
        db.by_oracle_id = fixtures.Registration.power_play(db.by_oracle_id)
        rows = sealed.manifest("note", "secret")
        programs = (DraftProgram("note", sealed.REVEAL, Instruction.REVEAL_PICK_NUMBER),)
        draft = sealed.run_draft(prepare_draft(
            db, Profile.CONSPIRACY_DRAFT, sealed.SEATS, rows, seed=2, programs=programs,
        ))
        builds = tuple(Build(s, (), ("land",) * 40) for s in sealed.SEATS)
        self.opts = dict(sealed_rounds=rows, programs=programs)
        self.args = db, draft, builds
        with patch.object(CommanderSession, "create_private_match") as opener:
            self.host = CommanderSession.create_private_conspiracy_draft(*self.args, **self.opts)
            self.groups = opener.call_args.args[1]
            self.host.match_setup = self.setup_for(None)

    def setup_for(self, pick):
        boards = []
        for (_,), (pool, mains) in self.groups.items():
            if pick in pool.cards:
                mains = ((pool.cards.index(pick), *range(1, 40)),)
            boards.append(MatchBoards(pool, mains, MatchBoards.reserve_slots(pool, mains)))
        return MatchSetup(tuple(self.groups), tuple(boards))

    def test_repair287_identity_Identity_note(self):
        host = self.host
        card = SimpleNamespace(owner="east", printed_name="Signal", ref="east01", object_id="x")
        host.state.cards = {"x": card}
        self.assertIsNone(CommanderSession.draft_note_for(host, "x"))
        host.match_setup = self.setup_for("Signal")
        self.assertEqual(CommanderSession.draft_note_for(host, "x"), self.args[1].notes[0])
        card.printed_name = "Bird"
        with self.assertRaises(ValueError):
            CommanderSession.draft_note_for(host, "x")

    def test_rematch(self):
        setup = self.host.match_setup
        choices = dict.fromkeys(sealed.SEATS, ())
        board = setup.boards[1]
        choices["south"] = (board.sides[0].index(board.pool.cards.index("Power Play")),)
        resolve = self.host._draft_registration.rematch
        self.assertEqual(resolve(setup, choices, 17).first, "south")
        choices["south"] = ()
        self.assertFalse(any(z.placed for z in resolve(setup, choices, 17).command))
        choices["south"] = (-1,)
        with self.assertRaises(ValueError):
            resolve(setup, choices, 17)

    def test_repair287_identity_Identity_replay(self):
        checkpoint = CommanderSession.private_draft_checkpoint(self.host)
        with patch.object(CommanderSession, "create_private_match") as opener:
            with self.assertRaises(ValueError):
                CommanderSession.create_private_conspiracy_draft(
                    *self.args, **self.opts, checkpoint=checkpoint[:-1])
            opener.assert_not_called()
            again = CommanderSession.create_private_conspiracy_draft(
                *self.args, **self.opts, checkpoint=checkpoint)
            self.assertEqual(again._draft_registration, self.host._draft_registration)

    def test_repair287_identity_Identity_colors(self):
        from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
        from quorune.designated_construction import IdentitySnapshot
        from quorune.draft import CommanderBuild, Product
        from quorune.session import SemanticRegistry
        from tests.test_draft import SEATS, finish

        from tests.test_repair278_host import Host
        host = Host()
        host.setUp()
        db = host.db
        name = "The Prismatic Piper"
        text = f"If {name} is your commander, choose a color before the game begins. {name} is the chosen color."
        record = db.cards[name] = replace(db.cards["Lead"], name=name, oracle_id="piper", oracle_text=text)
        db.by_oracle_id = lambda key: next(c for c in db.cards.values() if c.oracle_id == key)
        rows = tuple(tuple(replace(pack, product=Product.COMMANDER_MASTERS)
                           for pack in row) for row in host.rounds)
        draft = finish(prepare_draft(db, Profile.COMMANDER, SEATS, rows, seed=9))

        def build(s):
            choices = tuple(CommanderColorDeclaration(
                IdentitySnapshot.declare(record, f"commander:{s}:{n}", c), c,
            ) for n, c in enumerate("UR", 1))
            return CommanderBuild(s, DeckDefinition(s, [
                DeckEntry(name, 2, board="commander"), DeckEntry("Wastes", 58),
            ], []), (name, name), ("wastes",) * 58, choices)

        builds = tuple(map(build, SEATS))
        data = draft.checkpoint_colors(db, builds, sealed_rounds=rows)
        with patch("quorune.session._compile_session_rules", return_value=SemanticRegistry()):
            game = CommanderSession.create_private_commander_draft(
                db, draft, builds, sealed_rounds=rows, color_checkpoint=data,
            )
            self.assertEqual(game.private_draft_checkpoint(), data)
            builds[0].deck.entries[1:] = [DeckEntry("Wastes", 29), DeckEntry("Wastes", 29)]
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                CommanderSession.create_private_commander_draft(
                    db, draft, builds, sealed_rounds=rows, color_checkpoint=data,
                )

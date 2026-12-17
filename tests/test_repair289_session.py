import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import CommanderBuild, Product
from quorune.rules.variant_setup import prepare_draft
from quorune.session import CommanderSession, SemanticRegistry
from quorune.variant_setup import Profile
from tests import test_repair278_host as fixtures
from tests.test_draft import SEATS, finish
from tests import test_repair287_identity as draft_fixture


class Registration(unittest.TestCase):
    def test_missing_or_substituted_choice(self):
        host = fixtures.Host()
        host.setUp()
        db = host.db
        name = "The Prismatic Piper"
        text = f"If {name} is your commander, choose a color before the game begins. {name} is the chosen color."
        record = db.cards[name] = replace(db.cards["Lead"], name=name, oracle_id="piper", oracle_text=text)
        db.by_oracle_id = lambda key: next(c for c in db.cards.values() if c.oracle_id == key)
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
        data = draft.checkpoint_colors(db, builds, sealed_rounds=rounds)

        def start(blob):
            with patch("quorune.session._compile_session_rules", return_value=SemanticRegistry()):
                return CommanderSession.create_private_commander_draft(
                    db, draft, builds, sealed_rounds=rounds, color_checkpoint=blob,
                )
        game = start(data)
        first = SEATS[0]
        state = game.state
        with state.rollback_snapshot() as original:
            opening = original._draft_colors
            a = opening[0]
            state.cards[a.object_id].zone = "exile"
            self.assertEqual(game.engine._commander_identity(first), {"U", "R"})
            declaration = CommanderColorDeclaration(
                IdentitySnapshot.declare(record, a.review.declaration.binding.designation, "G"), "G",
            )
            forged = replace(a, review=replace(a.review, declaration=declaration), color="G")
            for changed in ((), opening[1:], (forged, *opening[1:])):
                state._draft_colors = changed
                with self.assertRaises(ValueError):
                    game.engine._commander_identity(first)
                with self.assertRaises(ValueError):
                    game.draft_color_for(a.object_id)
            state._draft_colors = opening
            self.assertEqual(game.draft_color_for(a.object_id), "U")

    def test_original_pool(self):
        f = draft_fixture.Identity()
        f.setUp()
        setup = f.host.match_setup
        choices = {seat: () for seat, in setup.roster}
        registration = f.host._draft_registration
        registration.rematch(setup, choices, 2)
        board = setup.boards[0]
        pool = replace(board.pool, cards=("Changed", *board.pool.cards[1:]))
        altered = replace(setup, boards=(replace(board, pool=pool), *setup.boards[1:]))
        with self.assertRaisesRegex(ValueError, "registration"):
            registration.rematch(altered, choices, 2)

    def test_rematch_defaults(self):
        from quorune.model import GameConfig
        from quorune.session import DeckLoader

        f = draft_fixture.Identity()
        f.setUp()
        db = f.args[0]
        previous = object.__new__(CommanderSession)
        previous.card_db = db
        previous.match_setup = f.host.match_setup
        previous._draft_registration = f.host._draft_registration
        config = GameConfig(format_name="ordinary", starting_life=20)
        from types import SimpleNamespace
        previous.engine = SimpleNamespace(state=SimpleNamespace(config=config, game_over=True))
        with patch.object(DeckLoader, "prepare_match", return_value=previous.match_setup):
            for bad in (replace(config, starting_life=40), replace(config, opening_hand_size=8)):
                with self.assertRaisesRegex(ValueError, "20 life"):
                    CommanderSession.create_private_match(
                        db, f.groups, previous=previous, config=bad,
                        conspiracy_draft={seat: () for seat, in previous.match_setup.roster},
                    )

    def test_private_history(self):
        import json

        f = draft_fixture.Identity()
        f.setUp()
        checkpoint = CommanderSession.private_draft_checkpoint(f.host)
        version, _, _, history, *_ = json.loads(checkpoint)
        self.assertEqual(version, "draft-conspiracy-v2")
        self.assertEqual([event[0] for event in history], [event[0] for event in f.args[1].history])
        self.assertIn("pick", {event[0] for event in history})
        self.assertIn("settle", {event[0] for event in history})
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            CommanderSession.create_private_conspiracy_draft(
                *f.args, **f.opts, checkpoint=checkpoint.replace(b'"settle"', b'"trade"', 1))

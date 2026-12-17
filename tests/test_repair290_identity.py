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


class Registration(unittest.TestCase):
    def setUp(self):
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
        self.game = game
        self.inputs = db, draft, builds
        self.rounds = rounds

    def resume(self, data, original=None):
        from hashlib import sha256
        with patch("quorune.session._compile_session_rules", return_value=SemanticRegistry()):
            return CommanderSession.resume_private_commander_draft(
                *self.inputs, sealed_rounds=self.rounds, progress=data,
                expected_sha256=sha256(original or data).hexdigest(),
            )

    def test_progress(self):
        game = self.game
        opening = game.private_commander_progress()
        self.assertEqual(opening, self.resume(opening).private_commander_progress())
        principal = game.pending_principals()[0]
        result = game.act(principal, {"a": "keep"})
        self.assertTrue(result.ok, result.summary)
        data = game.private_commander_progress()
        restored = self.resume(data)
        self.assertEqual(data, restored.private_commander_progress())
        self.assertEqual(restored.engine._commander_identity(SEATS[0]), {"U", "R"})
        self.assertEqual(restored.pending_principals(), game.pending_principals())
        with self.assertRaises(ValueError):
            self.resume(opening, data)
        import json
        bad = json.loads(data)
        bad[2][0]["after_state_hash"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "diverged"):
            self.resume(json.dumps(bad).encode())

    def test_repair290_identity_Registration_round(self):
        game = self.game
        first, = game.pending_principals()
        self.assertTrue(game.act(first, {"a": "mulligan"}).ok)
        self.assertFalse(game.act(first, {"a": "keep"}).ok)
        restored = self.resume(game.private_commander_progress())
        for seat in restored.state.turn_order[1:]:
            self.assertFalse(any(p.mulligans_taken for p in restored.state.players.values()))
            self.assertTrue(restored.act("pilot:" + seat, {"a": "keep"}).ok)
        self.assertEqual(restored.pending_principals(), [first])
        self.assertEqual(restored.state.players[restored.state.turn_order[0]].mulligans_taken, 1)
        again = self.resume(restored.private_commander_progress())
        self.assertEqual(again.pending_principals(), [first])

    def test_layer(self):
        game = self.game
        reveal = game.state._draft_colors[0]
        card = game.state.cards[reveal.object_id]
        for zone in ("command", "exile"):
            card.zone = zone
            card.zone_change_counter += 1
            self.assertEqual(set(game.engine._effective_card_data(card)["colors"]), {"U"})

    def test_omission(self):
        game = self.game
        game.state._draft_colors = game.state._registered_reveals = ()
        with self.assertRaises(ValueError):
            game.private_commander_progress()
        with self.assertRaises(ValueError):
            game.packet(game.pending_principals()[0], full=True)


class Placement(unittest.TestCase):
    def test_repair290_identity_Placement_starter(self):
        from tests.test_repair287_setup import Setup
        from quorune.commander import initial_review_state

        f = Setup()
        f.setUp()
        f.db.cards["Power Play"] = replace(f.db.cards["Lead"], name="Power Play",
                                            oracle_id="power", type_line="Conspiracy")
        f.plain.entries.append(DeckEntry("Power Play", board="sideboard"))

        def open_game(a, b):
            return initial_review_state(f.db, f.decks, config=f.config, first_player="A",
                                        conspiracy_draft={"A": a, "B": b})

        self.assertEqual(open_game((), ()).turn_order[0], "A")
        game = open_game((), (0,))
        self.assertEqual(game.turn_order[0], "B")
        key, = game.players["B"].zones["command"]
        self.assertEqual(game.cards[key].owner, "B")
        self.assertFalse(game.players["A"].zones["command"])
        with self.assertRaisesRegex(ValueError, "Competing"):
            open_game((0,), (0,))
        with self.assertRaises(ValueError):
            open_game((), (0, 0))

    def test_repair290_identity_Placement_companion(self):
        from tests.test_activated_companion import ActivatedCompanionTests
        from quorune.rules.activated_companion import ROLE_FIELD

        class Fixture(ActivatedCompanionTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.temporary.cleanup)
        self.addCleanup(Fixture.db.close)
        host = Fixture()
        game = host.game(920211)
        role = game.state.players["A"].stats[ROLE_FIELD]
        companion = game.state.cards[role["object_id"]]
        self.assertEqual((companion.owner, companion.zone), ("A", "outside"))
        self.assertEqual(set(companion.revealed_to), set(game.state.players))
        with self.assertRaisesRegex(ValueError, "activated ability"):
            host.game(920212, invalid=True)

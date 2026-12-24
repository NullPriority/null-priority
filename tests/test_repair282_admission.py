import unittest
from tempfile import TemporaryDirectory

from quorune import CardDatabase, CommanderSession
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.runtime import GameActor
from quorune.schemes import SchemeText
from quorune.service import GameService
from quorune.variant_setup import Profile, Seat
from tests import test_repair275_integrated_opening as giant
from tests.common import DB_PATH, keep_all, pass_current
from tests.test_impl242_33 import schemes


class Consultation(unittest.IsolatedAsyncioTestCase):
    async def test_private_queue(self):
        fixture = giant.PrivateOpening()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        game = fixture.start()
        actor = GameActor(GameService(game))
        self.addAsyncCleanup(actor.close)

        def allow():
            return None

        def revoked():
            raise PermissionError("expired")

        before = game.state.to_dict()
        await actor.consult("pilot:B", "A", "Private keep?", admit=allow)
        with self.assertRaises(PermissionError):
            await actor.take_consultations("pilot:A", admit=revoked)
        with self.assertRaises(GameRuleError):
            await actor.consult("pilot:C", "A", "cross-team", admit=allow)
        with self.assertRaises(GameRuleError):
            await actor.take_consultations("spectator", admit=allow)
        self.assertEqual(await actor.take_consultations("pilot:D", admit=allow), ())
        self.assertEqual(await actor.take_consultations("pilot:A", admit=allow), (("B", "Private keep?"),))
        self.assertEqual(await actor.take_consultations("pilot:A", admit=allow), ())
        self.assertEqual(before, game.state.to_dict())
        self.assertFalse(game.commands)
        keep_all(game)


class PrivateGame(unittest.TestCase):
    def setUp(self):
        self.db = CardDatabase(DB_PATH)
        self.addCleanup(self.db.close)

    def open_game(self, profile, missing=False):
        decks = {s: DeckDefinition(s, [DeckEntry("Forest", 60)], []) for s in "ABC"}
        role = None if profile is Profile.RUMBLE else "B"
        seats = tuple(Seat(s, schemes(s) if role in (None, s) else ()) for s in decks)
        catalog = {c.uid: SchemeText(True, ()) for seat in seats for c in seat.supplement}
        if missing:
            catalog.popitem()
        return CommanderSession.create_private_archenemy(
            self.db, decks, seats, profile=profile, archenemy=role, seed=11, catalog=catalog,
        )

    def test_repair282_admission_PrivateGame_roles(self):
        for profile in (Profile.RUMBLE, Profile.ARCHENEMY):
            with self.assertRaises(ValueError):
                self.open_game(profile, missing=True)
            game = self.open_game(profile)
            view = game.packet("spectator", full=True)["schemes"]
            self.assertTrue(view["attack_multiple"])
            self.assertEqual(view["shared_turns"], profile is Profile.ARCHENEMY)
            self.assertEqual(view["villains"], tuple("ABC") if profile is Profile.RUMBLE else ("B",))
            self.assertEqual(view, self.open_game(profile).packet("pilot:A", full=True)["schemes"])
            self.assertNotIn("-scheme-", repr(view))
            with TemporaryDirectory() as directory:
                with self.assertRaisesRegex(GameRuleError, "scheme supplement"):
                    game.save(directory)

    def test_repair282_admission_PrivateGame_motion(self):
        game = self.open_game(Profile.RUMBLE)
        first = game.engine.schemes.plan.first
        keep_all(game)
        for _ in range(24):
            if game.engine.schemes.exposed:
                break
            pass_current(game)
        face, = game.engine.schemes.exposed
        self.assertEqual(face.controller, first)
        public = game.packet("spectator", full=True)["schemes"]
        for zone in public["command"]:
            active = zone["owner"] == first
            self.assertEqual(zone["deck_size"], 19 if active else 20)
            self.assertEqual(zone["sources"], (face.source,) if active else ())
        self.assertNotIn(face.uid, repr(public))

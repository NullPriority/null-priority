import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.errors import GameRuleError


class ExileLookupTests(unittest.TestCase):
    def test_hidden_names_do_not_create_public_ambiguity(self):
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        game = make_session(db, mishra, zimone, players=4, seed=40603, auto_pass_empty=False)
        keep_all(game)
        engine = game.engine
        public, hidden = (find_fixture_card(engine, seat, "Sol Ring") for seat in ("A", "C"))
        for card in (public, hidden):
            engine.move_card(card.object_id, "exile", log=False)
        hidden.face_down = True
        hidden.known_to = []
        hidden.revealed_to = ["B"]

        def lookup(seat, value):
            return engine._resolve_object(seat, value, zones={"exile"})

        for _ in range(2):
            self.assertIs(public, lookup("D", " sol RING "))
            self.assertIs(hidden, lookup("D", hidden.ref))
            with self.assertRaisesRegex(GameRuleError, "Ambiguous object"):
                lookup("B", "Sol Ring")
        hidden.revealed_to = []
        self.assertIs(public, lookup("B", "Sol Ring"))

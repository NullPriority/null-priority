from __future__ import annotations
import unittest


class SerumPowderTests(unittest.TestCase):
    def setUp(self):
        import os
        import tempfile
        from pathlib import Path

        from common import ROOT
        from quorune.carddb import CardDatabase
        from scripts.build_test_database import build_fixture_database

        self.scratch = self.enterContext(tempfile.TemporaryDirectory())
        pinned = os.environ.get("SERUM_POWDER_PINNED_DB")
        path = Path(self.scratch) / "serum.sqlite3"
        if not pinned:
            build_fixture_database([
                ROOT / "tests/fixtures/opening-hand-battlefield-cards.json",
                ROOT / "tests/fixtures/activation-result-views-cards.json",
            ], path)
        self.db = CardDatabase(pinned or path)
        self.addCleanup(self.db.close)

    def _session(self, cards_by_seat, *, size=2, seed=319, timing=None):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.model import GameConfig
        from quorune.session import CommanderSession

        decks = {
            seat: DeckDefinition(
                "Mulligan permission " + seat,
                [DeckEntry("Isamaru, Hound of Konda", 1, "commander")]
                + [DeckEntry(name, count) for name, count in cards_by_seat.get(seat, [("Plains", 10)])],
                ["Isamaru, Hound of Konda"],
            )
            for seat in "ABC"
        }
        return CommanderSession.create(
            self.db, decks, first_player="A", seed=seed,
            config=GameConfig(opening_hand_size=size, auto_pass_empty_priority=False,
                              realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=timing),
        )

    def _act(self, session, seat, action, **fields):
        result = session.act("pilot:" + seat, {"action_id": action, **fields})
        self.assertTrue(result.ok, result.summary)

    def _assert_replay(self, session):
        from pathlib import Path

        from quorune.record import replay_record
        from quorune.session import CommanderSession

        path = Path(self.scratch) / "record"
        session.save(path)
        packed = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}
        proof = replay_record(path, self.db)
        self.assertTrue(proof["ok"], proof)
        self.assertEqual(len(session.commands), proof["commands"])
        loaded = CommanderSession.load(self.db, path)
        self.assertEqual(session.state.pending_decision.to_dict(),
                         loaded.state.pending_decision.to_dict())
        self.assertEqual(packed, {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()})

    def test_free_then_last_paid_redraw_closes_both_permissions(self):
        from quorune.rules.mulligan_redraw import MULLIGAN_REDRAW_ACTION

        for timing in (1, None):
            with self.subTest(timing=timing):
                session = self._session({"A": [("Serum Powder", 8)]}, size=1, timing=timing)
                self._act(session, "A", "mulligan")
                self._act(session, "B", "keep")
                self.assertEqual(0, session.state.players["A"].mulligans_taken)
                self._act(session, "C", "keep")
                self.assertEqual(0, session.state.players["A"].mulligan_penalty)
                self.assertIn(MULLIGAN_REDRAW_ACTION, session.state.pending_decision.allowed_actions)
                self._act(session, "A", "mulligan")
                self.assertEqual(1, session.state.players["A"].mulligan_penalty)

                def bottom():
                    oid, = session.state.players["A"].zones["hand"]
                    self._act(session, "A", "bottom", card_ids=[session.state.cards[oid].ref])

                if timing is None:
                    bottom()
                    # Historical commands can reach another bottom request even
                    # when it asks for more cards than the hand contains.
                    self.assertEqual(["keep", "mulligan"],
                                     list(session.state.pending_decision.allowed_actions))
                    self._assert_replay(session)
                    self._act(session, "A", "mulligan")
                    self.assertEqual("mulligan.bottom", session.state.pending_decision.kind)
                    self.assertEqual(3, session.state.players["A"].mulligans_taken)
                    self.assertEqual(2, session.state.players["A"].mulligan_penalty)
                    self.assertEqual(1, len(session.state.players["A"].zones["hand"]))
                    self._assert_replay(session)
                    continue
                decision = session.state.pending_decision
                self.assertEqual(["keep"], list(decision.allowed_actions))
                self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
                before = decision.to_dict()
                for action in ("mulligan", MULLIGAN_REDRAW_ACTION):
                    self.assertFalse(session.act("pilot:A", {"action_id": action}).ok)
                    self.assertEqual(before, session.state.pending_decision.to_dict())
                    self.assertEqual(2, session.state.players["A"].mulligans_taken)
                self._act(session, "A", "keep")
                if timing:
                    bottom()
                self.assertTrue(session.state.started)
                self.assertEqual([], session.state.players["A"].zones["hand"])
                self._assert_replay(session)

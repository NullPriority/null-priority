"""Immediate-bottom timing must stop before an impossible bottom choice."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import load_assets
from quorune import CommanderSession, GameConfig
from quorune.record import authoritative_state_hash, replay_record


class LegacyLondonTests(unittest.TestCase):
    def test_immediate_bottom_stops_at_zero_and_replays(self):
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        for seats, free in (("AB", 0), ("ABC", 1)):
            with self.subTest(seats=seats):
                config = GameConfig(seed=800602, realistic_mulligan_guard=False,
                                    auto_pass_empty_priority=False, mulligan_bottom_on_keep_version=None)
                game = CommanderSession.create(
                    db, {s: zimone if s == "B" else mishra for s in seats},
                    first_player="A", seed=800602, config=config,
                )
                for number in range(1, 8 + free):
                    redraw = game.act("pilot:A", {"a": "mulligan"})
                    self.assertTrue(redraw.ok, redraw.summary)
                    if number == 1:
                        for seat in seats[1:]:
                            self.assertTrue(game.act("pilot:" + seat, {"a": "keep"}).ok)
                    penalty = number - free
                    if penalty:
                        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                        self.assertEqual(penalty, ctx["count"])
                        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                        refs = [card["id"] for card in ctx["hand"][:penalty]]
                        bottom = game.act("pilot:A", {"a": "bottom", "cs": refs})
                        self.assertTrue(bottom.ok, bottom.summary)
                    self.assertEqual(7 - penalty, len(game.state.players["A"].zones["hand"]))
                before = authoritative_state_hash(game.state)
                denied = game.act("pilot:A", {"a": "mulligan"})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertTrue(game.act("pilot:A", {"a": "keep"}).ok)
                self.assertTrue(game.state.started)
                with TemporaryDirectory() as tmp:
                    path = Path(tmp) / "legacy"
                    game.save(path)
                    self.assertTrue(replay_record(path, db, verify=True)["ok"])

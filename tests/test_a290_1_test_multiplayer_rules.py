from __future__ import annotations

import test_multiplayer_rules as fixture
import unittest


class MultiplayerRuleTests(unittest.TestCase):
    _fixture = fixture.MultiplayerRuleTests
    setUpClass = classmethod(_fixture.setUpClass.__func__)
    tearDownClass = classmethod(_fixture.tearDownClass.__func__)

    def test_multiplayer_redraw_limit_excludes_free_round(self):
        from quorune import CommanderSession, GameConfig
        from quorune.record import authoritative_state_hash

        for seats, penalties in (("AB", (1, 2)), ("ABC", (0, 1, 2))):
            with self.subTest(seats=seats):
                config = GameConfig(
                    opening_hand_size=2, mulligan_bottom_on_keep_version=1,
                    realistic_mulligan_guard=False, auto_pass_empty_priority=False,
                )
                decks = {s: self.mishra if s != "B" else self.zimone for s in seats}
                session = CommanderSession.create(self.db, decks, first_player="A", seed=8006, config=config)
                for index, penalty in enumerate(penalties):
                    decision = session.packet("pilot:A", full=True)["decision"]
                    self.assertEqual(penalty, decision["ctx"]["if_mulligan"]["bottom"])
                    self.assertTrue(session.act("pilot:A", {"a": "mulligan"}).ok)
                    if not index:
                        for seat in seats[1:]:
                            self.assertTrue(session.act("pilot:" + seat, {"a": "keep"}).ok)
                    player = session.state.players["A"]
                    self.assertEqual((index + 1, penalty), (player.mulligans_taken, player.mulligan_penalty))
                    self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
                self.assertEqual(["keep"], session.state.pending_decision.allowed_actions)
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", {"a": "mulligan"}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertTrue(session.act("pilot:A", {"a": "keep"}).ok)
                self.assertEqual(2, session.packet("pilot:A", full=True)["decision"]["ctx"]["count"])

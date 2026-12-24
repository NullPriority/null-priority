from contextlib import nullcontext
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.session import CommanderSession
from quorune.variant_setup import Profile
from tests.test_subgame_transfer import _parent, _start, _end, _finish
from tests.test_repair274_frame import resolving


class PrivateFrameTests(TestCase):
    def test_suspension(self):
        parent = _parent()
        engine = SimpleNamespace(state=parent.state, transaction=nullcontext)
        session = CommanderSession(None, engine, SimpleNamespace())
        status = session.record_status

        def play(frame):
            for action in (session.pause, session.resume, lambda: session.abort("x"),
                           session.next_task, session.pending_principals,
                           lambda: session.packet("pilot:A"), lambda: session.rules(["A0"]),
                           lambda: session.drop_projection_cursor("pilot:A")):
                with self.assertRaises(GameRuleError):
                    action()
            self.assertEqual(status, session.record_status)
            frame.opening.state.game_over = True
            frame.opening.state.winner = "B"
            return frame.opening

        session._resolve_subgame(parent.setup, stack_id="saved", seed=84, play=play,
                                 finish=_finish, release=lambda _: None)
        self.assertFalse(session._subgame_active)
        self.assertFalse(session.state.stack)

    def test_restart_manifest(self):
        for profile in (Profile.PLANECHASE, Profile.VANGUARD, Profile.COMMANDER):
            frame = _start(_parent(profile))
            new = frame.restart(resolving(frame), stack_id="saved", revision=0, seed=19)
            self.assertEqual(new.opening.state.turn_order[0], "B")
            self.assertEqual(set(new.opening.state.players), set("ABCD"))
            self.assertEqual(_end(new).state.game_id, "parent")
            with self.assertRaises(ValueError):
                _end(new)

    def test_tail_identity(self):
        frame = _start(_parent(), restart=True)
        host = SimpleNamespace(state=frame.opening.state)
        with self.assertRaises(ValueError):
            frame._finish_restart(host, lambda h, *_: setattr(h, "state", h.state.transaction_snapshot()))

    def test_short_restart(self):
        parent = _parent()
        player = parent.state.players["A"]
        for uid in ("A0", "A1", "A2", "A3"):
            player.zones["library"].remove(uid)
            player.zones["exile"].append(uid)
            parent.state.cards[uid].zone = "exile"
        frame = _start(parent, restart=True, reserved=("A0", "A1", "A2", "A3"))
        with patch("quorune.engine.CommanderEngine") as factory, patch(
                "quorune.turn_step_owner.TurnStepOwner.start_first_turn"):
            factory.side_effect = lambda db, state, sem: SimpleNamespace(
                state=state, _deal_opening_hands=lambda: None)
            engine = frame.deal(None, tail=lambda *_: None)
            engine.turn_steps.start_first_turn()
            self.assertTrue(engine.state.players["A"].attempted_empty_draw)
            self.assertFalse(engine.state.players["B"].attempted_empty_draw)

    def test_release_cannot_swap_parent(self):
        frame = _start(_parent())
        with self.assertRaises(ValueError):
            _end(frame, release=lambda state: setattr(state, "game_id", "foreign"))
        self.assertEqual(_end(frame).state.game_id, "parent")

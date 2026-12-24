from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from quorune.game_frame import Position
from quorune.model import CardInstance
from quorune.variant_setup import Profile
from tests.test_subgame_transfer import _parent, _start, _end, _finish
from tests.test_repair274_frame import resolving


class FrameLedgerTests(TestCase):
    def test_repair285_frames_FrameLedgerTests_control(self):
        for profile in (Profile.PLANECHASE, Profile.RUMBLE):
            frame = _start(_parent(profile))
            child = resolving(frame)
            first, second = child.setup.command[:2]
            plane = first.deck[0]
            plan = child.setup.with_zone(replace(first, deck=first.deck[1:]))
            def restart(card):
                changed = plan.with_zone(replace(second, placed=(card,)))
                return frame.restart(Position(child.state, changed), stack_id="saved", revision=0, seed=57)
            with self.assertRaises(ValueError):
                restart(replace(plane, english_name="Forged"))
            child.state.stack[-1].controller = "D"
            new = restart(plane)
            self.assertEqual(new.opening.state.turn_order, ["D", "A", "B", "C"])
            self.assertIn(plane, new.opening.setup.command[0].deck)
            self.assertIn(plane, _end(new).setup.command[0].deck)
            with self.assertRaises(ValueError):
                _end(new)

    def test_import(self):
        parent = _parent()
        frame = _start(parent)
        child = frame.opening
        card = parent.state.cards["A9"]
        def corrupt(saved, source):
            saved.players["B"].poison = 4
        with self.assertRaises(ValueError):
            frame.bring_in(child, card, revision=0, leave=corrupt)
        def collect(saved, source):
            with self.assertRaises(ValueError):
                frame.bring_in(child, card, revision=0, leave=collect)
        end = frame.bring_in(child, card, revision=0, leave=collect)
        self.assertFalse(frame.outside(end, "A9"))
        end.state.players["B"].poison = 6
        end.state.winner, end.state.game_over = "B", True
        result = frame.resume(end, revision=0, finish=_finish, release=lambda _: None)
        self.assertEqual(result.state.players["B"].poison, 0)
        self.assertEqual(result.state.players["A"].zones["library"].count("A9"), 1)
        self.assertIn("A-leader", result.state.players["A"].zones["command"])

    def test_repair285_frames_FrameLedgerTests_alias(self):
        parent = _parent(Profile.PLANECHASE)
        zone = parent.setup.command[0].reveal_after(0)
        frame = _start(replace(parent, setup=parent.setup.with_zone(zone)))
        uid = zone.placed[0].uid
        self.assertTrue(frame.outside(frame.opening, uid))
        with self.assertRaises(ValueError):
            frame.bring_in(frame.opening, CardInstance(uid, uid, uid, uid, "A", "A", "outside"), revision=0)
        self.assertIn(zone.placed[0], _end(frame).setup.command[0].placed)

    def test_avatar(self):
        frame = _start(_parent(Profile.VANGUARD))
        position = resolving(frame)
        zone = position.setup.command[0]
        avatar = zone.placed[0]
        stale = replace(zone, placed=(replace(avatar, english_name="Foreign"),))
        forged = replace(position.setup, command=(stale,) + position.setup.command[1:])
        with self.assertRaises(ValueError):
            frame.restart(replace(position, setup=forged),
                          stack_id="saved", revision=0, seed=3)
        self.assertIn(avatar, _end(frame).setup.command[0].placed)

    def test_tail(self):
        parent = _parent()
        leader = parent.state.cards["A-leader"]
        zones = parent.state.players["A"].zones
        zones["command"].remove(leader.object_id)
        zones["exile"].append(leader.object_id)
        leader.zone = "exile"
        frame = _start(parent, restart=True, reserved=(leader.object_id,))
        host = SimpleNamespace(state=frame.opening.state.transaction_snapshot())
        calls = []
        def tail(engine, item, reserved):
            calls.append(reserved)
            with self.assertRaises(ValueError):
                frame._finish_restart(engine, tail)
        host.state.cards[leader.object_id].face_down = True
        with self.assertRaises(ValueError):
            frame._finish_restart(host, tail)
        host.state.cards[leader.object_id].face_down = False
        frame._finish_restart(host, tail)
        self.assertEqual(calls, [(leader.object_id,)])

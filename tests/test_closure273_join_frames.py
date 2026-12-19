from dataclasses import replace
from random import Random
import unittest
from unittest.mock import patch

from quorune.engine import CommanderEngine
from quorune.variant_setup import Profile
from tests.test_subgame_transfer import _end, _parent, _start


class FrameJoinTests(unittest.TestCase):
    def test_restart_origin(self):
        position = _parent()
        position.state.players["C"].in_game = False
        original = _start(position, restart=True)
        position.state.stack[-1].controller = "D"
        changed = _start(position, restart=True).opening.state
        self.assertEqual(changed.turn_order, ["D", "A", "B"])
        self.assertFalse(changed.draw or changed.winner or changed.game_over)
        self.assertNotEqual(original.opening.state.game_id, changed.game_id)
        position.state.stack.append(position.state.stack[-1])
        with self.assertRaises(ValueError):
            _start(position, restart=True)

    def test_opening_owner(self):
        for restart in (False, True):
            frame = _start(_parent(), restart=restart)
            with patch.object(CommanderEngine, "_deal_opening_hands", autospec=True) as deal:
                engine = frame.deal(None)
                deal.assert_called_once_with(engine)
                self.assertIsNot(engine.state, frame.opening.state)
                frame.opening.state.players["A"].zones["library"].reverse()
                with self.assertRaises(ValueError):
                    frame.deal(None)
                deal.assert_called_once_with(engine)

    def test_changed_control_returns_to_original_deck(self):
        frame = _start(_parent(Profile.PLANECHASE))
        plan = frame.opening.setup
        owner, other = plan.command[:2]
        moved = owner.deck[0]
        reduced = plan.with_zone(replace(owner, deck=owner.deck[1:]))
        with self.assertRaises(ValueError):
            _end(frame, reduced)
        result = _end(frame, reduced.with_zone(replace(other, placed=(moved,))))
        expected = list(owner.deck[1:] + (moved,))
        Random("84|A|return").shuffle(expected)
        self.assertEqual(result.setup.command[0].deck, tuple(expected))
        self.assertNotIn(moved, result.setup.command[1].deck)

    def test_vanguard_hand_binding(self):
        p = _parent(Profile.VANGUARD)
        zone = p.setup.command[0]
        avatar = replace(zone.placed[0], hand_modifier=2)
        setup = replace(p.setup, command=(replace(zone, placed=(avatar,)),) + p.setup.command[1:])
        with self.assertRaises(ValueError):
            _start(replace(p, setup=setup))
        setup = replace(setup, hand_sizes=(("A", 9),) + setup.hand_sizes[1:])
        frame = _start(replace(p, setup=setup))
        self.assertEqual(frame.opening.setup.hand_sizes, setup.hand_sizes)
        self.assertEqual(_end(frame).setup, setup)
        with self.assertRaises(ValueError):
            frame.deal(None)
        p.state.config.format_name = "vanguard"
        frame = _start(replace(p, setup=setup))
        from quorune.vanguard import Avatar, VanguardEngine
        bindings = tuple(Avatar(z.placed[0].uid, z.owner) for z in setup.command)
        with patch.object(VanguardEngine, "deal") as deal:
            frame.deal(None, bindings=bindings)
            self.assertEqual(deal.call_args.kwargs["bindings"], bindings)
            self.assertEqual(deal.call_args.kwargs["plan"], frame.opening.setup)

    def test_exiled_commander_and_invalid_tail(self):
        p = _parent()
        zones = p.state.players["A"].zones
        zones["exile"].append(zones["command"].pop(0))
        p.state.cards["A-leader"].zone = "exile"
        frame = _start(p)
        self.assertNotIn("A-leader", frame.opening.state.cards)
        self.assertIn("B-leader", frame.opening.state.cards)
        released = []

        def invalid(state, item, winner):
            state.stack.pop()
            state.players["A"].zones["library"].append("A-leader")

        with self.assertRaises(ValueError):
            _end(frame, finish=invalid, release=released.append)
        self.assertFalse(released)
        self.assertEqual(_end(frame).state.players["A"].zones["exile"], ["A-leader"])

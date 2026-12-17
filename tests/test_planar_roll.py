"""Private per-seat Planechase roll transitions, CR 901.8-9d and 901.12d."""
import unittest
from copy import deepcopy
from unittest.mock import patch

from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.planar import PlanarSetup
from quorune.rules.die_roll_occurrence import numeric_results, plan_fixed_die_roll
from quorune.rules.planes import Position
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


SAMPLE = "quorune.rules.die_roll_occurrence.roll_fixed_die"


class Host:
    def __init__(self, state):
        self.state = state
        self.active_seats = tuple(state.turn_order)
        self.fail = False

    def _stabilize(self):
        if self.fail:
            self.state.priority_passes.append("uncommitted")
            raise RuntimeError("rollback")
        return False


class PlanarRollTests(unittest.TestCase):
    def setUp(self):
        seats = tuple(Seat(name, tuple(
            Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True)
            for i in range(10)
        )) for name in "ABCD")
        die = ("chaos", "planeswalker") + ("blank",) * 4
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 162, die=die)
        state = GameState(
            game_id="test", config=GameConfig(format_name="planechase", seed=162),
            players={n: PlayerState(n, n, life=20) for n in plan.turn_order},
            cards={}, deck_names={}, commander_oracle_ids={},
            turn_order=list(plan.turn_order), current_turn=None, last_normal_turn_player=None,
        )
        for player in state.players.values():
            player.mulligan_status = "kept"
        self.table = PlanarSetup.open_table(plan, state)
        self.a, self.b, self.c, self.d = plan.turn_order
        self.host = Host(state)
        state.started = True
        state.current_turn = TurnEntry("one", self.a)
        state.turn_sequence = 1
        state.active_player = state.priority_player = self.a
        state.phase, state.step = "precombat_main", "main"
        state.priority_passes = [self.d]

    def test_all_faces_are_generic_non_numeric_rolls(self):
        for face in range(1, 7):
            with self.subTest(face=face), patch(SAMPLE, return_value=face):
                table, host = self.table.special(self.host, self.a)
                self.assertEqual(len(table.events), 1)
                event = table.events[0]
                self.assertEqual(event.occurrence.face, table.plan.die[face - 1])
                self.assertEqual(event.results, ())
                self.assertEqual(event.price, 0)
                self.assertEqual(bool(event.chaos), face == 1)
                if event.chaos:
                    self.assertEqual(event.chaos[0].controller, self.a)
                self.assertEqual(len(host.state.stack), int(face == 2))
                self.assertEqual(host.state.priority_player, self.a)
                self.assertEqual(host.state.priority_passes, [])
                self.assertEqual(table.plan, self.table.plan)
        die = plan_fixed_die_roll(6, seed=12, instruction_key="numeric", seat=self.a)
        self.assertEqual(numeric_results(die), (die.single_result,))

    @patch(SAMPLE, return_value=3)
    def test_price_by_actor_and_turn(self, sample):
        a, b = self.a, self.b
        state = self.host.state
        team = (a, b)
        table, host = self.table.special(self.host, a, team=team)
        self.assertIsNone(table.offer(host.state, a))
        with self.assertRaises(ValueError):
            table.special(host, a)
        self.assertEqual(sample.call_count, 1)
        self.assertEqual(table.offer(host.state, b, team=team), 0)
        table, host = table.special(host, b, team=team)
        self.assertEqual(host.state.priority_player, a)
        table, host = table.forced(host, a)
        host.state.players[a].mana_pool["G"] = 1
        self.assertEqual(table.offer(host.state, a), 1)
        table, host = table.special(host, a, payment={"G": 1})
        self.assertEqual(host.state.players[a].mana_pool["G"], 0)
        self.assertEqual([e.price for e in table.events], [0, 0, None, 1])
        host.state.current_turn = TurnEntry("two", a, extra=True)
        host.state.turn_sequence += 1
        host.state.phase = "postcombat_main"
        self.assertEqual(table.offer(host.state, a), 0)
        table, host = table.special(host, a)
        self.assertEqual(len(table.events), 1)
        self.assertEqual(state.priority_passes, [self.d])

    def test_unavailable_windows_fail_before_sampling(self):
        with patch(SAMPLE) as sample:
            for attr, value in (("phase", "combat"), ("priority_player", None),
                                ("priority_player", self.b), ("game_over", True),
                                ("pending_decision", object()), ("stack", [object()])):
                host = deepcopy(self.host)
                setattr(host.state, attr, value)
                self.assertIsNone(self.table.offer(host.state, self.a))
                with self.assertRaises(ValueError):
                    self.table.special(host, self.a)
            with self.assertRaises(ValueError):
                self.table.special(self.host, self.b)
            self.host.state.config = GameConfig(format_name="commander", seed=162)
            with self.assertRaises(ValueError):
                self.table.forced(self.host, self.a)
            sample.assert_not_called()

    @patch(SAMPLE, return_value=2)
    def test_sourceless_stack_and_walk(self, sample):
        table, host = self.table.special(self.host, self.a)
        trigger, = host.state.stack
        self.assertIsNone(trigger.source_object_id)
        self.assertEqual(trigger.controller, self.a)
        self.assertIsNone(table.offer(host.state, self.a))
        with self.assertRaises(ValueError):
            table.resolve_walk(host, "stale")
        before = next(z for z in table.plan.command if z.owner == self.a)
        walked, resolved = table.resolve_walk(host, trigger.stack_id)
        after = next(z for z in walked.plan.command if z.owner == self.a)
        self.assertEqual(after.placed, before.deck[:1])
        self.assertEqual(after.deck, before.deck[1:] + before.placed)
        old = next(c for c in walked.planes.cards if c.ref.uid == before.placed[0].uid)
        self.assertEqual(old.ref.generation, 1)
        self.assertIs(old.position, Position.DECK)
        self.assertEqual(resolved.state.stack, [])
        self.assertEqual(len(host.state.stack), 1)
        self.assertEqual(resolved.state.players[self.a].zones["library"], [])

    @patch(SAMPLE, return_value=2)
    def test_forced_roller_does_not_gain_priority_or_plane_control(self, sample):
        self.host.state.priority_player = None
        table, host = self.table.forced(self.host, self.b)
        self.assertIsNone(host.state.priority_player)
        self.assertEqual(host.state.priority_passes, [self.d])
        trigger, = host.state.stack
        self.assertEqual(trigger.controller, self.b)
        self.assertIsNone(trigger.source_object_id)
        result, resolved = table.resolve_walk(host, trigger.stack_id)
        self.assertEqual(result.plan, self.table.plan)
        self.assertFalse(resolved.state.stack)

    def test_failed_stabilization_and_replay(self):
        self.host.fail = True
        before = deepcopy(self.host.state)
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            self.table.special(self.host, self.a)
        self.assertEqual(before, self.host.state)
        self.assertFalse(self.table.events)
        self.host.fail = False
        left, lh = self.table.special(self.host, self.a)
        right, rh = self.table.special(self.host, self.a)
        self.assertEqual(left, right)
        self.assertEqual(lh.state, rh.state)
        for viewer in (*left.plan.turn_order, None):
            self.assertEqual(left.plan.view(viewer), right.plan.view(viewer))
            for zone in left.plan.command:
                for card in zone.deck:
                    self.assertNotIn(card.uid, repr(left.plan.view(viewer)))
                    self.assertNotIn(card.uid, repr(left.events))

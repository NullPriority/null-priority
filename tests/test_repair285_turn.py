import unittest
from unittest.mock import patch

import test_main_action_order as main
from quorune.model import StackItem
from quorune.errors import StateInvariantError
from quorune.trigger_processing import enqueue_trigger_batch
from quorune.turn_step_owner import TURN_STEPS
from tests import test_ending_turn_effects as ending


class Ending(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main.LoreBoundaryTests.setUpClass()
        cls.addClassCleanup(main.LoreBoundaryTests.doClassCleanups)
        ending.EndingTurnEffectTests.setUpClass()
        cls.addClassCleanup(ending.EndingTurnEffectTests.temporary.cleanup)
        cls.addClassCleanup(ending.EndingTurnEffectTests.db.close)

    def test_repair285_turn_Ending_discard(self):
        f = ending.EndingTurnEffectTests()
        game, stop = f.time_stop_setup(725001)
        e = game.engine
        commander = next(c for c in e.state.cards.values()
                         if c.zone == "command" and c.is_commander and c.owner == "A")
        f.open_time_stop_priority(game)
        f.cast(game, "A", commander)
        f.cast(game, "B", stop)
        f.resolve_top(game)
        game = f.replay(game, load=True)
        e = game.engine
        enqueue_trigger_batch(e, [StackItem("fresh", "S91", "triggered_ability", "B", "Fresh")])
        for kind, command in (
            ("state.commander_zone", {"action_id": "command", "choice": "command"}),
            ("cleanup.discard", None),
        ):
            self.assertEqual(kind, e.state.pending_decision.kind)
            before = e.state.to_dict()
            self.assertTrue(e._stabilize())
            self.assertEqual(before, e.state.to_dict())
            self.assertFalse(e.state.stack)
            if command is None:
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                command = {"action_id": "discard",
                           "cards": [c["id"] for c in ctx["hand"][:ctx["count"]]]}
            f.submit(game, "C", command, valid=False)
            f.submit(game, "A", command)
        self.assertEqual("cleanup", e.state.step)
        self.assertEqual(["S91"], [i.ref for i in e.state.stack])
        self.assertEqual("A", e.state.priority_player)

    def test_repair285_turn_Ending_combat(self):
        e = main.LoreBoundaryTests.fixture.session(285500, players=4).engine
        s = e.state
        s.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        e._enter_step()
        item = StackItem("end", "end", "ability", "A", "End combat")
        s.stack.append(item)
        enqueue_trigger_batch(e, [StackItem("old", "S90", "triggered_ability", "C", "Old")])
        move = e._move_cards_simultaneously

        def observe(*args, **kwargs):
            result = move(*args, **kwargs)
            self.assertFalse(s.pending_trigger_batches)
            enqueue_trigger_batch(e, [
                StackItem("fresh" + seat, "S9" + seat, "triggered_ability", seat, "Fresh")
                for seat in reversed(e.apnap_order()[:2])
            ])
            return result

        with patch.object(e, "_move_cards_simultaneously", observe):
            e._continue_resolution(stack_ref=item.ref, effects=[{"op": "end_combat"}],
                                   destination=None, note="")
        self.assertEqual(("postcombat_main", "main"), (s.phase, s.step))
        self.assertEqual(list(e.apnap_order()[:2]), [i.controller for i in s.stack])
        self.assertEqual(s.active_player, s.priority_player)
        before = s.to_dict()
        e.apply_effect({"op": "end_combat"}, actor="A")
        self.assertEqual(before, s.to_dict())

    def test_stale_passes(self):
        e = main.LoreBoundaryTests.fixture.session(285501, players=4).engine
        s = e.state
        s.priority_player = None
        s.priority_passes = ["A"]
        s.annotations.append(dict(kind="end_turn_cleanup_pending", schema_version=1,
                                  turn_sequence=s.turn_sequence))
        before = s.to_dict()
        with self.assertRaises(StateInvariantError):
            e._stabilize()
        self.assertEqual(before, s.to_dict())

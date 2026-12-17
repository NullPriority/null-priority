from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quorune.state_based_actions import (
    PermanentSnapshot, evaluate_state_based_actions, player_loss_seats,
)
from quorune import state_based_replacement_coordination as coordination
import test_draw_step_rules as draw


class StepChecks(unittest.TestCase):
    def test_draw_watcher_leaves_before_placement(self):
        fixture = draw.DrawStepRuleTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        session = fixture.make_session(27401, players=3)
        engine = session.engine
        watcher = fixture.card(engine, "B", "Sylvan Library")
        engine.move_card(watcher.object_id, "battlefield", controller="B",
                         log=False, semantic_events=False)
        fixture.prepare_draw_step(session, active="B")
        hand = engine.state.players["B"].zones["hand"]
        count = len(hand)
        enter = engine.turn_steps.enter_draw_step

        def leave(owner, active):
            self.assertFalse(engine.state.stack)
            self.assertIsNone(engine.state.priority_player)
            engine.move_card(watcher.object_id, "graveyard", log=False, semantic_events=False)
            enter(active)

        with patch.object(type(engine.turn_steps), "enter_draw_step", leave):
            engine._enter_step()
        self.assertEqual(len(engine.state.players["B"].zones["hand"]), count + 1)
        self.assertEqual([item.controller for item in engine.state.stack], ["B"])

    def test_shared_losses(self):
        players = {s: NS(life=1, poison=9, attempted_empty_draw=False,
                         commander_damage_received={}) for s in "ABCD"}
        state = NS(players=players, active_seats=lambda: tuple(players),
                   config=NS(poison_to_lose=10, commander_damage_to_lose=21))
        def losses():
            return player_loss_seats(state, "DCBA")
        self.assertEqual(losses(), ())
        players["C"].poison = 10
        self.assertEqual(losses(), ("C",))
        state.config.format_name = "two_headed_giant"
        state.config.giant_teams = dict(zip("ABCD", "XYXY"))
        with self.assertRaises(ValueError):
            losses()
        players["A"].poison = players["C"].poison = 14
        self.assertEqual(losses(), ())
        players["B"].life = players["D"].life = 0
        self.assertEqual(losses(), ("D", "B"))
        players["A"].poison = players["C"].poison = 15
        self.assertEqual(losses(), tuple("DCBA"))
        players["A"].poison = 16
        with self.assertRaises(ValueError):
            losses()

    def test_same_destruction_once(self):
        creature = PermanentSnapshot("a", card_types=frozenset({"creature"}),
                                     toughness=2, marked_damage=2, deathtouch_damage=True)
        zero = replace(creature, object_id="b", toughness=0)
        for rows in ((creature, zero), iter((zero, creature))):
            batch = evaluate_state_based_actions(permanents=rows, objects=())
            self.assertEqual(batch.destroy, ("a",))
            self.assertEqual(batch.put_in_graveyard, ("b",))

    def test_stale_counter_type_cannot_resume(self):
        frame = {"turn_order": ["A"], "battlefield": [{"counters": {"lore": 1}}]}
        current = {**frame, "battlefield": [{"counters": {"lore": True}}]}
        restored = NS(state_based_frame=frame, batch=NS(apnap_order=("A",)),
                      resume_kind="state_based_destruction", replacement_selections=())
        calls = []
        host = NS(apnap_order=lambda: ("A",), _stabilize=lambda: calls.append(1) or True)
        with patch.object(coordination, "state_based_replacement_frame", return_value=current):
            with self.assertRaisesRegex(ValueError, "inputs changed"):
                coordination._resume_state_based_replacement(host, restored, {}, error_type=ValueError)
            self.assertEqual(calls, [])
            current["battlefield"] = frame["battlefield"]
            coordination._resume_state_based_replacement(host, restored, {}, error_type=ValueError)
        self.assertEqual(calls, [1])

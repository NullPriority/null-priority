from __future__ import annotations

import test_turn_structure_rules as fixture
import json
import tempfile
import unittest
from pathlib import Path
from quorune.record import checkpoint_envelope, replay_record


class TurnStructureRuleTests(unittest.TestCase):
    _fixture = fixture.TurnStructureRuleTests
    setUpClass = classmethod(_fixture.setUpClass.__func__)
    tearDownClass = classmethod(_fixture.tearDownClass.__func__)
    make_session = _fixture.make_session

    def test_turn_action_index_has_distinct_heading_and_action_list(self):
        root = Path(__file__).resolve().parents[1]
        index = json.loads((root / "rules/rule-index.json").read_text(encoding="utf-8"))
        rows = [row for row in index["rules"] if row["section"]["id"] == "703"]
        expected = {
            "703": None,
            "703.1": "703",
            "703.1a": "703.1",
            "703.2": "703",
            "703.3": "703",
            "703.4": "703",
            **{f"703.4{suffix}": "703.4" for suffix in "abcdefghijkmnpq"},
        }
        self.assertCountEqual(expected, [row["rule_id"] for row in rows])
        for row in rows:
            self.assertEqual(expected[row["rule_id"]], row["parent_rule_id"])
            self.assertEqual("Turn-Based Actions", row["section"]["title"])

    def test_upkeep_passes_gate_mana_expiry_and_only_active_draw(self):
        session = self.make_session(70304, players=4)
        engine = session.engine
        state = engine.state
        self.assertEqual(("beginning", "upkeep"), (state.phase, state.step))
        state.priority_player = "A"
        self.assertEqual("A", state.active_player)
        hands = {seat: list(player.zones["hand"]) for seat, player in state.players.items()}
        top = state.players["A"].zones["library"][-1]
        state.players["B"].mana_pool["U"] = 2
        engine.pump()
        self.assertEqual(["pilot:A"], session.pending_principals())
        session.initial_checkpoint = checkpoint_envelope(state)
        before = state.event_sequence

        for seat in ("A", "B", "C"):
            result = session.act(f"pilot:{seat}", {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("upkeep", state.step)
            self.assertEqual(2, state.players["B"].mana_pool["U"])
            self.assertEqual(hands["A"], state.players["A"].zones["hand"])

        result = session.act("pilot:D", {"a": "pass"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(("beginning", "draw"), (state.phase, state.step))
        self.assertEqual("A", state.priority_player)
        self.assertFalse(state.stack)
        self.assertEqual("turn-based draw", state.players["A"].draw_history[-1]["reason"])
        self.assertFalse(any(state.players["B"].mana_pool.values()))
        self.assertCountEqual([*hands["A"], top], state.players["A"].zones["hand"])
        for seat in ("B", "C", "D"):
            self.assertEqual(hands[seat], state.players[seat].zones["hand"])
        events = [event for event in state.events if event.event_id > before]
        self.assertEqual(
            ["mana.empty", "step.begin", "card.draw"],
            [event.code for event in events if event.code in {
                "mana.empty", "step.begin", "card.draw", "stack.cast", "stack.trigger",
            }],
        )
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "upkeep-draw"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(4, replay["commands"])

"""The measured runner must distinguish terminal games from stops and rejections."""

import json
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune import PilotResponse
from quorune.protocol import PROTOCOL_VERSION
from scripts.local_ai_eval import combat_integrity, offline, play, seat_policies, summary, table


class _Session:
    """Controlled runner boundary, without a real deck, for failure injection only."""

    def __init__(self, outcome):
        self.state = SimpleNamespace(game_over=False, winner=None, draw=False, players={}, turn_sequence=1, events=[])
        self.outcome = outcome
        self.record_status = "paused" if outcome == "unsupported_engine_failure" else "in_progress"
        self.pause_reason = None
        self.pilot_profiles = {}
        self.commands = []
        self.session = self

    def next_task(self, *, full):
        if self.outcome == "stall":
            return None
        return self.packet("pilot:A", full=full)

    def packet(self, principal, *, full):
        assert full and principal == "pilot:A"
        return {
            "mode": "full", "principal": principal, "v": PROTOCOL_VERSION,
            "state": {"hand": "private-card", "game": {"id": "demo"}, "rev": 2},
            "decision": {
                "id": "D2", "cap": "private-cap", "kind": "priority", "actor": "A",
                "legal_actions": [{"id": "pass", "action": "pass"}],
            },
        }

    def command(self, command, *, principal):
        assert principal == "pilot:A" and command.capability == "private-cap" and command.expected_view_revision == 2
        if command.action_id != "pass":
            return SimpleNamespace(ok=False, summary="private-error", code="action_rejected")
        self.state.game_over = self.outcome in ("win", "draw")
        self.state.winner = "A" if self.outcome == "win" else None
        self.state.draw = self.outcome == "draw"
        return SimpleNamespace(ok=True)


class _Pilot:
    milliseconds = 150

    def __init__(self, invalid_first=0):
        self.invalid_first = invalid_first

    def decide(self, observation, decision, memory):
        self.last_metrics = {
            "candidates": 1, "expansions": 0, "fallback": bool(observation.get("retry")),
            "budget_exhausted": False,
        }
        return PilotResponse(action_id="bad" if memory.invocations < self.invalid_first else "pass")


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.result = {}
        self.enterContext(patch("scripts.local_ai_eval.enrich"))
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "stats.json"

    def test_combat_integrity_distinguishes_another_combat_from_a_resumed_step(self):
        def event(code, step=0, first=False, turn=1):
            return SimpleNamespace(code=code, turn_sequence=turn, details={
                "damage_step": step, "first_strike_step": first,
            })

        attack = event("combat.attack")
        regular = event("combat.damage", 1)
        choice = event("state.commander_zone")
        double = [event("combat.damage", 1, True), event("combat.damage", 2, True)]
        valid = [attack, regular, attack, *double, event("combat.damage", 1, turn=2)]
        self.assertEqual({"steps": 4, "violations": 0}, combat_integrity(valid))
        self.assertEqual(0, combat_integrity([attack, double[0]])["violations"])
        for broken in ([attack, double[1]], [attack, double[1], double[0]],
                       [attack, event("combat.damage", 1, "false")],
                       [attack, regular, choice, regular], [attack, regular, choice, event("combat.damage", 2)],
                       [attack, *double, choice, double[-1]], [attack, *double, choice, event("combat.damage", 3)]):
            self.assertEqual(1, combat_integrity(broken)["violations"])

    def test_provider_and_local_transport_are_blocked(self):
        from server.codex_pilot_provider import CodexPilotProvider

        attempts = []
        with offline(attempts):
            with self.assertRaises(RuntimeError):
                CodexPilotProvider.choose(None)
            with socket.socket() as sock, self.assertRaises(RuntimeError):
                sock.connect(("127.0.0.1", 11434))
            with self.assertRaises(RuntimeError):
                subprocess.Popen(["unused-test-provider"])
        self.assertEqual(3, len(attempts))

    def test_policy_swap_preserves_seats_and_rejects_wrong_table_size(self):
        self.assertEqual(seat_policies("cheap-vs-enhanced", "AB"), {"A": "cheap", "B": "enhanced"})
        self.assertEqual(seat_policies("enhanced-vs-cheap", "AB"), {"A": "enhanced", "B": "cheap"})
        self.assertEqual(seat_policies("enhanced", "ABCD"), dict.fromkeys("ABCD", "enhanced"))
        with self.assertRaises(ValueError):
            seat_policies("cheap-vs-enhanced", "ABCD")

    def test_navigator_and_reference_have_independent_seat_memory(self):
        from quorune.local_ai import LocalPilot
        from quorune.local_ai_next import NextPilot
        from scripts.local_ai_eval import LEVELS, SELECTABLE, policy_pilot
        from scripts.local_ai_ladder import rotation

        self.assertEqual(4, len(LEVELS))
        self.assertEqual(5, len(SELECTABLE))
        trials = rotation(list(range(4)), ("navigator", "strategist"), 0, 100, None, 200)
        pairs = [seat_policies(t.policy, t.decks) for t in trials]
        self.assertEqual([{"A": "navigator", "B": "strategist"}, {"A": "strategist", "B": "navigator"}], pairs)
        self.assertNotIsInstance(policy_pilot(LocalPilot, "strategist", 0), NextPilot)
        first, second = [policy_pilot(LocalPilot, "navigator", i) for i in range(2)]
        self.assertIsInstance(first, NextPilot)
        self.assertIsNot(first.history, second.history)

    def test_duel_schedule_preserves_the_pair_and_reverses_initiative(self):
        from collections import Counter
        from scripts.local_ai_eval import duel_schedule

        pool = list(range(6))
        pairs = list(duel_schedule(pool, 19))
        self.assertEqual(30, len(pairs))
        self.assertEqual(30, len({(seed, leg) for seed, leg, _ in pairs}))
        self.assertEqual(30, len({tuple(d.values()) for _, _, d in pairs}))
        self.assertEqual(Counter({k: 5 for k in pool}), Counter(d["A"] for _, _, d in pairs))
        for left, right in zip(pairs[::2], pairs[1::2], strict=True):
            self.assertEqual(left[0], right[0])
            self.assertEqual(left[2], dict(A=right[2]["B"], B=right[2]["A"]))

    def test_rotation_and_coverage(self):
        for count in (2, 4):
            pool = list(range(10))
            pods = [list(table(pool, count, i).values()) for i in range(12)]
            self.assertEqual(set(pool), {item for pod in pods for item in pod})
            for first, next_game in zip(pods[::2], pods[1::2], strict=True):
                self.assertEqual(next_game, first[1:] + first[:1])
                self.assertEqual(len(set(first)), count)
        self.assertEqual([table(list("ABCD"), 4, i)["A"] for i in range(4)], list("ABCD"))

    def test_budget_exhaustion_and_stall_are_not_draws(self):
        for expected in ("win", "draw", "stall", "decision_limit", "unsupported_engine_failure"):
            with self.subTest(expected=expected):
                result = {}
                self.assertEqual(expected, play(_Session(expected), {"A": _Pilot()}, 1, result, self.output))
                self.assertEqual(expected == "win", result.get("winner") == "A")

    def test_retries_are_counted_without_persisting_private_values(self):
        outcome = play(_Session("win"), {"A": _Pilot(1)}, 2, self.result, self.output)
        self.assertEqual("win", outcome)
        self.assertNotIn("private-", json.dumps(self.result))
        self.assertEqual(1, self.result["invalid"])
        self.assertEqual(1, self.result["fallback"])
        self.assertEqual(2, len(self.result["attempt_ms"]))
        self.assertEqual({"pass": 1}, self.result["actions"])

    def test_repeated_invalid_response_is_controller_failure(self):
        with self.assertRaises(RuntimeError):
            play(_Session("win"), {"A": _Pilot(4)}, 2, self.result, self.output)
        self.assertEqual("controller", self.result["stage"])
        self.assertEqual(2, self.result["invalid"])
        self.assertEqual(1, self.result["retries"])
        self.assertEqual(0, self.result["accepted"])

    def test_aggregate_uses_all_observations_and_keeps_timeouts(self):
        result = summary([
            {"outcome": "win", "attempt_ms": [1, 2, 3], "wall_s": 8,
             "alternatives": 4, "continuations": 2, "forecasts": 3, "combat_nodes": 17},
            {"outcome": "timeout", "attempt_ms": [20], "wall_s": 30},
        ])
        self.assertEqual({"win": 1, "timeout": 1}, result["outcomes"])
        self.assertEqual({"p50": 2, "p95": 20, "max": 20}, result["attempt_ms"])
        self.assertEqual([4, 2, 3, 17], [result[k] for k in (
            "alternatives", "continuations", "forecasts", "combat_nodes")])


if __name__ == "__main__":
    unittest.main()

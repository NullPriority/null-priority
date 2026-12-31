"""Fixed-deal comparisons never count incomplete blocks as games won or lost."""
from unittest import TestCase

from scripts.local_ai_benchmark import compare, schedule, scorecard
from scripts.local_ai_eval import LEVELS, action_tags, seat_policies
from scripts.local_ai_ladder import render, rotation, summarize
from quorune.pilot import PilotResponse


class BenchmarkTests(TestCase):
    @staticmethod
    def games():
        return list(schedule(list(range(10)), 2, 29501, None, 500))

    def test_one_changed_seat_and_identical_deal(self):
        games = self.games()
        self.assertEqual([seat for seat, _ in games], ["control", *"ABCD"])
        for label, trial in games:
            self.assertEqual(trial.seed, 29503)
            self.assertEqual(trial.decks, dict(zip("ABCD", [4, 5, 6, 7])))
            policies = seat_policies(trial.policy, trial.decks)
            self.assertEqual([s for s in policies if policies[s] != "cheap"], [] if label == "control" else [label])

    def test_complete_pairs_only_and_do_not_suppress_errors(self):
        block = {label: {"seed": trial.seed, "seats": trial.decks, "seat_actions": {},
                         "seat_latency_ms": {}, "winner": winner, "outcome": "win"}
                 for (label, trial), winner in zip(self.games(), "AAACC", strict=True)}
        rejected = {"control": {"outcome": "timeout", "invalid": 3, "blocked": 1}}
        result = compare([block, rejected])
        self.assertEqual(result["complete_blocks"], 1)
        self.assertEqual(result["paired_seats"], 4)
        self.assertEqual(result["promoted"], 1)
        self.assertEqual(result["lost"], 0)
        self.assertEqual(result["challenger_rate"], .5)
        self.assertEqual(result["control_rate"], .25)
        self.assertEqual(result["outcomes"], {"win": 5, "timeout": 1})
        self.assertEqual((result["invalid"], result["blocked"]), (3, 1))
        self.assertIsNone(compare([rejected])["challenger_rate"])
        self.assertIn("50.0% | 25.0%", scorecard(result))
        self.assertNotIn("Win share", scorecard(compare([rejected])))
        self.assertIn("Source changed", scorecard({**result, "source_changed": True}))
        block["C"]["seed"] += 1
        with self.assertRaises(ValueError):
            compare([block])

    def test_four_levels_rotate_through_every_seat(self):
        trials = list(rotation(list(range(10)), LEVELS, 1, 91, None, 100))
        self.assertEqual(len(trials), 4)
        self.assertTrue(all(t.seed == 92 and t.decks == trials[0].decks for t in trials))
        block = [dict(seed=t.seed, seats=t.decks, seat_policies=seat_policies(t.policy, t.decks),
                      outcome="win", winner="B", seat_actions={}, tactics={}, seat_latency_ms={},
                      wall_s=3, blocked=0) for t in trials]
        result = summarize([block, block[:1]], LEVELS)
        self.assertEqual(result["games"], 5)
        self.assertEqual(result["complete_blocks"], 1)
        self.assertTrue(all(row["win_rate"] == .25 for row in result["levels"].values()))
        self.assertIn("Strategist", render(result))
        block[2]["seat_policies"] = block[0]["seat_policies"]
        with self.assertRaises(ValueError):
            summarize([block], LEVELS)

    def test_generated_opportunities_are_reproducible_before_scoring(self):
        from scripts.local_ai_transfer import prepare
        first, rejected = prepare(8221, 2)
        second, _ = prepare(8221, 2)
        self.assertEqual([meta for _, meta in first], [meta for _, meta in second])
        self.assertEqual(len({meta["frame_sha256"] for _, meta in first}), 10)
        self.assertTrue(all(0 < len(q.preferred) < len(q.legal) for q, _ in first))

    def test_tactical_proxies_use_visible_stats_only(self):
        view = {"state": {"players": {
            "A": {"bf": [{"id": "guard", "p": 5, "q": 5}]},
            "B": {"bf": [{"id": "at", "p": 4, "q": 4}]},
            "C": {"bf": [{"id": "other", "p": 2, "q": 2}]},
        }, "stack": [{"ctl": "C"}]}}
        block = PilotResponse(action_id="block", choices={"blocks": {"guard": "at"}})
        self.assertEqual(action_tags(view, {"kind": "combat.blockers", "actor": "A"}, block),
                         {"blocks_with_stats": 1, "favorable_by_stats": 1})
        target = PilotResponse(action_id="cast", choices={"targets": {"t": ["at"]}})
        self.assertEqual(action_tags(view, {"kind": "priority", "actor": "A"}, target),
                         {"opposing_stack_windows": 1, "responses": 1, "opposing_creatures_targeted": 1,
                          "highest_power_targeted": 1})

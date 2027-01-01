"""Single-seat experiments must not multiply the baseline observations."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import roles
from test_pairs import NEW, OLD, schedule, stream


class RoleStudy(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.args = SimpleNamespace(sim=Path(__file__), pack=Path(__file__), out=root,
                                    candidates=[NEW], baseline=OLD, budget=101,
                                    seed_count=1, first_seed=99, limit_ms=1000,
                                    decks=["A", "A", "B", "C"])

    @staticmethod
    def leg(args, pilots, tag, stamp):
        # In rotation one, the new pilot wins, regardless of absolute seat.
        slot = pilots.index(NEW) if NEW in pilots else None
        game = schedule(pilots, {4: (slot - 1) % 4} if slot is not None else {})
        for row in game[1:-1]:
            row.update(game_ms=100, execution_ms=95)
        dest = args.out / (tag + ".jsonl")
        dest.write_text(stream(game).getvalue(), encoding="utf8")
        return dest, game[1:-1]

    def test_four_replacements_share_one_control_and_preserve_input_slots(self):
        with patch.object(roles, "trial", side_effect=self.leg) as calls:
            self.assertEqual(roles.run(self.args), 0)
            self.assertEqual(calls.call_count, 5)
        result = json.loads((self.args.out / "report.json").read_text())
        self.assertEqual(result["all_time"]["attempts"], 80)
        self.assertEqual([r["slot"] for r in result["cases"]], list(range(4)))
        for item in result["cases"]:
            self.assertEqual(item["candidate_wins"], 1)
            self.assertEqual(item["baseline_wins"], 0)
            self.assertEqual(item["seed_changes"], [1])
        self.args.first_seed += 1
        with self.assertRaisesRegex(ValueError, "mix inputs"):
            roles.run(self.args)

    def test_duplicate_and_identical_policies_fail_before_launch(self):
        for bad in [[OLD], [NEW, NEW], []]:
            self.args.candidates = bad
            with self.assertRaisesRegex(ValueError, "distinct"):
                roles.run(self.args)

    def test_threshold_applies_to_completed_runs(self):
        self.args.limit_ms = 100
        with patch.object(roles, "trial", side_effect=self.leg):
            self.assertEqual(roles.run(self.args), 3)

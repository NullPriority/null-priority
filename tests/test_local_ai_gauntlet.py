"""Matched-deal design, comparison integrity and bounded failure accounting."""

from collections import Counter
from copy import deepcopy
from itertools import combinations
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import local_ai_gauntlet as gauntlet
from scripts.tooling_io import read_json, sha256_file, write_json


POOL = [{"name": f"Fixture {i}"} for i in range(8)]


def cases(seats, count):
    seed, _, target = gauntlet.FINAL[seats]
    deals = [gauntlet.deal(POOL, seats, i, seed) for i in range(count)]
    return deals, {"primary": True, "win_target": target, "deals": list(map(gauntlet.describe, deals))}


def results(deal, winners):
    return {
        label: {
            **gauntlet._receipt(deal, label),
            "outcome": "draw" if winner is None else "win", "winner": winner, "wall_s": 10, "blocked": 0,
            "seat_latency_ms": {s: [1.0 if s == label else 2.0] for s in deal["decks"]},
        }
        for label, winner in zip(["control", *deal["decks"]], winners, strict=True)
    }


class MatchedScheduleTests(unittest.TestCase):
    def test_final_schedule_balances_decks_starting_players_and_opponents(self):
        for size, count, appearances, multiplicities in ((2, 32, 4, {1, 2}), (4, 16, 2, {3, 4})):
            with self.subTest(seats=size):
                deals, plan = cases(size, count)
                self.assertEqual(count, len({d["seed"] for d in deals}))
                matches = Counter()
                positions = Counter()
                for spec in plan["deals"]:
                    self.assertEqual("A", spec["first_player"])
                    roster = spec["seats"]
                    self.assertEqual(size, len(set(roster.values())))
                    matches.update(combinations(sorted(roster.values()), 2))
                    positions.update(roster.items())
                    for label in spec["order"]:
                        policies = gauntlet.policies(roster, label)
                        changed = [s for s, p in policies.items() if p == gauntlet.CHALLENGER]
                        self.assertEqual([] if label == gauntlet.CONTROL else [label], changed)
                self.assertEqual(28, len(matches))
                self.assertEqual(multiplicities, set(matches.values()))
                self.assertEqual(8 * size, len(positions))
                self.assertEqual({appearances}, set(positions.values()))

    def test_tuning_with_prior_presets_exercises_every_tuning_deck(self):
        for size in (2, 4):
            lineups = [gauntlet.lineup(POOL[:4], size, n, POOL[4:]) for n in range(8 // size)]
            self.assertCountEqual(POOL, [d for row in lineups for d in row.values()])
            self.assertEqual(POOL[0], lineups[0]["A"])
            self.assertIn(lineups[1]["A"], POOL[4:])
            repeated = gauntlet.lineup(POOL[:4], size, len(lineups), POOL[4:])
            self.assertEqual(POOL[0], repeated["B"])

    def test_opening_reuses_prepared_rules_but_no_mutable_deck_or_session_config(self):
        deck = {"A": ["a"], "B": ["b"]}
        rules = object()
        with patch("quorune.CommanderSession.create") as create:
            gauntlet.open_game(None, (deck, rules), 91)
            gauntlet.open_game(None, (deck, rules), 91)
        first, second = create.call_args_list
        self.assertIsNot(first.args[1]["A"], second.args[1]["A"])
        self.assertIsNot(first.kwargs["config"], second.kwargs["config"])
        self.assertIs(first.kwargs["prepared_rules"], rules)
        self.assertEqual("A", first.kwargs["first_player"])
        config = first.kwargs["config"]
        self.assertEqual((91, "trusted_only", 20), (config.seed, config.semantic_policy, config.starting_life))
        self.assertTrue(config.auto_pass_empty_priority and config.manual_active_main_phase)

    def test_baseline_is_level_four_and_seats_have_distinct_instances(self):
        self.assertEqual(gauntlet.STRATEGIST, gauntlet.strategist_digest())
        left = gauntlet.pilot("strategist")
        right = gauntlet.pilot("strategist")
        self.assertEqual(4, left.difficulty)
        self.assertIsNot(left.history, right.history)
        with self.assertRaises(ValueError):
            gauntlet.pilot("unknown")


class MatchedScoreTests(unittest.TestCase):
    def test_control_is_counted_once_by_winning_seat_and_draws_are_explicit(self):
        (deal,), plan = cases(4, 1)
        report = gauntlet.compare(plan, {0: results(deal, ["A", "D", "B", None, "D"])})
        paired = report["paired"]
        self.assertEqual((4, 2, 1), (paired["games"], paired["wins"], paired["control_wins"]))
        self.assertEqual((2, 1, 1), (paired["gained"], paired["lost"], paired["draws"]))
        self.assertEqual({"win": 4, "draw": 1}, report["summary"]["outcomes"])
        self.assertEqual(-1, report["by_seat"]["A"]["net"])
        self.assertEqual(16, report["by_policy"]["strategist"]["decisions"])
        self.assertEqual(4, report["by_policy"]["next"]["decisions"])
        self.assertEqual(1, report["by_policy"]["next"]["seat_ms"]["D"]["p95"])

    def test_no_paired_credit_from_incomplete_or_timed_out_deals(self):
        (first, second), plan = cases(2, 2)
        partial = results(first, ["A", "A", "B"])
        partial.pop("B")
        for outcome in ("decision_limit", "timeout", "stall", "controller_failure", "unsupported_engine_failure"):
            with self.subTest(outcome=outcome):
                stopped = results(second, ["A", "B", "B"])
                stopped["A"].update(outcome=outcome, winner=None)
                report = gauntlet.compare(plan, {0: partial, 1: stopped})
                self.assertEqual(0, report["paired"]["games"])
                self.assertEqual(1, report["summary"]["outcomes"][outcome])
                self.assertFalse(report["checks"]["complete"])

    def test_corrupted_assignment_seed_or_deck_refuses_comparison(self):
        (deal,), plan = cases(2, 1)
        rows = results(deal, ["A", "A", "B"])
        for attr, value in (("seat_policies", {"A": "next", "B": "next"}), ("seats", {"A": "wrong"}),
                            ("first_player", "B"), ("seed", 42), ("label", "B"), ("winner", "C")):
            changed = deepcopy(rows)
            changed["A"][attr] = value
            with self.subTest(field=attr), self.assertRaises(ValueError):
                gauntlet.compare(plan, {0: changed})

    def test_meeting_win_quota_alone_is_insufficient(self):
        deals, plan = cases(2, 32)
        blocks = {i: results(d, ["A", "A", "B" if d["decks"]["B"] in POOL[:2] else "A"])
                  for i, d in enumerate(deals)}
        report = gauntlet.compare(plan, blocks)
        self.assertTrue(report["checks"]["win_target"])
        self.assertFalse(report["checks"]["deck_breadth"])
        blocks = {i: results(d, ["A", "A", "B"]) for i, d in enumerate(deals)}
        self.assertTrue(all(gauntlet.compare(plan, blocks)["checks"].values()))
        blocks[0]["A"].update(invalid=1, rejections=[{"seat": "A"}])
        failed = gauntlet.compare(plan, blocks)
        self.assertFalse(failed["checks"]["clean"])
        self.assertEqual(1, failed["by_policy"]["next"]["rejected"])


class TuningControlTests(unittest.TestCase):
    def setUp(self):
        (self.deal,), self.plan = cases(2, 1)
        self.plan.update(primary=False, split="tune", control_inputs="fixed", database_digest="catalog",
                         sources={"local_ai_next.py": "old"})
        self.block = results(self.deal, ["A", "B", "B"])
        self.block["control"].update(accepted=80, invalid=0)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.folder / "deal-0000/control.json"
        self.save()

    def save(self):
        summary = gauntlet.compare(self.plan, {0: self.block})
        summary["checks"]["same_source"] = True
        write_json(self.folder / "plan.json", self.plan)
        write_json(self.folder / "summary.json", summary)
        write_json(self.file, self.block["control"])

    def test_same_controls_count_in_comparison_only_not_speed_or_command_totals(self):
        next_build = {**self.plan, "sources": {"local_ai_next.py": "new"}}
        controls = gauntlet._load_controls(next_build, self.folder)
        self.assertEqual({0: self.block["control"]}, controls)
        next_build["reused_controls"] = {"0": gauntlet._digest(controls[0])}
        before = gauntlet.compare(self.plan, {0: self.block})
        after = gauntlet.compare(next_build, {0: self.block})
        self.assertEqual(before["paired"], after["paired"])
        self.assertEqual(1, after["reused_controls"])
        self.assertEqual(2, after["summary"]["games"])
        self.assertEqual(0, after["summary"]["accepted"])
        self.assertEqual(2, after["by_policy"]["strategist"]["decisions"])
        self.block["control"]["winner"] = "B"
        with self.assertRaises(ValueError):
            gauntlet.compare(next_build, {0: self.block})

    def test_missing_or_mismatched_control_evidence_fails_closed(self):
        for change in ({"control_inputs": "changed"}, {"database_digest": "other"},
                       {"split": "final"}, {"primary": True}, {"timeout": 90}, {"deals": []}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                gauntlet._load_controls({**self.plan, **change}, self.folder)
        write_json(self.file, {**self.block["control"], "winner": "B"})
        with self.assertRaises(ValueError):
            gauntlet._load_controls(self.plan, self.folder)
        for key in ("invalid", "blocked", "budget_exhausted", "fallback", "over_budget"):
            self.block["control"][key] = 1
            self.save()
            with self.subTest(key=key), self.assertRaises(ValueError):
                gauntlet._load_controls(self.plan, self.folder)
            self.block["control"][key] = 0

    def test_final_refuses_to_score_reused_controls(self):
        self.plan.update(split="final", reused_controls={"0": "digest"})
        with self.assertRaises(ValueError):
            gauntlet.compare(self.plan, {0: self.block})


class TrialBoundaryTests(unittest.TestCase):
    def test_inference_transport_disabled_before_deck_preparation(self):
        (block,), plan = cases(2, 1)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            db = out / "unused.sqlite"
            db.touch()
            plan.update(sources=gauntlet.sources(), database_digest=sha256_file(db))
            with socket.socket() as sock, patch.object(
                gauntlet, "prepare_block", side_effect=lambda *_: sock.connect(("127.0.0.1", 11434)),
            ):
                gauntlet._worker(block, ["control"], out, db, plan, Mock())
            row = read_json(out / "control.json")
            self.assertEqual("offline_violation", row["outcome"])
            self.assertEqual(1, row["blocked"])
            self.assertNotIn("127.0.0.1", str(row))

    def test_wall_guard_preserves_prior_results_and_interrupts_only_its_child(self):
        (deal,), plan = cases(2, 1)
        plan.update(timeout=2)
        context = Mock()
        receiver, sender = Mock(), Mock()
        receiver.poll.return_value = False
        context.Pipe.return_value = receiver, sender
        with tempfile.TemporaryDirectory() as temp, patch.object(
            gauntlet.multiprocessing, "get_context", return_value=context,
        ):
            out = Path(temp)
            old = results(deal, ["B", "A", "B"])
            write_json(out / "control.json", old["control"])
            write_json(out / "A.json", gauntlet._receipt(deal, "A"))
            rows = gauntlet.run_block(deal, out, Path("unused"), plan)
            self.assertEqual("interrupted", rows["A"]["outcome"])
            self.assertEqual("timeout", rows["B"]["outcome"])
            self.assertEqual(old["control"], rows["control"])
            context.Process.return_value.kill.assert_called_once()
            receiver.poll.assert_called_once_with(2)

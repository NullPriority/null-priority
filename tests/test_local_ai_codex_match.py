"""The explicit comparator uses fake opponents in all automated tests."""

import asyncio
from collections import Counter
from contextlib import redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase
from unittest.mock import Mock, patch

from common import DB_PATH
from quorune import CardDatabase
from scripts.local_ai_arena import LIMITS, schedule, score, uncertainty
from scripts.local_ai_codex_match import (
    EFFORT, MODEL, Opponents, _check_terminal, _local_view, _public_plays, approved_home, compare, deck_pool, local_factory, main,
    require_model, source_receipts, starting_lists,
)
from scripts.local_ai_eval import Trial, offline, prepare


class PairedArenaTests(TestCase):
    @staticmethod
    def row(spec, outcome="win"):
        mine = spec["side"]
        other = "A" if mine == "B" else "B"
        return dict(seed=spec["seed"], indices=spec["pair"], first_player="A", limits=LIMITS,
                    decks={s: f"private-name-{idx}" for s, idx in zip("AB", spec["pair"])},
                    pool="final", controllers={mine: "next", other: "codex"}, model=MODEL, effort=EFFORT,
                    outcome="win" if outcome == "loss" else outcome,
                    winner={"win": mine, "loss": other}.get(outcome), accepted={"A": 3, "B": 2},
                    sources={"policy": "one"}, catalog_verified=True, catalog_metadata="db",
                    combat_integrity={"violations": 0, "steps": 4},
                    codex=dict(attempts=2, usage_reports=2, attempts_by_seat={other: 2},
                               reported_tokens={"totalTokens": 100, "cachedInputTokens": 65}),
                    local=dict(timings_ms={"pilot:" + mine: [1, 2]}, calls=2), public_moves=["private-placeholder"])

    def test_plan_is_balanced_reverses_policy_and_repeats_four_matchups(self):
        plan = list(schedule("final"))
        self.assertEqual(64, len(plan))
        self.assertEqual(8, len(list(schedule("development"))))
        self.assertEqual(Counter({i: 8 for i in range(8)}), Counter(g["local"] for g in plan))
        self.assertEqual(Counter({2: 24, 4: 4}), Counter(Counter(g["matchup"] for g in plan).values()))
        self.assertEqual(32, len(set(g["seed"] for g in plan)))
        for left, right in zip(plan[::2], plan[1::2], strict=True):
            self.assertEqual((left["pair"], left["seed"]), (right["pair"], right["seed"]))
            self.assertNotEqual(left["side"], right["side"])

    def test_integrity_check_runs_only_for_terminal_receipts_and_keeps_only_counts(self):
        session = Mock()
        session.state.events = ["private event"]
        candidate = {"steps": 2, "violations": 1, "private": ["do not include"]}
        with patch("scripts.local_ai_eval.combat_integrity", return_value=candidate) as check:
            self.assertEqual({"outcome": "timeout"}, _check_terminal(session, {"outcome": "timeout"}))
            check.assert_not_called()
            for outcome, winner in (("win", "A"), ("draw", None)):
                original = {"outcome": outcome, "winner": winner}
                quarantined = _check_terminal(session, original)
                self.assertEqual({"outcome": "combat_integrity_failure", "winner": winner,
                                  "combat_integrity": {"steps": 2, "violations": 1}}, quarantined)
                self.assertEqual(outcome, original["outcome"])
                check.assert_called_with(session.state.events)
            check.return_value = {"steps": 4, "violations": 0}
            self.assertEqual("win", _check_terminal(session, {"outcome": "win"})["outcome"])

    def test_duplicate_damage_disqualifies_both_views_of_the_matched_deal(self):
        first, second, *_ = schedule("final")
        left, right = self.row(first), self.row(second)
        left["combat_integrity"]["violations"] = 1
        for reported in ("combat_integrity_failure", "win"):
            left["outcome"] = reported
            result = score("final", {0: left, 1: right})
            self.assertEqual(1, result["all_receipts"]["incomplete"])
            self.assertEqual(0, result["complete_pairs"]["terminal"])
            self.assertEqual(1, result["totals"]["combat_violations"])
            self.assertFalse(result["checks"]["combat_integrity"])

    def test_partial_pairs_are_reported_but_never_scored_as_paired_wins(self):
        plan = list(schedule("final"))
        results = {0: self.row(plan[0]), 1: self.row(plan[1], "timeout"),
                   2: self.row(plan[2], "draw"), 3: self.row(plan[3], "loss")}
        report = score("final", results)
        self.assertEqual((1, 1, 1, 1), tuple(report["all_receipts"][k] for k in ("won", "lost", "draw", "incomplete")))
        self.assertEqual((0, 1, 1), tuple(report["complete_pairs"][k] for k in ("won", "lost", "draw")))
        self.assertFalse(report["meets_engineering_target"] or report["matchup_interval_above_half"])
        self.assertEqual(140, report["uncached_including_output"])
        self.assertNotIn("private-", json.dumps(report))

    def test_cross_seat_or_changed_source_never_scores(self):
        plan = list(schedule("final"))
        for key, value in (("seed", 1), ("sources", {"policy": "changed"}), ("effort", "high"),
                           ("controllers", {"A": "next", "B": "codex"}), ("model", "other"),
                           ("codex", {"attempts": 1, "attempts_by_seat": {"B": 1}})):
            wrong = self.row(plan[1])
            wrong[key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                score("final", {0: self.row(plan[0]), 1: wrong})

    def test_clustering_preserves_repeated_pairings_and_reports_confidence_separately(self):
        plan = list(schedule("final"))
        rows = [{**g, "grade": "win" if g["side"] == "A" else "loss"} for g in plan]
        stats = uncertainty(rows, "matchup", repeats=100)
        self.assertEqual((28, 28, 1, [.5, .5]),
                         tuple(stats[k] for k in ("clusters", "tied", "one_sided_sign_p", "bootstrap95")))
        self.assertEqual(32, uncertainty(rows, "deal", repeats=100)["clusters"])
        games = {g["index"]: self.row(g) for g in plan}
        result = score("final", games)
        self.assertTrue(result["meets_engineering_target"] and result["matchup_interval_above_half"])
        games[4]["rejected"] = {"pilot:A": 1}
        self.assertFalse(score("final", games)["meets_engineering_target"])


class ComparatorTests(TestCase):
    def test_explicit_live_opt_in_and_exact_model(self):
        self.assertEqual(("gpt-6.3-astra", "low"), (MODEL, EFFORT))
        with redirect_stderr(StringIO()), patch("scripts.local_ai_codex_match.run") as run:
            for args in ([], ["--play", "--calls", "0"], ["--play", "--codex", "AB"],
                         ["--play", "--codex", "AA"], ["--play", "--codex", "D"]):
                with self.assertRaises(SystemExit):
                    main(args)
            run.assert_not_called()
        for rows in ([], [{"id": MODEL, "reasoning_efforts": ["medium"]}],
                     [{"id": "other", "reasoning_efforts": ["low"]}]):
            with self.assertRaises(RuntimeError):
                require_model(rows)
        require_model([{"id": MODEL, "reasoning_efforts": ["low", "medium"]}])

    def test_receipt_distinguishes_same_named_modules_and_uses_no_system_paths(self):
        receipts = source_receipts("demo")
        self.assertNotEqual(receipts["quorune/local_ai.py"], receipts["server/local_ai.py"])
        self.assertIn("quorune/local_ai_features.py", receipts)
        for path in ("quorune/projection_objects.py", "quorune/selection/public_choice.py",
                     "quorune/conditional_exile_return.py", "quorune/state_based_execution.py",
                     "quorune/rules/casting/affordable_x.py", "quorune/rules/casting/source_placement.py"):
            self.assertIn(path, receipts)
        self.assertIn("scripts/local_ai_codex_match.py", receipts)
        self.assertNotIn("examples/local-ai-challengers.json", receipts)
        self.assertTrue(all(not Path(path).is_absolute() and len(digest) == 64
                            for path, digest in receipts.items()))

    def test_split_selection_excludes_sealed_opponents_from_development(self):
        roster = [{"name": f"deck-{i}", "split": "tune" if i < 4 else "final"} for i in range(12)]
        with patch("scripts.local_ai_codex_match.read_json", side_effect=[roster, [{"name": "demo"}],
                                                                       [{"name": "early"}], roster, roster[1:]]):
            development = deck_pool("development")
            self.assertEqual(["demo", "early", "deck-0", "deck-1", "deck-2", "deck-3"],
                             [d["name"] for d in development])
            self.assertEqual(roster[4:], deck_pool("final"))
            with self.assertRaises(ValueError):
                deck_pool("development")
            with self.assertRaises(ValueError):
                deck_pool("typo")

    def test_spectator_diagnostics_only_include_public_plays(self):
        class Public:
            async def public_events(self, *, after, limit):
                if not after:
                    return {"events": [
                        {"id": 1, "actor": "B", "code": "card.draw", "summary": "secret"},
                        {"id": 2, "actor": "A", "code": "stack.cast", "summary": "Public spell",
                         "source": {"private": "hidden"}, "detail": "more"},
                    ], "has_more": True, "next_after": 2}
                if after != 2:
                    raise AssertionError("Wrong event cursor")
                return {"events": [
                    {"id": 3, "actor": "C", "code": "stack.activate", "summary": "debug", "importance": "debug"},
                    {"id": 4, "actor": "other", "code": "turn.begin", "summary": "Next"},
                ], "has_more": False, "next_after": 4}

        rows = []
        cursor = asyncio.run(_public_plays(Public(), 0, rows))
        self.assertEqual(4, cursor)
        self.assertEqual([{"action": "stack.cast", "event": 2, "seat": "A", "summary": "Public spell"},
                          {"action": "turn.begin", "event": 4, "seat": None, "summary": "Next"}], rows)

    def test_profiles_are_bound_to_a_single_local_seat_and_never_sent_to_an_opponent(self):
        requested = []
        def lookup(seat):
            requested.append(seat)
            return {"commanders": ["test-" + seat], "main": [("basic-" + seat, 99)]}

        def builder(_db, _semantics, resolve):
            def apply(view):
                view["profile"] = resolve(view["test_seat"])
            return apply

        timings = {}
        with patch("quorune.local_ai_profile.profiled_enricher", side_effect=builder) as construct:
            _local_view(None, None, {"B"}, None, {})
            construct.assert_not_called()
            enrich = _local_view(None, None, {"A", "C"}, lookup, timings)
            self.assertEqual(2, construct.call_count)
            for owner in ("A", "C"):
                view = {"principal": "pilot:" + owner, "test_seat": owner}
                enrich(view)
                self.assertEqual(["test-" + owner], view["profile"]["commanders"])
                self.assertIn("first_enrichment_ms", timings[owner])
            for other in ("B", "C"):
                with self.assertRaises(ValueError):
                    enrich({"principal": "pilot:A", "test_seat": other})
            with self.assertRaises(ValueError):
                enrich({"principal": "pilot:B", "test_seat": "A"})
        self.assertEqual(["A", "C"], requested)
        self.assertNotIn("basic-", json.dumps(timings))

    def test_changed_or_missing_instructions_refuse_the_launch(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {
            "CODEX_HOME": folder, "QUORUNE_CODEX_PILOT_AGENTS_SHA256": "0" * 64,
        }):
            with self.assertRaises(RuntimeError):
                approved_home()
            (Path(folder) / "AGENTS.md").write_text("Changed fixture", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                approved_home()

    def test_no_wrong_effort_other_seat_or_extra_call_can_reach_provider(self):
        request = dict(model=MODEL, reasoning_effort=EFFORT, ultrafast=False, conversation=("game", "B", 0),
                       thread_id=None, prompt="fixture", schema={})
        for change in ({"model": "other"}, {"reasoning_effort": "medium"}, {"ultrafast": True},
                       {"conversation": ("game", "A", 0)}, {"thread_id": "foreign"}):
            gate = Opponents(Mock(), "game", {"B": {}}, 1, monotonic() + 5, lambda: None)
            gate.reserve("game", "B")
            with self.assertRaises(ValueError):
                gate.choose(**(request | change))
            gate.provider.choose.assert_not_called()
        gate = Opponents(Mock(), "game", {"B": {}, "C": {}}, 1, monotonic() + 5, lambda: None)
        gate.provider.choose.side_effect = RuntimeError("Synthetic provider failure")
        gate.reserve("game", "B")
        with self.assertRaises(RuntimeError):
            gate.choose(**request)
        self.assertIsNone(gate.reserve("game", "C"))
        with self.assertRaises(RuntimeError):
            gate.choose(**request)
        self.assertEqual(1, gate.provider.choose.call_count)

    def test_context_rotation_and_cumulative_usage_do_not_leak_or_double_count(self):
        from server.admin_dashboard import PILOT_CONTEXT_LIMIT

        gate = Opponents(Mock(), "game", {"B": {}, "C": {}}, 8, monotonic() + 5, lambda: None)
        self.assertEqual((None, 1, False, 0), gate.reserve("game", "B"))
        gate.remember("game", "B", "private-chat", 1, 0)
        for tokens in (7, 12):
            gate.usage(("game", "B", 0), "private-chat", {"totalTokens": tokens}, 500,
                       model=MODEL, effort=EFFORT, fast=False, kind="game", context_size=PILOT_CONTEXT_LIMIT)
        self.assertEqual((None, 2, False, 1), gate.reserve("game", "B"))
        self.assertEqual((None, 1, False, 0), gate.reserve("game", "C"))
        self.assertEqual({"totalTokens": 12}, gate.metrics()["reported_tokens"])
        self.assertEqual({"totalTokens": 12}, gate.metrics()["by_seat"]["B"]["reported_tokens"])
        self.assertIsNone(gate.metrics()["by_seat"]["C"]["reported_tokens"])
        self.assertNotIn("private-chat", json.dumps(gate.metrics()))

    def test_real_actor_keeps_three_opponent_views_isolated_and_stops_at_the_table_budget(self):
        class Fake:
            def __init__(self):
                self.projections = []

            def choose(self, **request):
                frame = json.loads(request["prompt"].splitlines()[-1])
                seat = frame["seat"]
                players = frame["game"]["players"]
                if "deck_profile" in frame or "deck_profile" in frame["game"]:
                    raise AssertionError("Local profile leaked into the model frame")
                self.projections.append((
                    seat, request["conversation"][1], request["model"], request["reasoning_effort"],
                    {s for s, row in players.items() if "hand" in row},
                    frame.get("starting_deck"), "cap" in frame, frame.get("advisory_profile"),
                ))
                index = next(row["action_index"] for row in frame["offers"] if row["action"] in {"keep", "pass"})
                thread = "private-thread-" + seat
                self.usage_sink(request["conversation"], thread, {"totalTokens": 7}, 500,
                                model=MODEL, effort=EFFORT, fast=False, kind="game")
                return {"action_index": index, "choices_json": "{}"}, thread

        decks = {s: {"list": f"{99-i} Swamp\n{i} Forest", "commander": "Yargle and Multani", "name": s}
                 for i, s in enumerate("ABCD", 1)}
        attempts = []
        provider = Fake()
        with CardDatabase(DB_PATH) as db:
            with offline(attempts):
                session = prepare(db, Trial(17, "strategist", decks, DB_PATH, 100))
                lists = starting_lists(db, decks, "BCD")
                own = starting_lists(db, decks, "A")
            requested = []

            def local_list(seat):
                requested.append(seat)
                return own[seat]

            opponents = Opponents(provider, session.state.game_id, lists, 3, monotonic() + 45, lambda: None)
            result = asyncio.run(compare(
                session, {"A"}, local_factory("next"), opponents, starting_list=local_list,
                turns=10, decisions=100, checkpoint=lambda _: None,
            ))
        self.assertEqual(["A"], requested)
        self.assertEqual({"A"}, set(result["local"]["profile"]))
        self.assertIn("first_enrichment_ms", result["local"]["profile"]["A"])
        self.assertEqual([], attempts)
        self.assertNotIn("public_moves", result)
        self.assertGreater(result["local"]["calls"], 0)
        self.assertEqual({"pilot:A"}, set(result["local"]["timings_ms"]))
        self.assertEqual("call_limit", result["outcome"], result)
        self.assertEqual(3, result["codex"]["attempts"])
        self.assertEqual(21, result["codex"]["reported_tokens"]["totalTokens"])
        self.assertEqual({s: 1 for s in "BCD"}, result["codex"]["attempts_by_seat"])
        self.assertEqual(set("BCD"), {p[0] for p in provider.projections})
        for seat, actual, model, effort, visible, deck, capability, plan in provider.projections:
            self.assertEqual((seat, MODEL, EFFORT, {seat}, False, ""), (actual, model, effort, visible, capability, plan))
            count = "ABCD".index(seat) + 1
            self.assertEqual({"commanders": ["Yargle and Multani"],
                              "main": [["Forest", count], ["Swamp", 99-count]]}, deck)
        for secret in ("private-thread", "Swamp", "Yargle", "choices_json"):
            self.assertNotIn(secret, json.dumps(result))

    def _exercise_pause(self, *, invalid, calls=10, resumes=2, transport=False):
        from server.codex_pilot_provider import CodexPilotProviderError

        class Fake:
            def __init__(self):
                self.trace = []
                self.retirements = 0

            def retire_game(self, _game):
                self.retirements += 1

            def choose(self, **request):
                frame = json.loads(request["prompt"].splitlines()[-1])
                generation = request["conversation"][2]
                self.trace.append((generation, frame["revision"], frame["decision_kind"]))
                if transport:
                    raise CodexPilotProviderError("Synthetic failure", stage="turn/start", kind="transport")
                choice = next((row["action_index"] for row in frame["offers"] if row["action"] == "keep"), 0)
                raw = '{"not_delegated":"private-answer"}' if len(self.trace) <= invalid else "{}"
                return {"action_index": choice, "choices_json": raw}, f"private-thread-{generation}"

        decks = {s: {"list": "99 Swamp", "commander": "Yargle and Multani", "name": s} for s in "AB"}
        provider = Fake()
        with CardDatabase(DB_PATH) as db:
            with offline([]):
                session = prepare(db, Trial(17, "strategist", decks, DB_PATH, 100))
            opponents = Opponents(provider, session.state.game_id, {"B": {}}, calls, monotonic() + 45,
                                  lambda: None, schema_resumes=resumes)
            row = asyncio.run(compare(
                session, {"A"}, local_factory("strategist"), opponents,
                turns=10, decisions=100, checkpoint=lambda _: None,
            ))
        self.assertNotIn("private-answer", json.dumps(row))
        self.assertNotIn("private-thread", json.dumps(row))
        self.assertEqual(len(provider.trace), row["codex"]["attempts"])
        self.assertEqual(provider.retirements, row["codex"]["schema_resumptions"])
        return row, provider.trace

    def test_native_schema_pause_gets_one_fresh_thread_and_an_unchanged_decision(self):
        row, trace = self._exercise_pause(invalid=3, calls=4)
        self.assertEqual("call_limit", row["outcome"], row)
        self.assertEqual([0, 0, 1, 2], [generation for generation, _, _ in trace])
        self.assertEqual(1, len({revision for _, revision, _ in trace}))
        self.assertTrue(row["accepted"]["pilot:B"])
        self.assertEqual({}, row["rejected"])
        self.assertEqual({"B/mulligan.declare/invalid_choices": 3}, row["codex"]["schema_rejections"])
        self.assertEqual([{"seat": "B", "revision": trace[0][1], "family": "mulligan.declare",
                           "category": "invalid_choices", "resumed": True}], row["codex"]["schema_pauses"])

    def test_same_pause_never_repeats_or_turns_into_a_win(self):
        row, trace = self._exercise_pause(invalid=10)
        self.assertEqual("codex_pause", row["outcome"], row)
        self.assertIsNone(row["winner"])
        self.assertEqual(6, len(trace))
        self.assertEqual(1, row["codex"]["schema_resumptions"])
        self.assertEqual([True, False], [event["resumed"] for event in row["codex"]["schema_pauses"]])

    def test_provider_errors_disabled_resumes_and_spent_call_budgets_never_restart(self):
        for options in ({"transport": True}, {"resumes": 0}, {"calls": 3}):
            with self.subTest(**options):
                row, trace = self._exercise_pause(invalid=10, **options)
                self.assertEqual("codex_pause", row["outcome"], row)
                self.assertEqual(3, len(trace))
                self.assertEqual(0, row["codex"]["schema_resumptions"])
                if options.get("transport"):
                    self.assertEqual([], row["codex"]["schema_pauses"])

"""Independent information, execution and scoring contracts for the challenger."""
from copy import deepcopy
from random import getstate
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from common import load_assets, make_session
from native_database_fixture import native_database_teardown
from quorune.local_ai import LocalPilot, NoLegalResponse
from quorune.local_ai_next import NextPilot
from quorune.pilot import PilotMemory
from quorune.record_checkpoint import authoritative_state_hash
from scripts.local_ai_eval import offline
from scripts.local_ai_next_challenge import (
    InvalidAnswer, Lines, Scenario, Table, achieved, evaluate, fingerprint, inputs, neutral,
    paired, raw_fingerprint, reply_for, setup, summary, visible_ids,
)
from scripts.local_ai_rubric import Frame, cast
from scripts.local_ai_transfer_challenge import resist
from test_local_ai import decision


def observed(pilot, packet, request, memory):
    """Capture each candidate and parameter branch without substituting another scorer."""
    ranked = []
    method = "_single" if hasattr(pilot.scorer, "_single") else "score"
    score = getattr(pilot.scorer, method)

    def record(board, candidate):
        result = score(board, candidate)
        ranked.append((candidate.action["id"], deepcopy(candidate.choices), tuple(result)))
        return result

    original = deepcopy((packet, request))
    with patch.object(pilot.scorer, method, side_effect=record):
        reply = pilot.decide(packet, request, memory)
    reply.validate()
    if (packet, request) != original:
        raise AssertionError("A hypothetical branch changed its caller's input")
    if reply.action_id not in {row["id"] for row in request["legal_actions"]}:
        raise AssertionError("Unissued answer")
    metrics = {k: pilot.last_metrics.get(k) for k in (
        "candidates", "expansions", "planned", "forecasts", "plans", "fallback",
        "budget_exhausted", "combat_nodes", "combat_pruned", "reason",
        "alternatives", "refinements", "refinement_pruned",
    )}
    return reply, ranked, metrics


class SeatBoundaryTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.left, cls.right = load_assets()
        cls.rules = {}

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def table(self):
        session = make_session(self.db, self.left, self.right, players=4, seed=1934,
                               prepared_rules_by_players=self.rules)
        return Table(session, "ABCD", 0)

    def test_rated_cursor_gets_all_opening_definitions_despite_witness_reads(self):
        def arrange(t):
            t.hand(0, "UR", "Abrade", "Arcane Signet", "Island")
            t.cards(1, "Birds of Paradise")
            t.start()
            # Setup may inspect the menu more than once when proving a continuation.
            t.packet()
            t.packet()
            return Lines(())

        lab = SimpleNamespace(open=lambda *_: self.table())
        table, _ = setup(lab, Scenario("test", "main", "eliminate", arrange), 4, 0)
        first = table.packet()
        digest = raw_fingerprint(first)
        projected, decision = inputs(table, first)
        definitions = {c["cid"]: c for c in projected["defs"]}
        visible = visible_ids(first)
        self.assertGreaterEqual(len(visible), 6)
        self.assertTrue(visible.issubset(definitions))
        self.assertTrue(all("effects" in definitions[cid] for cid in visible))
        self.assertEqual(digest, raw_fingerprint(first))
        land = next(a for a in decision["legal_actions"] if a["action"] == "play_land")
        table.submit((land["id"], {}), first)
        followup = table.packet()
        self.assertTrue(visible_ids(followup).issubset(table.released))
        self.assertFalse(table.released.isdisjoint(visible))

    def test_rated_cursor_rejects_missing_initial_definitions(self):
        table = self.table()
        table.hand(0, "", "Island")
        table.start()
        table.seat_solver()
        incomplete = {**table.packet(), "defs": []}
        table.seat_solver()
        with patch.object(type(table.session), "packet", return_value=incomplete):
            with self.assertRaisesRegex(RuntimeError, "no released definition"):
                table.packet()

    def test_hidden_worlds_leave_priority_candidates_planning_and_recovery_unchanged(self):
        attempts = []
        with offline(attempts):
            table = self.table()
            table.hand(0, "UR", "Abrade", "Arcane Signet", "Lightning Greaves")
            table.cards(1, "Birds of Paradise")
            table.cards(2, "Arcane Signet")
            table.cards(3, "Gravecrawler")
            for seat, card in enumerate(("Mystic Remora", "Force of Negation", "Entomb"), 1):
                table.hand(seat, "", card)
            table.start()

            def project(key):
                packet = table.session.packet("pilot:A", full=True, cursor_key=key)
                self.assertEqual(packet["decision"]["kind"], "priority")
                public = inputs(table, packet)
                self.assertNotIn("cap", public[1])
                for rival in "BCD":
                    self.assertNotIn("hand", public[0]["state"]["players"][rival])
                self.assertFalse(any("library" in p for p in public[0]["state"]["players"].values()))
                return public

            original = project("visible-original")
            # Neither the actor's unknown draws nor the identities in any of
            # three opponent hands are observable. Keep public counts fixed.
            table.player(0).zones["library"].reverse()
            for seat in "BCD":
                p = table.state.players[seat]
                hand, library = p.zones["hand"], p.zones["library"]
                cards = table.state.cards
                self.assertNotEqual(cards[hand[0]].oracle_id, cards[library[-1]].oracle_id)
                hand[0], library[-1] = library[-1], hand[0]
                cards[hand[0]].zone, cards[hand[0]].known_to = "hand", [seat]
                cards[library[-1]].zone, cards[library[-1]].known_to = "library", []
                library.reverse()
            alternative = project("visible-alternative")
            self.assertEqual(original, alternative)
            state, rng = authoritative_state_hash(table.state), getstate()
            for factory in (LocalPilot, NextPilot):
                for budget in (4096, 1):
                    results = []
                    for packet, request in (deepcopy(original), deepcopy(alternative)):
                        pilot = factory(milliseconds=3000, max_expansions=budget)
                        memory = PilotMemory()
                        first = observed(pilot, packet, request, memory)
                        retry = observed(pilot, {**packet, "retry": {"attempt": 2, "error": "rejected"}},
                                         request, memory)
                        self.assertEqual(retry[0].action_id, "pass")
                        self.assertTrue(retry[0].automatic_fallback)
                        if budget == 4096:
                            self.assertGreaterEqual(len(first[1]), 3)
                            if factory is NextPilot:
                                self.assertGreater(first[2]["forecasts"], 0)
                        else:
                            self.assertTrue(first[2]["budget_exhausted"])
                        results.append((first, retry, memory.to_dict()))
                    self.assertEqual(*results)
            self.assertEqual(authoritative_state_hash(table.state), state)
            self.assertEqual(getstate(), rng)
        self.assertEqual(attempts, [])

    def test_duplicate_receipt_stale_capability_and_replanning_after_board_changes(self):
        t = self.table()
        t.hand(0, "", "Mountain", "Island")
        t.start()
        pilot = NextPilot()
        memory = PilotMemory()
        opening = t.packet()
        reply = observed(pilot, *inputs(t, opening), memory)[0]
        self.assertTrue(reply.action_id.startswith("play-land:"))
        move = reply.action_id, reply.choices
        t.submit(move, opening)
        committed = authoritative_state_hash(t.state)
        t.index -= 1  # Simulate retry of exactly the same command ID and envelope.
        t.submit(move, opening)
        self.assertEqual(authoritative_state_hash(t.state), committed)
        with self.assertRaisesRegex(InvalidAnswer, "stale_decision|stale_view"):
            t.submit(move, opening)  # The same expired request with a new command ID.
        self.assertEqual(authoritative_state_hash(t.state), committed)
        updated = t.packet()
        self.assertNotEqual(opening["decision"]["id"], updated["decision"]["id"])
        fresh = observed(pilot, *inputs(t, updated), memory)[0]
        self.assertNotEqual(fresh.action_id, reply.action_id)
        t.submit((fresh.action_id, fresh.choices), updated)

    def test_block_search_has_identical_domains_under_hidden_card_changes(self):
        t = self.table()
        attackers = t.cards(0, "Goblin Engineer", "Goblin Welder")
        t.cards(1, "Lotus Cobra", "Bloom Tender")
        t.hand(0, "", "Force of Negation")
        t.attack(1, *attackers)
        # The active player must pass before blockers can be issued.
        for _ in range(8):
            if t.state.pending_decision.kind != "priority":
                break
            t.submit(("pass", {}))
        self.assertEqual(t.state.pending_decision.kind, "combat.blockers")

        def see(key):
            packet = t.session.packet("pilot:B", full=True, cursor_key=key)
            return inputs(t, packet)

        first = see("blocking-initial")
        player = t.player(0)
        hand, library = player.zones["hand"], player.zones["library"]
        hand[0], library[-1] = library[-1], hand[0]
        t.state.cards[hand[0]].zone, t.state.cards[hand[0]].known_to = "hand", ["A"]
        t.state.cards[library[-1]].zone, t.state.cards[library[-1]].known_to = "library", []
        second = see("blocking-hidden")
        self.assertEqual(first, second)
        before = authoritative_state_hash(t.state)
        a, b = [observed(NextPilot(milliseconds=3000), *payload, PilotMemory()) for payload in (first, second)]
        self.assertEqual(a, b)
        self.assertGreater(a[2]["combat_nodes"], 0)
        self.assertEqual(authoritative_state_hash(t.state), before)
        t.submit((a[0].action_id, a[0].choices))


class ContinuationTests(TestCase):
    @staticmethod
    def frame(shift=0, game="match"):
        f = Frame(shift, False, 4)
        f.mana("R")
        f.players[f.rival]["life"] = 2
        burn = f.spell("R", {"damage": 3}, [f.rival])
        q = f.question("private", "contract", "role transfer", [cast(burn, f.rival)])
        q.observation["state"]["game"]["id"] = game
        return q

    def test_private_definitions_and_rejections_do_not_follow_a_principal_or_a_game(self):
        for shift, game in ((1, "match"), (0, "another")):
            pilot = NextPilot()
            old = self.frame()
            old.observation["defs"].append({"cid": "deadbeef", "n": "Only visible at the old seat"})
            old.observation["events"] = [{"id": 91, "c": "land.play", "a": "D"}]
            remembered = PilotMemory(text="Acting seat only")
            observed(pilot, old.observation, old.decision, remembered)
            observed(pilot, {**old.observation, "retry": {"attempt": 2}}, old.decision, remembered)
            self.assertTrue(pilot.history.rejected)
            self.assertIn("deadbeef", pilot.history.definitions)
            current = self.frame(shift, game)
            expected = observed(NextPilot(), current.observation, current.decision, PilotMemory())
            actual = observed(pilot, current.observation, current.decision, PilotMemory())
            self.assertEqual(expected, actual)
            self.assertNotIn("deadbeef", pilot.history.definitions)
            self.assertFalse(pilot.history.rejected)
            self.assertFalse(pilot.history.activity)
            self.assertIsNone(pilot.scorer.board)

    def test_stale_delta_rejected_and_mandatory_followup_rebuilt_even_with_same_action_id(self):
        q = self.frame()
        pilot, memory = NextPilot(), PilotMemory()
        opening = decision("choice.apnap", ["choose"], prompt="Choose cards to discard.",
                           count=1, options=["A2"], prior_public_choices={})
        prior = observed(pilot, q.observation, opening, memory)[0]
        self.assertEqual(prior.choices, {"cards": ["A2"]})
        request = decision("choice.apnap", ["choose"], prompt="Choose cards to discard.",
                           count=2, options=["A3", "A4"], prior_public_choices={})
        request["id"] = "d2"
        delta = {"principal": "pilot:A", "base": "unknown", "view": "v2", "mode": "delta",
                 "patch": [{"op": "replace", "path": "/players/A/hand", "value": [{"id": "A3"}, {"id": "A4"}]},
                           {"op": "replace", "path": "/players/A/hand_n", "value": 2}]}
        with self.assertRaises(ValueError):
            pilot.decide(delta, request, memory)
        delta["base"] = q.observation["view"]
        with self.assertRaises(ValueError):
            pilot.decide({**delta, "principal": "pilot:B"}, request, memory)
        current = observed(pilot, delta, request, memory)[0]
        self.assertEqual(current.action_id, prior.action_id)
        self.assertCountEqual(current.choices["cards"], ["A3", "A4"])

    def test_cancellation_during_ranking_and_terminal_observations_return_no_move(self):
        q = self.frame()
        stop = False
        pilot = NextPilot(cancelled=lambda: stop)
        original = pilot.scorer.score

        def cancel(board, candidate):
            nonlocal stop
            stop = True
            return original(board, candidate)

        with patch.object(pilot.scorer, "score", side_effect=cancel), self.assertRaises(InterruptedError):
            pilot.decide(q.observation, q.decision, PilotMemory())
        self.assertIsNone(pilot.scorer.board)
        q.observation["state"]["game"]["over"] = True
        with self.assertRaises(NoLegalResponse):
            NextPilot().decide(q.observation, q.decision, PilotMemory())


class ChallengeContractTests(TestCase):
    def test_lock_checks_precede_policy_invocation(self):
        db = SimpleNamespace(metadata=lambda: {"version": "other"})
        with self.assertRaisesRegex(RuntimeError, "drift"):
            evaluate(SimpleNamespace(db=db), {"signature": {}}, None, candidate=True)
        question = ContinuationTests.frame()
        mark = fingerprint(question.observation, question.decision)
        clone = deepcopy(question.observation)
        clone["state"]["game"]["id"] = "another_uuid"
        clone["view"] = "unrelated_hash"
        self.assertEqual(fingerprint(clone, question.decision), mark)
        clone["state"]["players"]["A"]["life"] += 1
        self.assertNotEqual(fingerprint(clone, question.decision), mark)

    def test_achievement_uses_the_resolved_state_not_a_specific_answer(self):
        world = SimpleNamespace(
            state=SimpleNamespace(draw=False, game_over=False, winner=None, players={
                s: SimpleNamespace(in_game=s != "C") for s in "ABCD"
            }), hero="A", roles="ABCD",
        )
        world.player = lambda index: world.state.players["ABCD"[index]]
        self.assertTrue(achieved(world, SimpleNamespace(goal="eliminate")))
        self.assertFalse(achieved(world, SimpleNamespace(goal="win")))
        world.state.players["A"].in_game = False
        self.assertFalse(achieved(world, SimpleNamespace(goal="eliminate")))
        with self.assertRaises(RuntimeError):
            neutral({"kind": "semantic.choice", "allow": ["choose"]})

    def test_response_uses_only_a_detached_opposing_view(self):
        received = []

        def respond(view):
            received.append((view["principal"], "cap" in view["decision"]))
            view["state"]["players"].clear()
            return None

        world = SimpleNamespace(hero="A")
        case = Scenario("respond", "stack", "survive", lambda _: Lines(()), opposition=respond)
        packet = {"principal": "pilot:B", "state": {"players": {"A": {}, "B": {}}},
                  "decision": {"actor": "B", "kind": "priority", "cap": "private", "allow": ["pass"]}}
        self.assertEqual(reply_for(world, case, packet), ("pass", {}))
        self.assertEqual(received, [("pilot:B", False)])
        self.assertIn("cap", packet["decision"])
        self.assertIn("A", packet["state"]["players"])
        packet["decision"]["actor"] = "A"
        reply_for(world, case, packet)
        self.assertEqual(len(received), 1)

    def test_scenario_response_respects_the_current_public_domains(self):
        view = {
            "state": {"players": {"A": {"bf": [
                {"id": "tiny", "p": 1}, {"id": "big", "p": 5}, {"id": "illegal", "p": 20},
            ]}}},
            "decision": {"kind": "combat.blockers", "ctx": {
                "legal_blocks": {"first": ["tiny", "big"], "second": ["big", "tiny"], "third": []}
            }},
        }
        saved = deepcopy(view)
        self.assertEqual(resist(view), ("block", {"blocks": {"first": "big", "second": "tiny"}}))
        self.assertEqual(saved, view)
        for can_pay in (False, True):
            view["decision"] = {"kind": "semantic.choice", "ctx": {
                "operation": "counter_unless_pay", "payable": can_pay,
            }}
            self.assertEqual(resist(view), ("choose", {"pay": can_pay}))
        view["decision"]["ctx"]["operation"] = "different_option"
        self.assertIsNone(resist(view))

    def test_neutral_trigger_order_is_the_issued_order(self):
        request = {"kind": "trigger.order", "legal_actions": [
            {"id": "order", "form": {"fields": [
                {"name": "triggers", "options": [{"value": "later"}, {"value": "earlier"}]},
            ]}}
        ]}
        self.assertEqual(neutral(request), ("order", {"triggers": ["later", "earlier"]}))

    def test_private_preview_is_part_of_visible_coverage(self):
        packet = {"state": {"players": {"A": {"hand": [{"cid": "abc"}]}}},
                  "decision": {"ctx": {"preview_cards": [{"cid": "def"}, {"id": "anonymous"}]}}}
        self.assertEqual(visible_ids(packet), {"abc", "def"})
        self.assertEqual(visible_ids({**packet, "decision": {"ctx": None}}), {"abc"})

    def test_condition_requires_survival_even_when_the_table_satisfies_it(self):
        table = SimpleNamespace(player=lambda i: SimpleNamespace(in_game=True), state=SimpleNamespace(draw=False))
        case = Scenario("value", "main", lambda _: True, lambda _: Lines(()))
        self.assertTrue(achieved(table, case))
        table.state.draw = True
        self.assertFalse(achieved(table, case))
        table.state.draw = False
        table.player = lambda i: SimpleNamespace(in_game=False)
        self.assertFalse(achieved(table, case))

    def test_pairing_retains_errors_and_never_counts_permutations_as_distinct_positions(self):
        rows = [dict(scenario=1, seats=2, shift=s, reverse=r, grade=g, band="sample", calls=[])
                for s, r, g in ((0, False, "met"), (0, True, "missed"), (1, False, "engine"), (1, True, "invalid"))]
        counts = summary(rows)
        self.assertEqual(counts["complete_positions"], 1)
        self.assertEqual(counts["always_met"], 0)
        self.assertEqual(counts["order_sensitive"], 1)
        self.assertEqual(counts["seat_sensitive"], 1)
        reference = [{**row, "grade": "missed"} for row in rows]
        self.assertEqual(paired(reference, rows)["next_only"], 1)
        with self.assertRaises(ValueError):
            paired(reference, list(reversed(rows)))

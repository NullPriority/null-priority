"""Private search inspection, simultaneous snapshots and committed events."""

import json
import unittest
from unittest.mock import patch

import test_conditional_search_placement as conditional
import test_target_pair_private_search as targeted
from quorune.record import authoritative_state_hash


class SearchWindowTests(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_apnap_preserves_private_windows_across_checkpoint(self):
        driver = self.fixture(targeted.TargetPairPrivateLibrarySearchTests)
        game, source, found = driver.scene(70123242)
        driver.prepare_cast(game)
        driver.cast_for(game, "A", source, ["C", "A"])
        driver.resolve(game)
        views = game.state.pending_decision.continuation["private_round_windows"]
        self.assertEqual(["A", "C"], list(views))
        for seat in "AC":
            self.assertEqual([game.state.cards[oid].ref for oid in game.state.players[seat].zones["library"]],
                             [row[2] for row in views[seat]])
        for seat in "ABD":
            self.assertNotIn(found["C"].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.assertIn(found["A"].ref, driver.looks(game, actor="A"))
        driver.rejects(game, "A", {"action_id": "choose", "search_cards": [found["C"].ref]})
        game = driver.replay(game, load=True)
        driver.chooses(game, "A", [found["A"].ref])
        self.assertEqual([row[2] for row in views["C"]], driver.looks(game, actor="C"))
        driver.chooses(game, "C", [found["C"].ref])
        driver.check_top(driver.replay(game, load=True), {seat: found[seat] for seat in "AC"})

    def test_later_library_drift_rejects_first_find(self):
        driver = self.fixture(targeted.TargetPairPrivateLibrarySearchTests)
        game, source, found = driver.scene(70123243)
        driver.prepare_cast(game)
        driver.cast_for(game, "A", source, ["C", "A"])
        driver.resolve(game)
        game.state.players["C"].zones["library"].reverse()
        driver.rejects(game, "A", {"action_id": "choose", "search_cards": [found["A"].ref]})

    def test_nonmatch_private_and_one_search_event_across_slots(self):
        driver = self.fixture(conditional.ClaimJumperNativeTests)
        for first, second in ((True, True), (False, True), (True, False), (False, False)):
            with self.subTest(first=first, second=second):
                game, source, plains, other = driver.scene(70123244)
                driver.prepare(game, mana={"C": 2, "W": 1})
                driver.checkpoint(game)
                driver.begin(game, source)
                before = driver.search_events(game)
                with patch("quorune.rules.opponent_library_search._has_observer", return_value=True), \
                        patch.object(game.engine, "_dispatch_semantic_event",
                                     wraps=game.engine._dispatch_semantic_event) as dispatch:
                    for accept in (first, second):
                        driver.optional(game, accept=accept)
                        if not accept:
                            continue
                        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                        self.assertIn(other.ref, {row["id"] for row in ctx["search_window"]})
                        self.assertNotIn(other.ref, {row["id"] for row in ctx["search_cards"]})
                        for observer in "BCD":
                            self.assertNotIn(other.ref, json.dumps(game.packet("pilot:" + observer, full=True)))
                        prior = authoritative_state_hash(game.state)
                        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [other.ref]}).ok)
                        self.assertEqual(prior, authoritative_state_hash(game.state))
                        driver.search(game)
                    self.assertEqual(int(first or second), sum(
                        call.args[:1] == ("library.searched",) for call in dispatch.call_args_list
                    ))
                self.assertIsNone(driver.resolve(game))
                self.assertEqual(before + ["library.search"] * (first + second)
                                 + ["library.shuffle"] * int(first or second), driver.search_events(game))

    def test_optional_search_with_no_possible_placement(self):
        driver = self.fixture(conditional.ClaimJumperNativeTests)
        game, source, _, _ = driver.scene(70123245)
        for oid in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(oid, "graveyard", log=False)
        driver.prepare(game, mana={"C": 2, "W": 1})
        driver.checkpoint(game)
        driver.begin(game, source)
        before = driver.search_events(game)
        driver.optional(game, accept=True)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual([], ctx["search_cards"])
        self.assertEqual([], ctx["search_window"])
        driver.search(game)
        driver.optional(game, accept=False)
        self.assertIsNone(driver.resolve(game))
        self.assertEqual(before + ["library.search", "library.shuffle"], driver.search_events(game))
        driver.replay(game, load=True)

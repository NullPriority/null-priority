import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

from quorune.errors import GameRuleError
from quorune.rules.library_selection import commit_random_library_bottom_order
from quorune.rules.surveil_nonland_return import recovery_surveil_effect
from quorune.selection.targeted_search_round import pending_search_views
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.surveil import SurveilChoiceHandler
from tests.test_repair278_draw import card, context, saved


class InspectionTests(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_repair288_search_InspectionTests_repeat(self):
        from test_conditional_search_placement import ClaimJumperNativeTests

        driver = self.fixture(ClaimJumperNativeTests)
        game, source, plains, other = driver.scene(70123288)
        driver.prepare(game, mana={"C": 2, "W": 1})
        driver.checkpoint(game)
        driver.begin(game, source)
        driver.optional(game, accept=True)
        window = game.state.pending_decision.payload_by_actor["A"]["search_window"]
        original = list(window)
        window[:] = [row for row in window if row["id"] != other.ref]
        self.assertLess(len(window), len(original))
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [plains.ref]}).ok)
        game.state.pending_decision.payload_by_actor["A"]["search_window"] = original
        driver.search(game, ref=plains.ref)

    def test_parallel(self):
        from test_target_pair_private_search import TargetPairPrivateLibrarySearchTests

        driver = self.fixture(TargetPairPrivateLibrarySearchTests)
        game, source, found = driver.scene(70123289)
        driver.prepare_cast(game)
        driver.cast_for(game, "A", source, ["C", "A"])
        driver.resolve(game)
        self.assertEqual({"C"}, set(pending_search_views(game.state, "pilot:C")))
        original = game.state.pending_decision.payload_by_actor["A"]["search_window"]
        game.state.pending_decision.payload_by_actor["A"]["search_window"] = []
        self.assertEqual({}, pending_search_views(game.state, "pilot:C"))
        driver.rejects(game, "A", {"action_id": "choose", "search_cards": [found["A"].ref]})
        game.state.pending_decision.payload_by_actor["A"]["search_window"] = original
        driver.chooses(game, "A", [found["A"].ref])
        driver.chooses(game, "C", [found["C"].ref])
        driver.check_top(driver.replay(game, load=True), {seat: found[seat] for seat in "AC"})

    def test_repair288_search_InspectionTests_random(self):
        def run():
            library = list("abcdef")
            host = NS(state=NS(config=NS(seed=7), event_sequence=1, library_selection_knowledge_version=1,
                               players={"A": NS(zones={"library": library})}))
            cards = [NS(object_id=i, known_to=["B"], revealed_to=["C"]) for i in "cdef"]
            with self.assertRaises(GameRuleError):
                commit_random_library_bottom_order(host, "A", "S", cards * 2, looked_are_public=True)
            self.assertEqual(list("abcdef"), library)
            bottom = commit_random_library_bottom_order(host, "A", "S", cards, looked_are_public=True)
            self.assertEqual(bottom + list("ab"), library)
            self.assertCountEqual(bottom, "cdef")
            self.assertTrue(all(not row.known_to and not row.revealed_to for row in cards))
            return library
        self.assertEqual(run(), run())

    def test_repair288_search_InspectionTests_recovery(self):
        source = card("s", "battlefield", keywords=("You may look at an additional card while you surveil",))
        cards = (card("a"), card("b"))
        ctx = context(source, *cards)
        handler = SurveilChoiceHandler()
        offer = handler.prepare(recovery_surveil_effect("A"), ctx)
        resumed = handler.complete(saved(offer), {"additional": 1}, ctx.query).repeat_effect
        pending = saved(handler.prepare(resumed, ctx))
        response = {"cards": {"top": ["a"], "graveyard": ["b"]}}
        changed = context(replace(source, logical_object_id="s@2"), *cards)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(pending, response, changed.query)
        result = handler.complete(pending, response, ctx.query)
        self.assertEqual(("b",), result.intents[0].arrangement.graveyard_refs)

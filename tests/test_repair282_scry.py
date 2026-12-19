"""Private library checkpoints, movement and visibility."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.rules.library_selection import commit_random_library_bottom_order
from quorune.rules.surveil_nonland_return import recovery_surveil_effect
from quorune.selection.targeted_search_round import pending_search_views
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.surveil import SurveilChoiceHandler
from tests.test_repair278_draw import card, context, saved


class LibraryTests(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_repair282_scry_LibraryTests_repeat(self):
        from test_conditional_search_placement import ClaimJumperNativeTests

        driver = self.fixture(ClaimJumperNativeTests)
        game, source, plains, other = driver.scene(70123282)
        driver.prepare(game, mana={"C": 2, "W": 1})
        driver.checkpoint(game)
        driver.begin(game, source)
        driver.optional(game, accept=True)
        group = game.state.stack[-1].context["repeat_plains_inspection"]
        group["identities"].append(dict(group["identities"][0]))
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [plains.ref]}).ok)
        game.state.stack[-1].context["repeat_plains_inspection"]["identities"].pop()
        driver.search(game, ref=plains.ref)

    def test_repair282_scry_LibraryTests_round(self):
        from test_target_pair_private_search import TargetPairPrivateLibrarySearchTests

        driver = self.fixture(TargetPairPrivateLibrarySearchTests)
        game, source, found = driver.scene(70123283)
        driver.prepare_cast(game)
        driver.cast_for(game, "A", source, ["C", "A"])
        driver.resolve(game)
        driver.chooses(game, "A", [found["A"].ref])
        self.assertEqual({"C"}, set(pending_search_views(game.state, "pilot:C")))
        game.state.pending_decision.continuation["private_round_windows"]["A"] = []
        self.assertEqual({}, pending_search_views(game.state, "pilot:C"))
        driver.rejects(game, "C", {"action_id": "choose", "search_cards": [found["C"].ref]})

    def test_repair282_scry_LibraryTests_bottom(self):
        library = list("abcd")
        state = NS(config=NS(seed=5), event_sequence=2, library_selection_knowledge_version=1,
                   players={"A": NS(zones={"library": library})})
        cards = [NS(object_id=oid, known_to=["B"], revealed_to=["A"]) for oid in "cd"]
        host = NS(state=state)
        with patch("quorune.rules.library_selection._shuffle_bottom_selection") as shuffle:
            with self.assertRaises(GameRuleError):
                commit_random_library_bottom_order(host, "A", "S", cards + [NS(object_id="x")],
                                                   looked_are_public=False)
            shuffle.assert_not_called()
        self.assertEqual(list("abcd"), library)
        bottom = commit_random_library_bottom_order(host, "A", "S", cards, looked_are_public=False)
        self.assertEqual(bottom + list("ab"), library)
        self.assertTrue(all(not row.known_to and not row.revealed_to for row in cards))

    def test_short_recovery(self):
        grant = card("grant", "battlefield", keywords=("You may look at two additional cards while you surveil",))
        ctx = context(grant, card("a"))
        handler = SurveilChoiceHandler()
        effect = recovery_surveil_effect("A")
        offer = handler.prepare(effect, ctx)
        self.assertFalse(offer.preparation_intents)
        repeat = handler.complete(saved(offer), {"additional": 2}, ctx.query).repeat_effect
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(repeat, context(grant, card("a"), card("b")))
        window = handler.prepare(repeat, ctx)
        result = handler.complete(saved(window), {"cards": {"top": [], "graveyard": ["a"]}}, ctx.query)
        self.assertEqual(("a",), result.intents[0].arrangement.graveyard_refs)

    def test_repair282_scry_LibraryTests_hideaway(self):
        from test_hideaway_linked_play import HideawayLinkedPlayTests

        driver = self.fixture(HideawayLinkedPlayTests)
        game, bridge, selected, _ = driver.setup(70275282)
        game = driver.enter_and_choose(game, bridge, selected)
        self.assertTrue(game.state.cards[selected.object_id].face_down)

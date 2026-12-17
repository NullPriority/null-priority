"""Library movement, simultaneous occurrence and privacy regressions."""
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

from common import load_assets, make_rules_fixture_session
from quorune.semantic_choices.scry import LibraryPartitionRound
from quorune.zone_transition_journal import finish_self_graveyard_shuffles
from quorune.zone_transitions import GameRuleError, ZoneTransitionOwner


class ZoneRepairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)

    def setUp(self):
        self.host = make_rules_fixture_session(
            self.db, self.first, self.second, seed=275701, players=4,
        ).engine
        self.owner = ZoneTransitionOwner(self.host)
        self.library = self.host.state.players["A"].zones["library"]
        self.cards = self.host.state.cards

    def test_private_resume_expires_and_reordered_reveal_renews(self):
        fixed, lower, top = (self.cards[k] for k in self.library[-3:])
        fixed.revealed_to = list(self.host.seats)
        top.revealed_to = list(self.host.seats)
        fixed_id, top_id = fixed.logical_object_id, top.logical_object_id
        pending = LibraryPartitionRound.scry(self.host, ("A",), 2)
        resumed = LibraryPartitionRound.scry(self.host, ("A",), 2)
        resumed.restore(self.host, pending.private_checkpoint(self.host))
        self.assertEqual((), resumed.project(self.host, "B"))
        self.assertEqual(2, len(resumed.project(self.host, "A")))
        resumed.choose(self.host, "A", {"cards": {"top": [lower.ref, top.ref], "bottom": []}})
        resumed.commit(self.host)
        self.assertEqual((), resumed.project(self.host, "A"))
        self.assertEqual(lower.object_id, self.library[-1])
        self.assertNotEqual(top_id, top.logical_object_id)
        self.assertEqual([], top.revealed_to)
        self.assertEqual(fixed_id, fixed.logical_object_id)
        self.assertTrue(fixed.revealed_to)

    def test_private_pile_replays_without_library_events(self):
        initial = list(self.library)
        first = initial[:12]
        second = first.copy()
        with patch.object(self.host, "_log") as journal, patch.object(
            self.host, "_dispatch_semantic_event"
        ) as dispatch:
            for pile in (first, second):
                self.owner._shuffle_private_pile(pile, "pile|1")
            with self.assertRaises(GameRuleError):
                self.owner._shuffle_private_pile([first[0]] * 2, "pile|2")
            journal.assert_not_called()
            dispatch.assert_not_called()
        self.assertCountEqual(initial[:12], first)
        self.assertNotEqual(initial[:12], first)
        self.assertEqual(first, second)
        self.assertEqual(initial, self.library)

    def test_two_obligations_one_permutation_two_dispatches(self):
        fixed = self.cards[self.library[-1]]
        fixed.revealed_to = list(self.host.seats)
        before = fixed.logical_object_id
        rows = [SimpleNamespace(object_id=k, owner="A") for k in self.library[:2]]
        count = self.host.state.players["A"].stats.get("shuffle_count", 0)
        with patch.object(self.owner, "_shuffle_private_pile",
                          wraps=self.owner._shuffle_private_pile) as permute, patch(
            "quorune.rules.opponent_library_shuffle.dispatch_committed_library_shuffle"
        ) as dispatch:
            finish_self_graveyard_shuffles(self.owner, rows, fixed_arrivals=(fixed.object_id,))
            permute.assert_called_once()
            self.assertEqual([call(self.host, "A", count + n) for n in (1, 2)],
                             dispatch.call_args_list)
            with self.assertRaises(GameRuleError):
                self.owner.shuffle_library("A", occurrences=True)
            permute.assert_called_once()
        self.assertEqual(fixed.object_id, self.library[-1])
        self.assertEqual(before, fixed.logical_object_id)
        self.assertTrue(fixed.revealed_to)
        self.assertTrue(all(not self.cards[k].known_to for k in self.library[:-1]))


class TypedDiscardRepairs(unittest.TestCase):
    def test_hidden_redirect_rolls_back_typed_discard(self):
        from test_announced_hand_discard_costs import AnnouncedHandDiscardCostTests
        from quorune.record import authoritative_state_hash

        fixture = AnnouncedHandDiscardCostTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        game, _, prices, _, _, command = fixture().arrange("Aether Tide", 275709)
        original = game.engine.move_card
        before = authoritative_state_hash(game.state)
        redirected = []

        def replace_last(key, destination, **kwargs):
            if key == prices[-1].object_id and destination == "graveyard":
                redirected.append(key)
                destination = "library"
            return original(key, destination, **kwargs)

        with patch.object(game.engine, "move_card", side_effect=replace_last):
            result = game.act("pilot:A", command)
        self.assertTrue(redirected)
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:A", command).ok)
        for price in prices:
            self.assertEqual("graveyard", game.state.cards[price.object_id].zone)

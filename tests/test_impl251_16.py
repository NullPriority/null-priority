"""Player loss publication must describe exactly one committed batch."""
import unittest
from unittest.mock import patch

import test_impl241_58 as previous
from inherited_composition_fixture import InheritedNativeFixture
from quorune.errors import StateInvariantError
from quorune.player_result_events import (
    prepare_player_elimination_departures,
    publish_player_elimination_events,
)
from quorune.record import authoritative_state_hash
from quorune.state_based_execution import commit_state_based_principal_changes


class LossBatchTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(previous.PlayerLossLookbackTests.setUpClass.__func__)
    accept = previous.PlayerLossLookbackTests.accept
    deny = previous.PlayerLossLookbackTests.deny
    current = staticmethod(previous.PlayerLossLookbackTests.current)
    triggers = staticmethod(previous.PlayerLossLookbackTests.triggers)
    cast_paid = previous.PlayerLossLookbackTests.cast_paid
    pick_opponent = previous.PlayerLossLookbackTests.pick_opponent
    transform_and_designate = previous.PlayerLossLookbackTests.transform_and_designate
    designated = previous.PlayerLossLookbackTests.designated

    def test_snapshot_for_one_player_cannot_republish_part_of_simultaneous_loss(self):
        game, source, _ = self.designated(2511601)
        engine = game.engine
        partial = prepare_player_elimination_departures(engine, ["B"])
        with engine.transaction():
            engine._eliminate_players(["B", "D"], reason="state-based loss")
        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as dispatch:
            with self.assertRaises(StateInvariantError):
                publish_player_elimination_events(engine, ["B"], partial, reason="state-based loss")
            dispatch.assert_not_called()
        self.assertEqual(before, authoritative_state_hash(engine.state))
        batch, = engine.state.pending_trigger_batches
        group, = batch.groups
        self.assertEqual(("A", 1), (group.controller, len(group.items)))

    def test_poison_and_life_loss_keep_departing_observer_but_skip_eliminated_controller(self):
        for eliminated in ("C", "A"):
            with self.subTest(eliminated=eliminated):
                game, source, private = self.designated(2511602, owner="B")
                engine = game.engine
                with engine.transaction():
                    engine.state.players["B"].poison = 9
                    self.assertFalse(commit_state_based_principal_changes(engine))
                    self.assertFalse(engine.state.pending_trigger_batches)
                    engine.state.players["B"].poison = 10
                    engine.state.players[eliminated].life = 0
                    self.assertTrue(commit_state_based_principal_changes(engine))
                self.assertEqual({"A", "C", "D"} - {eliminated}, set(engine.active_seats))
                self.assertEqual("outside", self.current(game, source).zone)
                if eliminated == "A":
                    self.assertFalse(engine.state.pending_trigger_batches)
                    continue
                batch, = engine.state.pending_trigger_batches
                group, = batch.groups
                self.assertEqual(("A", 1), (group.controller, len(group.items)))
                self.assertNotIn(private.ref, repr(group.items))

    def test_poisoned_opponent_query_is_distinct_from_ordinary_loss(self):
        from quorune.rules.poison_private_exile import poisoned_top_changes
        from quorune.state_based_actions import player_loss_seats

        game = self.session(2511603)
        engine = game.engine
        for seat, count in zip("ABCD", (1, 0, 1, 9)):
            game.state.players[seat].poison = count
            self.add(engine, "Amoeboid Changeling", seat=seat, zone="library", ref="private-" + seat)
        self.assertEqual({"C", "D"}, {
            game.state.cards[identity].owner
            for identity, destination in poisoned_top_changes(engine, "A")
            if destination == "exile"
        })
        self.assertEqual((), player_loss_seats(game.state, engine.active_seats))
        game.state.players["D"].poison = 10
        self.assertEqual(("D",), player_loss_seats(game.state, engine.active_seats))

    def test_prepare_rejects_invalid_roster_and_boolean_version(self):
        engine = self.session(2511604).engine
        for seats in ([], ["B", "B"], ["unknown"]):
            with self.subTest(seats=seats), self.assertRaises(StateInvariantError):
                prepare_player_elimination_departures(engine, seats)
        engine.state.elimination_event_publication_version = True
        with self.assertRaises(ValueError):
            prepare_player_elimination_departures(engine, ["B"])

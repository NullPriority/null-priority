"""CR 603.9 and 603.10f through native transform and player departure."""
import scenario_protocol_fixture as scenario
import unittest
from unittest.mock import patch

import test_zenos_linked_card as linked
import test_zenos_transform_win as transform
from inherited_composition_fixture import InheritedNativeFixture
from quorune.errors import StateInvariantError
from quorune.player_result_events import (
    PLAYER_LOST_GAME_EVENT,
    PlayerDepartureReason,
    prepare_player_elimination_departures,
    publish_player_elimination_events,
)
from quorune.record import authoritative_state_hash
from quorune.rules.transform_opponent_designation import current_transform_opponent
from quorune.state_based_execution import commit_game_draw, commit_state_based_principal_changes


class PlayerLossLookbackTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(transform.ZenosTransformWinTests.setUpClass.__func__)
    accept = transform.ZenosTransformWinTests.accept
    deny = transform.ZenosTransformWinTests.deny
    current = staticmethod(transform.ZenosTransformWinTests.current)
    triggers = staticmethod(transform.ZenosTransformWinTests.triggers)
    cast_paid = transform.ZenosTransformWinTests.cast_paid
    pick_opponent = transform.ZenosTransformWinTests.pick_opponent

    def transform_and_designate(self, game, source, moonmist):
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "G": 1})
        self.cast_paid(game, "A", moonmist, {"C": 1, "G": 1})
        return self.pick_opponent(game, "A", source, "B")

    def designated(self, seed, *, owner="A", legacy=False):
        game = self.session(seed)
        if legacy:
            game.state.elimination_event_publication_version = None
        source = self.add(game.engine, linked.ZENOS, seat=owner)
        source.active_face = linked.FRONT
        if owner != "A":
            game.engine.change_control(source.object_id, "A", reason="Borrow before transform")
        moonmist = self.add(game.engine, "Moonmist", zone="hand")
        private = self.add(game.engine, "Amoeboid Changeling", seat="B", zone="hand")
        game = self.transform_and_designate(game, source, moonmist)
        self.assertEqual("B", current_transform_opponent(self.current(game, source)))
        return game, source, private

    def test_concession_keeps_departing_source_and_former_controller_on_replay(self):
        game, source, private = self.designated(60310901, owner="B")
        self.priority(game, "B")
        self.deny(game, "B", {"action_id": "concede", "choices": {"confirm_concede": False}})
        self.assertFalse(self.triggers(game, source))
        self.accept(game, "B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertEqual("outside", self.current(game, source).zone)
        self.assertTrue(self.current(game, private).annotations["hidden_after_owner_left"])
        for state in (game, self.replay(game, load=True)):
            win, = self.triggers(state, source)
            self.assertEqual(("A", PLAYER_LOST_GAME_EVENT, "B", "conceded"), (
                win.controller, win.context["event"], win.context["player"], win.context["reason"],
            ))
            self.assertNotIn(private.ref, repr(win.context))
            self.assertNotIn(private.printed_name, repr(win.context))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.winner)

    def test_returned_observer_cannot_trigger_for_new_controller(self):
        game, source, _ = self.designated(60310902)
        engine = game.engine
        with engine.transaction():
            engine.change_control(source.object_id, "B", reason="Borrow after designation")
            self.assertEqual("B", self.current(game, source).controller)
            engine._eliminate_players(["B"], reason="state-based loss")
        self.assertEqual("A", self.current(game, source).controller)
        self.assertEqual("B", current_transform_opponent(self.current(game, source)))
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertFalse(self.triggers(game, source))

    def test_draw_departure_skips_loss_but_still_publishes_zone_departure(self):
        game, source, _ = self.designated(60310903, owner="B")
        engine = game.engine
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as dispatch:
            with engine.transaction():
                engine._eliminate_players(["B"], reason=PlayerDepartureReason.DRAW.value)
        events = [call.args[0] for call in dispatch.call_args_list if call.args]
        self.assertIn("permanent.leave", events)
        self.assertNotIn(PLAYER_LOST_GAME_EVENT, events)
        self.assertEqual("outside", self.current(game, source).zone)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertFalse(self.triggers(game, source))

    def test_simultaneous_loss_order_and_rollback(self):
        game, source, _ = self.designated(60310904)
        engine = game.engine
        before = authoritative_state_hash(engine.state)
        observed = []
        dispatch = engine._dispatch_semantic_event

        def observe(event, context, **kwargs):
            result = dispatch(event, context, **kwargs)
            if event == PLAYER_LOST_GAME_EVENT:
                observed.append((context["player"], tuple(engine.active_seats),
                                 tuple(item.controller for item in kwargs["trigger_batch"])))
            return result

        with patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
            with self.assertRaisesRegex(RuntimeError, "abort after publication"), engine.transaction():
                engine._eliminate_players(["D", "B"], reason="state-based loss")
                raise RuntimeError("abort after publication")
        self.assertEqual([("D", ("A", "C"), ()), ("B", ("A", "C"), ("A",))], observed)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(engine.state.pending_trigger_batches)
        self.assertEqual("B", current_transform_opponent(engine.state.cards[source.object_id]))

    def test_game_draw_ends_play_without_a_loss_occurrence(self):
        game, source, _ = self.designated(60310905)
        engine = game.engine
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as dispatch:
            commit_game_draw(engine, reason="All players agree to a draw")
        self.assertTrue(game.state.draw)
        self.assertTrue(game.state.game_over)
        self.assertIsNone(game.state.winner)
        self.assertNotIn(PLAYER_LOST_GAME_EVENT, [call.args[0] for call in dispatch.call_args_list if call.args])
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertFalse(self.triggers(game, source))

    def test_two_surviving_controllers_use_apnap_order_after_simultaneous_departures(self):
        game, older, _ = self.designated(60310906)
        # The older permanent is a Dragon now. Only the new Human transforms
        # on this cast, so both controllers can independently designate B.
        game.engine.change_control(older.object_id, "C", reason="Transfer before second transform")
        newer = self.add(game.engine, linked.ZENOS, ref="second-designation")
        newer.active_face = linked.FRONT
        moonmist = self.add(game.engine, "Moonmist", zone="hand", ref="second-moonmist")
        game = self.transform_and_designate(game, newer, moonmist)
        for source, controller in ((older, "C"), (newer, "A")):
            current = self.current(game, source)
            self.assertEqual((controller, "B"), (current.controller, current_transform_opponent(current)))
        self.assertEqual("A", game.state.active_player)
        with game.engine.transaction():
            # Drawing from an empty library is a loss, distinct from a drawn game.
            for identity in tuple(game.state.players["B"].zones["library"]):
                game.engine.move_card(identity, "graveyard", log=False)
            game.engine.draw("B")
            self.assertTrue(game.state.players["B"].attempted_empty_draw)
            game.state.players["D"].life = 0
            self.assertTrue(commit_state_based_principal_changes(game.engine))
        self.assertEqual({"A", "C"}, set(game.engine.active_seats))
        batch, = game.state.pending_trigger_batches
        self.assertEqual(("A", "C"), batch.apnap_order)
        self.assertEqual([("A", 1), ("C", 1)], [
            (group.controller, len(group.items)) for group in batch.groups
        ])

    def test_snapshot_cannot_be_published_for_different_committed_losses(self):
        game, _, _ = self.designated(60310907)
        engine = game.engine
        snapshot = prepare_player_elimination_departures(engine, ["D"])
        self.assertIsNotNone(snapshot)
        with engine.transaction():
            engine._eliminate_players(["B"], reason=PlayerDepartureReason.CONCESSION.value)
        # B has left, but the captured departure is for D. Publishing it would
        # duplicate B's win trigger and use the wrong zone departures.
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(StateInvariantError):
            publish_player_elimination_events(engine, ["B"], snapshot, reason="conceded")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        batch, = game.state.pending_trigger_batches
        group, = batch.groups
        self.assertEqual(("A", 1), (group.controller, len(group.items)))

    def test_historical_checkpoint_does_not_invent_loss_observers(self):
        game, source, _ = self.designated(60310908, owner="B", legacy=True)
        self.priority(game, "B")
        self.accept(game, "B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        for session in (game, self.replay(game, load=True)):
            self.assertIsNone(session.state.elimination_event_publication_version)
            self.assertFalse(session.state.players["B"].in_game)
            self.assertEqual("outside", self.current(session, source).zone)
            self.assertFalse(self.triggers(session, source))
            self.assertFalse(session.state.pending_trigger_batches)
            self.assertIsNone(session.state.winner)

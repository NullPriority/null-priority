"""Retain actual resolving discard provenance across native movement and replay."""

import unittest
from unittest.mock import patch

import test_whole_hand_discard as whole_hand_witnesses

from quorune.discard_effect_origin import (
    BOUND_DISCARD_EFFECT_ORIGIN, DISCARD_EFFECT_ORIGIN_VERSION_FIELD, DiscardEffectOrigin,
    DISCARD_EVENT_JOURNAL_VERSION_FIELD,
    OPPONENT_SOURCE_DISCARD_EVENT,
    bind_discard_effect_origin,
)
from quorune.projection import StateProjector
from quorune.record_state_provenance import format_state_versions, validate_state_versions
from quorune.zone_trigger_events import ZoneTransitionKind


class DiscardEffectOriginTests(unittest.TestCase):
    setUpClass = classmethod(whole_hand_witnesses.WholeHandDiscardRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(whole_hand_witnesses.WholeHandDiscardRuntimeTests.tearDownClass.__func__)
    session = whole_hand_witnesses.WholeHandDiscardRuntimeTests.session
    add = whole_hand_witnesses.WholeHandDiscardRuntimeTests.add
    ready = whole_hand_witnesses.WholeHandDiscardRuntimeTests.ready
    checkpoint = whole_hand_witnesses.WholeHandDiscardRuntimeTests.checkpoint
    resolve = whole_hand_witnesses.WholeHandDiscardRuntimeTests.resolve
    replay = whole_hand_witnesses.WholeHandDiscardRuntimeTests.replay

    def collect_discards(self, engine, events, observed_event='card.discarded'):
        dispatch = engine._dispatch_semantic_event

        def observe(kind, context, **kwargs):
            if kind == observed_event:
                events.append(dict(context))
            return dispatch(kind, context, **kwargs)

        return patch.object(engine, "_dispatch_semantic_event", side_effect=observe)

    def play_whole_hand_spell(self, session):
        spell = self.add(session.engine, "Wit's End", zone="hand", ref="SOLE-DISCARD-SPELL")
        action = self.ready(session, spell, {"B": 2, "C": 5})
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        item, = session.state.stack
        return item

    def discard_log(self, game):
        return [row for row in StateProjector(self.db, game.state).event_page("spectator", limit=200)["events"]
                if row["code"] == "card.discard"]

    def test_native_discard_uses_resolving_stack_source_and_legacy_omits_it(self):
        for seed, (version, journal) in enumerate(((1, 1), (None, 1), (1, None)), start=70109001):
            with self.subTest(version=version, journal=journal):
                game = self.session(seed)
                game.state.discard_effect_origin_version = version
                game.state.discard_event_journal_version = journal
                item = self.play_whole_hand_spell(game)
                game.packet("spectator", full=True, cursor_key="activity-witness")
                before = len(game.state.players["B"].zones["hand"])
                self.assertGreater(before, 0)
                events = []
                with self.collect_discards(game.engine, events):
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(before, len(events))
                origin = DiscardEffectOrigin.from_resolving_stack(item).to_dict() if version else None
                self.assertTrue(all(row.get("discard_effect_origin") == origin for row in events))
                self.assertEqual([], game.state.players["B"].zones["hand"])
                fields = format_state_versions(game.state)
                self.assertEqual(version, fields.get(DISCARD_EFFECT_ORIGIN_VERSION_FIELD))
                self.assertEqual(journal, fields.get(DISCARD_EVENT_JOURNAL_VERSION_FIELD))
                validate_state_versions({"format": fields}, game.state)
                if version is None:
                    self.assertNotIn(DISCARD_EFFECT_ORIGIN_VERSION_FIELD, game.state.to_dict())
                log = self.discard_log(game)
                self.assertEqual(before if journal else 0, len(log))
                self.assertTrue(all(row["actor"] == "B" and "discarded" in row["summary"] for row in log))
                for row in log:
                    self.assertNotIn(item.ref, row["summary"])
                    if version:
                        self.assertIn("because of Wit's End controlled by Seat A", row["summary"])
                        self.assertEqual("Wit's End", row["cards"][-1]["n"])
                        self.assertEqual({"v": 1, "kind": "spell", "label": "Wit's End"}, row["source"])
                    else:
                        self.assertNotIn("Wit's End", row["summary"])
                        self.assertNotIn("source", row)
                delta = game.packet("spectator", cursor_key="activity-witness")
                self.assertEqual("delta", delta["mode"])
                reconnect = game.packet("spectator", full=True, cursor_key="activity-witness-reconnect")
                self.assertEqual("full", reconnect["mode"])
                with patch("quorune.projection.public_event_source", return_value=None):
                    legacy = game.packet("spectator", full=True, cursor_key="activity-witness-legacy")
                self.assertEqual((legacy["state"], legacy["view"]), (reconnect["state"], reconnect["view"]))
                for packet in (delta, reconnect):
                    sources = {row["id"]: row.get("source") for row in packet.get("events", ()) if row["c"] == "card.discard"}
                    self.assertEqual({row["id"]: row.get("source") for row in log}, sources)
                game = self.replay(game, load=True)
                self.assertEqual(version, game.state.discard_effect_origin_version)
                self.assertEqual(journal, game.state.discard_event_journal_version)
                self.assertEqual(log, self.discard_log(game))

    def test_native_opponent_effect_emits_only_the_committed_public_source_event(self):
        game = self.session(70109041)
        trigger_source = self.add(game.engine, "Generic Bound Growth", seat="B", zone="hand", ref="AFFECTED-SOURCE")
        item = self.play_whole_hand_spell(game)
        events = []
        with self.collect_discards(game.engine, events, OPPONENT_SOURCE_DISCARD_EVENT):
            self.assertIsNone(self.resolve(game))
        current = game.state.cards[trigger_source.object_id]
        found, = [row for row in events if row["card"] == current.ref]
        self.assertEqual(current.logical_object_id, found["discarded_logical_object_id"])
        self.assertEqual("B", found["previous_controller"])
        self.assertEqual("A", found["causing_player"])
        self.assertEqual(item.ref, found["discard_effect_origin"]["stack_ref"])
        self.replay(game, load=True)

    def test_saved_replacement_order_keeps_origin_for_the_redirected_discard(self):
        game = self.session(70109019)
        engine = game.engine
        self.add(engine, "Dauthi Voidwalker")
        self.add(engine, "Dauthi Voidwalker", ref="SECOND-VOIDWALKER")
        for seat in "ABCD":
            for key in tuple(engine.state.players[seat].zones["hand"]):
                engine.move_card(key, "library", log=False)
        private = self.add(engine, "Generic Bound Growth", seat="B", zone="hand", ref="PENDING-PRIVATE")
        spell = self.add(engine, "Wheel of Fortune", zone="hand")
        action = self.ready(game, spell, {"R": 1, "C": 2})
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        item, = game.state.stack
        pending = self.resolve(game)
        self.assertEqual("replacement.order", pending.kind)
        expected = DiscardEffectOrigin.from_resolving_stack(item).to_dict()
        self.assertEqual(expected, pending.continuation["effect"][BOUND_DISCARD_EFFECT_ORIGIN])
        self.assertNotIn(private.ref, str(game.packet("pilot:C", full=True)))
        self.assertEqual("hand", game.state.cards[private.object_id].zone)
        game = self.replay(game, load=True)
        decision = game.state.pending_decision
        self.assertEqual(expected, decision.continuation["effect"][BOUND_DISCARD_EFFECT_ORIGIN])
        bad = {**decision.continuation["effect"], BOUND_DISCARD_EFFECT_ORIGIN: {**expected, "controller": "C"}}
        with self.assertRaisesRegex(ValueError, "sealed origin changed"):
            bind_discard_effect_origin(game.state, item, bad)
        events = []
        with self.collect_discards(game.engine, events):
            for _ in range(16):
                decision = game.state.pending_decision
                if decision is None or decision.kind != "replacement.order":
                    break
                pilot, = game.pending_principals()
                option = game.packet(pilot, full=True)["decision"]["ctx"]["options"][0]["id"]
                result = game.act(pilot, {"action_id": "choose", "replacement": option})
                self.assertTrue(result.ok, result.summary)
            else:
                self.fail("Replacement journal did not finish")
            self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[private.object_id].zone)
        found, = [row for row in events if row["card"] == private.ref]
        self.assertEqual(expected, found["discard_effect_origin"])
        log = self.discard_log(game)
        (entry,) = log
        self.assertEqual(
            "Seat B discarded Generic Bound Growth into exile because of Wheel of Fortune controlled by Seat A.",
            entry["summary"],
        )
        self.assertEqual(["Generic Bound Growth", "Wheel of Fortune"], [card["n"] for card in entry["cards"]])
        self.assertNotIn(private.ref, str(entry))
        self.assertEqual(log, self.discard_log(self.replay(game, load=True)))

    def test_activated_discard_names_the_original_ability_source(self):
        game = self.session(70109049)
        for seat in "BCD":
            for key in tuple(game.state.players[seat].zones["hand"]):
                game.engine.move_card(key, "library", log=False)
        self.add(game.engine, "Generic Bound Growth", seat="B", zone="hand")
        source = self.add(game.engine, "Myojin of Night's Reach", zone="hand")
        action = self.ready(game, source, {"C": 5, "B": 3})
        self.checkpoint(game)
        cast = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        (activate,) = (row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                       if row["id"].startswith(f"activate:{current.ref}:"))
        accepted = game.act("pilot:A", {"action_id": activate["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        (entry,) = self.discard_log(game)
        self.assertEqual(
            "Seat B discarded Generic Bound Growth to the graveyard because of an ability from "
            "Myojin of Night's Reach controlled by Seat A.",
            entry["summary"],
        )
        self.assertEqual(entry["cards"][-1]["n"], "Myojin of Night's Reach")
        self.assertEqual({"v": 1, "kind": "ability", "label": "Myojin of Night's Reach"}, entry["source"])
        self.assertEqual([entry], self.discard_log(self.replay(game, load=True)))

    def test_plain_hand_transaction_does_not_inherit_the_unrelated_stack_source(self):
        game = self.session(70109031)
        item = self.play_whole_hand_spell(game)
        self.assertEqual("A", item.controller)
        card_id = game.state.players["B"].zones["hand"][0]
        events = []
        with self.collect_discards(game.engine, events):
            game.engine._move_cards_simultaneously(
                [(card_id, "graveyard")], reason="Independent discard transaction",
                transition_kinds={card_id: ZoneTransitionKind.DISCARD},
            )
        event, = events
        self.assertNotIn("discard_effect_origin", event)
        self.assertEqual("graveyard", game.state.cards[card_id].zone)
        (entry,) = self.discard_log(game)
        self.assertEqual("B", entry["actor"])
        self.assertNotIn("Wit's End", entry["summary"])

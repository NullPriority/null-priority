"""CR 701 and 703 boundary cases on the native multiplayer fixtures."""

import unittest
from unittest.mock import patch

from quorune import day_night
from quorune.earthbend_model import EARTHBEND_EVENT
from quorune.permanent_designations import (
    HarnessIntent, apply_harness_designation, apply_suspect_designation, current_harnessed,
)
from quorune.phasing_model import phase_out_effect
from quorune.suspect_model import SuspectIntent
import test_delayed_object_native
import test_fixed_control_effects
import test_phasing
from quorune.record import authoritative_state_hash


class BoundaryTests(unittest.TestCase):
    def fixture(self, case):
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        return case()

    def test_suspect_nonpermanent_copy_and_repeat(self):
        f = self.fixture(test_fixed_control_effects.SuspectNativeTests)
        game = f.session(2681501)
        engine = game.engine
        body = f.add(engine, "Generic Bound Body", ref="current-body")
        held = f.add(engine, "Generic Bound Body", zone="hand", ref="held-body")
        f.prepare(game)
        before = engine._copyable_characteristics(body)
        request = SuspectIntent("A", body.ref, False)
        self.assertEqual((body.ref,), apply_suspect_designation(engine, request))
        stamp = body.suspected_at
        self.assertIsInstance(stamp, int)
        self.assertIn("menace", engine._combat_keywords(body))
        self.assertEqual(before, engine._copyable_characteristics(body))
        self.assertNotIn("suspected_at", engine._copyable_characteristics(body))
        self.assertEqual(1, sum(e.code == "permanent.suspect_designation" for e in game.state.events))
        snapshot = game.state.to_dict()
        self.assertEqual((), apply_suspect_designation(engine, request))
        self.assertEqual((), apply_suspect_designation(engine, SuspectIntent("A", held.ref, False)))
        self.assertIsNone(held.suspected_at)
        self.assertEqual(stamp, body.suspected_at)
        self.assertEqual(snapshot, game.state.to_dict())
        self.assertEqual((body.ref,), apply_suspect_designation(engine, SuspectIntent("A", None, True)))
        self.assertNotIn("menace", engine._combat_keywords(body))
        self.assertEqual((body.ref,), apply_suspect_designation(engine, request))
        self.assertGreater(body.suspected_at, stamp)

    def test_harness_idempotence_and_phased_storage(self):
        f = self.fixture(test_phasing.PhasingRuntimeTests)
        game = f.session(2681502)
        engine = game.engine
        card = f.add(engine, "Bonesplitter")
        f.prepare(game, actor="C", active="C")
        intent = HarnessIntent("A", card.object_id, card.ref, card.logical_object_id, "Harness")
        before = engine._copyable_characteristics(card)
        self.assertTrue(apply_harness_designation(engine, intent))
        self.assertTrue(current_harnessed(card))
        self.assertEqual(before, engine._copyable_characteristics(card))
        self.assertEqual(1, sum(e.code == "permanent.harnessed" for e in game.state.events))
        snapshot = game.state.to_dict()
        self.assertFalse(apply_harness_designation(engine, intent))
        self.assertEqual(snapshot, game.state.to_dict())
        engine.apply_effect({**phase_out_effect(targeted=True), "card": card.ref}, actor="C")
        self.assertTrue(card.phased_out)
        self.assertTrue(card.harnessed)
        self.assertFalse(current_harnessed(card))
        f._stage_end_step(game, "D")
        f._pass_end_step(game, "A")
        self.assertTrue(current_harnessed(game.state.cards[card.object_id]))
        self.assertFalse(apply_harness_designation(engine, intent))
        f.replay(game, load=True)

    def test_unset_skips_history_and_untaps_only_returning_seat(self):
        f = self.fixture(test_phasing.PhasingRuntimeTests)
        game = f.session(2681503)
        engine = game.engine
        out = f.add(engine, "Breezekeeper")
        returning = f.add(engine, "Generic Bound Plains", ref="return-land")
        waiting = f.add(engine, "Generic Bound Plains", seat="B", ref="wait-land")
        for card in (out, returning, waiting):
            card.tapped = True
        f.prepare(game, actor="C", active="C")
        for card in (returning, waiting):
            engine.apply_effect({**phase_out_effect(targeted=True), "card": card.ref}, actor="C")
            self.assertTrue(card.phased_out)
        f._stage_end_step(game, "D")
        start = len(game.state.events)
        with patch.object(day_night, "previous_turn_spell_cast_counts",
                          wraps=day_night.previous_turn_spell_cast_counts) as history:
            f._pass_end_step(game, "A")
            history.assert_not_called()
        self.assertIsNone(game.state.day_night)
        self.assertEqual("upkeep", game.state.step)
        events = game.state.events[start:]
        phase, = [e for e in events if e.code == "untap.phasing"]
        self.assertEqual([out.ref], phase.details["out"])
        self.assertEqual([returning.ref], phase.details["in"])
        self.assertLess(phase.event_id, next(e.event_id for e in events if e.code == "permanent.untap"))
        for card, expected in ((returning, False), (out, True), (waiting, True)):
            current = game.state.cards[card.object_id]
            self.assertEqual(expected, current.phased_out)
            self.assertEqual(expected, current.tapped)
        f.replay(game, load=True)

    def test_earthbend_dispatch_sees_live_schedule_even_without_counters(self):
        f = self.fixture(test_delayed_object_native.EarthbendNativeTests)
        for lost in (False, True):
            with self.subTest(lost=lost):
                game = f.session(2681504 + int(lost))
                engine = game.engine
                spell = f.add(engine, "Earthbending Lesson", zone="hand")
                land = f.add(engine, "Forest")
                f.add(engine, "Solemnity", seat="B")
                if lost:
                    bounce = f.add(engine, "Boomerang", seat="B", zone="hand")
                f.prepare(game, mana={"C": 3, "G": 2})
                if lost:
                    game.state.players["B"].mana_pool["U"] = 2
                f.checkpoint(game)
                identity = land.logical_object_id
                f.cast_for(game, "A", spell, [land.ref])
                if lost:
                    f.cast(game, "B", bounce, [land.ref])
                seen = []
                dispatch = engine._dispatch_semantic_event

                def observe(event, context, **kwargs):
                    if event == EARTHBEND_EVENT:
                        live, = [t for t in game.state.delayed_triggers if t.active]
                        self.assertEqual(live.ref, context["earthbend_trigger_ref"])
                        self.assertEqual(identity, live.condition["land_identity"])
                        seen.append((context["player"], context["card_object_identity"]))
                    return dispatch(event, context, **kwargs)

                with patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
                    f.resolve(game)
                self.assertEqual([] if lost else [("A", identity)], seen)
                self.assertEqual("hand" if lost else "battlefield", game.state.cards[land.object_id].zone)
                self.assertEqual(int(not lost), len(game.state.delayed_triggers))
                if not lost:
                    self.assertTrue(game.state.cards[land.object_id].tapped)
                f.replay(game, load=True)

    def test_stolen_suspect_rejects_solo_block_then_accepts_pair(self):
        f = self.fixture(test_fixed_control_effects.SuspectNativeTests)
        game = f.session(2681506)
        engine = game.engine
        spell = f.add(engine, "Caught Red-Handed", zone="hand")
        attacker = f.add(engine, "Generic Bound Body", seat="C", ref="borrowed-attacker")
        first = f.add(engine, "Generic Bound Body", seat="B", ref="first-blocker")
        second = f.add(engine, "Generic Bound Body", seat="B", ref="second-blocker")
        f.prepare(game, mana={"C": 4, "R": 1})
        f.checkpoint(game)
        f.cast_for(game, "A", spell, [attacker.ref])
        self.assertIsNone(f.resolve(game))
        f.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
        f.attack(game, [(game.state.cards[attacker.object_id], "B")])
        f.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        before = authoritative_state_hash(game.state)
        solo = {"action_id": "block", "blocks": {first.ref: attacker.ref}}
        self.assertFalse(game.act("pilot:B", solo).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        pair = {first.ref: attacker.ref, second.ref: attacker.ref}
        accepted = game.act("pilot:B", {"action_id": "block", "blocks": pair})
        self.assertTrue(accepted.ok, accepted.summary)
        f.replay(game, load=True)

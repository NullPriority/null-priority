"""CR 702.26 status, scheduling and current-incarnation controls."""

from dataclasses import replace
import unittest
from unittest.mock import patch

import test_phasing as phasing_support
from quorune.attachments import attach_objects
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousObjectIdentity
from quorune.continuous_effect_state import ResolutionEffectSource, apply_power_toughness_switch
from quorune.control_effects import (
    ControlEffectError, gain_control_of_refs, source_continuity_snapshot,
)
from quorune.keyword_abilities import EffectiveKeywordError
from quorune.phasing import (
    commit_untap_phasing, phase_out_permanents, plan_untap_phasing,
)
from quorune.record import authoritative_state_hash
from quorune.resolution_characteristic_model import CHARACTERISTIC_OPERATION
from quorune.rules.power_toughness_switch import SWITCH_CREATURE_SET, SWITCH_SCHEMA_VERSION


def identity(card):
    return ContinuousObjectIdentity(card.object_id, card.logical_object_id)


class PhaseBoundaryTests(unittest.TestCase):
    # Reuse the existing four-seat database and session protocol without
    # inheriting or rediscovering any of its test methods.
    witness = phasing_support.PhasingRuntimeTests
    register_fixture_cards_on_add = True
    session = witness.session
    add = witness.add
    prepare = witness.prepare
    checkpoint = witness.checkpoint
    replay = witness.replay
    _stage_end_step = witness._stage_end_step
    _pass_end_step = witness._pass_end_step
    _activation_offers = witness._activation_offers

    setUpClass = classmethod(witness.setUpClass.__func__)
    tearDownClass = classmethod(witness.tearDownClass.__func__)

    def test_planner_rejects_malformed_keywords_and_collapses_duplicate_phasing(self):
        # 702.26a,p. Only current controller and backed printed ability count.
        game = self.session(702260901)
        engine = game.engine
        keeper = self.add(engine, "Breezekeeper")
        other = self.add(engine, "Sandbar Crocodile", seat="C")
        self.prepare(game, actor="A", active="A")
        real = engine._effective_card_data
        before = authoritative_state_hash(game.state)

        def plan_with(value):
            def read(card, *args, **kwargs):
                data = real(card, *args, **kwargs)
                return {**data, "keywords": value} if card.object_id == keeper.object_id else data

            with patch.object(engine, "_effective_card_data", side_effect=read):
                return plan_untap_phasing(engine, "A")

        original = plan_untap_phasing(engine, "A")
        self.assertIsNone(original.unsupported)
        transition, = original.transitions
        self.assertTrue(transition.out)
        self.assertEqual(identity(keeper), transition.object)
        self.assertEqual(original, plan_with(["Phasing", "PHASING"]))
        self.assertEqual(original, plan_with((" phasing ",)))
        self.assertEqual((), plan_with(()).transitions)
        self.assertEqual([identity(other)], [t.object for t in plan_untap_phasing(engine, "C").transitions])
        for invalid in ("Phasing", [False], ["Phasing", " "], {"Phasing": True}):
            with self.subTest(keywords=invalid), self.assertRaises(EffectiveKeywordError):
                plan_with(invalid)
        with patch("quorune.phasing.current_phasing_object_ids", return_value=frozenset()):
            unsupported = plan_untap_phasing(engine, "A")
        self.assertEqual(keeper.object_id, unsupported.unsupported)
        self.assertEqual((), unsupported.transitions)
        with self.assertRaises(ValueError):
            commit_untap_phasing(engine, unsupported)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_dual_direct_and_indirect_roots_return_as_one_group(self):
        # 702.26a-d,g,h. The attachment's own untap must not split the group.
        game = self.session(702260902)
        engine = game.engine
        keeper = self.add(engine, "Breezekeeper")
        axe = self.add(engine, "Bonesplitter", seat="B")
        island = self.add(engine, "Teferi's Isle")
        attach_objects(game.state.cards, axe, keeper, source_timestamp=axe.zone_timestamp,
                       players=game.state.players)
        keeper.counters["+1/+1"] = 3
        keeper.tapped = island.tapped = True
        original = identity(keeper), keeper.zone_timestamp, keeper.controller
        self.prepare(game, actor="A", active="A")
        result = phase_out_permanents(
            engine, (identity(axe), identity(keeper), identity(axe)), actor="A", reason="overlap",
        )
        self.assertEqual(tuple(sorted((keeper.ref, axe.ref))), result)
        self.assertTrue(axe.phasing_record.indirect)
        self.assertFalse(keeper.phasing_record.indirect)
        self.assertEqual(identity(keeper), axe.phasing_record.attached_object)
        self.assertEqual((), plan_untap_phasing(engine, "B").transitions)
        self.assertEqual((), phase_out_permanents(engine, (identity(axe),), actor="B", reason="again"))
        self._stage_end_step(game, "A")
        self._pass_end_step(game, "B")
        for card in (keeper, axe):
            self.assertTrue(game.state.cards[card.object_id].phased_out)
        game = self.replay(game, load=True)
        self._stage_end_step(game, "D")
        events_start = len(game.state.events)
        self._pass_end_step(game, "A")
        event, = (row for row in game.state.events[events_start:] if row.code == "untap.phasing")
        self.assertEqual(sorted((keeper.ref, axe.ref)), event.details["in"])
        self.assertEqual([island.ref], event.details["out"])
        current = game.state.cards[keeper.object_id]
        self.assertEqual(original, (identity(current), current.zone_timestamp, current.controller))
        self.assertFalse(current.phased_out)
        self.assertFalse(current.tapped)
        self.assertEqual({"+1/+1": 3}, current.counters)
        self.assertEqual(current.object_id, game.state.cards[axe.object_id].attached_to)
        self.assertTrue(game.state.cards[island.object_id].tapped)
        self.assertEqual([], self._activation_offers(game, "A", island))
        self.replay(game, load=True)

    def test_direct_attachment_returns_only_to_original_incarnation(self):
        # 702.26i. A physical card returning to the battlefield is a new object.
        for blink in (False, True):
            with self.subTest(blink=blink):
                game = self.session(702260903 + blink)
                engine = game.engine
                body = self.add(engine, "Generic Bound Body")
                axe = self.add(engine, "Bonesplitter", seat="B")
                attach_objects(game.state.cards, axe, body, source_timestamp=axe.zone_timestamp,
                               players=game.state.players)
                self.prepare(game, actor="A", active="A")
                original = identity(body)
                phase_out_permanents(engine, (identity(axe),), actor="A", reason="direct attachment")
                self.assertFalse(body.phased_out)
                self.assertFalse(axe.phasing_record.indirect)
                self.assertEqual(original, axe.phasing_record.attached_object)
                if blink:
                    engine.move_card(body.object_id, "exile")
                    engine.move_card(body.object_id, "battlefield", controller="A")
                    self.assertNotEqual(original, identity(game.state.cards[body.object_id]))
                self._stage_end_step(game, "A")
                self._pass_end_step(game, "B")
                returned = game.state.cards[axe.object_id]
                self.assertFalse(returned.phased_out)
                self.assertIsNone(returned.phasing_record)
                self.assertEqual(None if blink else body.object_id, returned.attached_to)
                self.assertEqual(not blink, axe.object_id in game.state.cards[body.object_id].attachments)
                self.replay(game, load=True)

    def test_stale_member_prevents_entire_simultaneous_commit(self):
        # 702.26a,d. A bad second identity cannot leave the first one phased out.
        game = self.session(702260905)
        engine = game.engine
        self.add(engine, "Breezekeeper")
        self.add(engine, "Sandbar Crocodile")
        self.prepare(game, actor="A", active="A")
        plan = plan_untap_phasing(engine, "A")
        first, second = plan.transitions
        stale = replace(second, object=ContinuousObjectIdentity(second.object.object_id, "stale@0"))
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            commit_untap_phasing(engine, replace(plan, transitions=(first, stale)))
        with self.assertRaises(ValueError):
            commit_untap_phasing(engine, replace(plan, active="C"))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(plan, plan_untap_phasing(engine, "A"))
        self.assertEqual((), commit_untap_phasing(engine, plan))
        self.assertTrue(all(game.state.cards[t.object.object_id].phased_out for t in plan.transitions))
        after = authoritative_state_hash(game.state)
        with self.assertRaises(ValueError):
            commit_untap_phasing(engine, plan)
        self.assertEqual(after, authoritative_state_hash(game.state))

    def test_phased_objects_excluded_from_locked_characteristic_sets(self):
        # 702.26e. A specific reference does not override the exclusion.
        game = self.session(702260906)
        engine = game.engine
        hidden = self.add(engine, "Breezekeeper")
        live = self.add(engine, "Sandbar Crocodile")
        self.prepare(game, actor="A", active="A")
        phase_out_permanents(engine, (identity(hidden),), actor="C", reason="subject leaves view")

        def switch(**recipient):
            return apply_power_toughness_switch(
                engine, {"op": CHARACTERISTIC_OPERATION, "schema_version": SWITCH_SCHEMA_VERSION, **recipient},
                actor="A", reason="set membership",
            )

        before = authoritative_state_hash(game.state)
        self.assertEqual([], switch(card=hidden.ref))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual([live.ref], switch(cards=[hidden.ref, live.ref], maximum_targets=2))
        self.assertEqual([live.ref], switch(predicate=SWITCH_CREATURE_SET.to_dict()))
        self.assertEqual([live.ref], switch(card=live.ref))
        self.assertTrue(hidden.phased_out)

    def test_excluded_control_subject_and_source_continuity_after_phasing(self):
        # 702.26e,f. A tracked duration ends, even if its source later phases in.
        game = self.session(702260907)
        engine = game.engine
        source = self.add(engine, "Breezekeeper")
        body = self.add(engine, "Generic Bound Body", seat="B")
        self.prepare(game, actor="A", active="A")
        original = source_continuity_snapshot(source)
        grant = ResolutionEffectSource(stack_ref="fixture:continuity", object_id=source.object_id,
                                       logical_object_id=source.logical_object_id)

        def acquire(history):
            return gain_control_of_refs(
                engine, actor="A", object_refs=(body.ref,), controller="A",
                duration=ContinuousEffectDuration.UNTIL_SOURCE_LEAVES,
                source=grant, history_snapshot=history, reason="tracked control",
            )

        self.assertEqual((body.ref,), acquire(original))
        self.assertEqual("A", body.controller)
        phase_out_permanents(engine, (identity(source),), actor="A", reason="source phases")
        self.assertEqual("B", body.controller)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(ControlEffectError):
            gain_control_of_refs(
                engine, actor="C", object_refs=(body.ref, source.ref), controller="C",
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                source=ResolutionEffectSource(stack_ref="fixture:phased"), reason="unfiltered input",
            )
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual((), acquire(original))
        plan = plan_untap_phasing(engine, "A")
        self.assertEqual((identity(source),), commit_untap_phasing(engine, plan))
        self.assertFalse(source.phased_out)
        self.assertEqual("B", body.controller)
        self.assertEqual((), acquire(original))
        self.assertEqual((body.ref,), acquire(source_continuity_snapshot(source)))
        self.assertEqual("A", body.controller)

    def test_skip_leaves_both_sides_of_phasing_untouched_until_actual_untap(self):
        # 702.26m,a,d. A phased token retains its incarnation and counters.
        game = self.session(702260908)
        engine = game.engine
        keeper = self.add(engine, "Breezekeeper")
        stasis = self.add(engine, "Stasis", seat="C")
        ref, = engine.create_token("A", name="Phasing witness", characteristics={
            "type_line": "Token Creature — Bird", "power": "1", "toughness": "1",
        })
        token = engine._resolve_object("A", ref, zones={"battlefield"})
        token.counters["+1/+1"] = 1
        token.tapped = keeper.tapped = True
        original = identity(token)
        phase_out_permanents(engine, (original,), actor="A", reason="before skipped step")
        self._stage_end_step(game, "D")
        start = len(game.state.events)
        self._pass_end_step(game, "A")
        self.assertFalse(any(event.code == "untap.phasing" for event in game.state.events[start:]))
        self.assertTrue(game.state.cards[token.object_id].phased_out)
        self.assertFalse(game.state.cards[keeper.object_id].phased_out)
        self.assertTrue(game.state.cards[keeper.object_id].tapped)
        game = self.replay(game, load=True)
        game.engine.move_card(stasis.object_id, "graveyard")
        self._stage_end_step(game, "D")
        self._pass_end_step(game, "A")
        current = game.state.cards[token.object_id]
        self.assertEqual(original, identity(current))
        self.assertEqual("battlefield", current.zone)
        self.assertFalse(current.phased_out)
        self.assertFalse(current.tapped)
        self.assertEqual({"+1/+1": 1}, current.counters)
        self.assertTrue(game.state.cards[keeper.object_id].phased_out)
        self.replay(game, load=True)

    def test_owner_departure_removes_phased_objects_only_for_that_owner(self):
        # 702.26k,n. The active seat leaves while both objects are out.
        game = self.session(702260909)
        engine = game.engine
        departed = self.add(engine, "Breezekeeper", seat="B")
        survivor = self.add(engine, "Sandbar Crocodile", seat="C")
        phase_out_permanents(engine, (identity(departed), identity(survivor)),
                             actor="D", reason="before departure")
        self._stage_end_step(game, "B")
        self.assertTrue(departed.phased_out)
        self.assertTrue(survivor.phased_out)
        command = {"action_id": "concede", "choices": {"confirm_concede": True}}
        result = game.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("outside", game.state.cards[departed.object_id].zone)
        self.assertTrue(game.state.cards[survivor.object_id].phased_out)
        self._pass_end_step(game, "C")
        self.assertFalse(game.state.cards[survivor.object_id].phased_out)
        self.assertEqual("outside", game.state.cards[departed.object_id].zone)
        self.replay(game, load=True)

    def test_return_to_unchanged_attachment_does_not_report_a_new_attachment(self):
        # 702.26j. A relation transition is the input to any attachment trigger.
        # Check that the real transition owner reports no change on phase-in.
        game = self.session(702260910)
        engine = game.engine
        body = self.add(engine, "Generic Bound Body")
        axe = self.add(engine, "Bonesplitter", seat="B")
        initial = attach_objects(game.state.cards, axe, body, source_timestamp=axe.zone_timestamp,
                                 players=game.state.players)
        self.assertTrue(initial.changed)
        self.prepare(game, actor="A", active="A")
        transitions = []

        def record(*args, **kwargs):
            result = attach_objects(*args, **kwargs)
            transitions.append(result)
            return result

        with patch("quorune.phasing.attach_objects", side_effect=record):
            phase_out_permanents(engine, (identity(body),), actor="C", reason="attachment status")
            self.assertEqual([], transitions)
            self.assertEqual(body.object_id, axe.attached_to)
            self.assertEqual([axe.object_id], body.attachments)
            plan = plan_untap_phasing(engine, "A")
            self.assertCountEqual([identity(body), identity(axe)], commit_untap_phasing(engine, plan))
        restored, = transitions
        self.assertFalse(restored.changed)
        self.assertEqual((body.object_id, body.object_id), (restored.previous_target_id, restored.target_id))
        self.assertEqual(initial.source_timestamp, restored.source_timestamp)
        self.assertEqual([axe.object_id], body.attachments)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertFalse(game.state.stack)

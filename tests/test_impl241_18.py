"""November CR 502.1, 502.3, 502.4 and 503.1a at a four-seat boundary."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.phasing import phase_out_permanent
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.tap_state import TapStateError, prohibit_next_untap
from quorune.untap_step import UntapStepPlan
from quorune.untap_step_coordination import commit_untap_step
from scripts.build_test_database import build_fixture_database
import test_untap_selection_limits as limits


class UntapBoundaryTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = limits.UntapSelectionLimitRuntimeTests.session
    add = limits.UntapSelectionLimitRuntimeTests.add
    checkpoint = limits.UntapSelectionLimitRuntimeTests.checkpoint
    replay = limits.UntapSelectionLimitRuntimeTests.replay
    reject = limits.UntapSelectionLimitRuntimeTests.reject
    choose = limits.UntapSelectionLimitRuntimeTests.choose

    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        path = Path(directory.name) / "untap-boundary.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "phasing-cards.json",
            "untap-selection-limit-cards.json", "spell-history-transformations-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Untap boundary", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def cross_boundary(self, game):
        engine = game.engine
        state = game.state
        state.phase, state.step = "ending", "end_step"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        self.assertEqual("A", state.active_player)
        engine._grant_priority("A")
        engine.pump()
        self.checkpoint(game)
        for seat in "ABCD":
            result = game.act("pilot:" + seat, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("B", game.state.active_player)

    @staticmethod
    def watch(game, seat, label, event, **condition):
        game.engine.schedule_delayed_trigger(
            controller=seat, label=label, event_kind=event, condition=condition,
            stack_template={"label": label},
        )

    def order(self, game, labels):
        self.assertEqual("upkeep", game.state.step)
        self.assertIsNone(game.state.priority_player)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self.assertFalse(game.state.stack)
        for seat in "ACD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        rows = game.packet("pilot:B", full=True)["decision"]["ctx"]["triggers"]
        self.assertCountEqual(labels, [row["label"] for row in rows])
        refs = {row["label"]: row["id"] for row in rows}
        order = [refs[label] for label in labels]
        self.reject(game, "order", "D", triggers=order)
        self.reject(game, "order", "B", triggers=order[:-1])
        result = game.act("pilot:B", {"action_id": "order", "triggers": order})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("B", game.state.priority_player)

    def test_phase_cohort_and_held_trigger_survive_two_distinct_resumes(self):
        game = self.session(502241181)
        engine = game.engine
        returning = self.add(engine, "Generic Bound Plains", seat="D", ref="borrowed")
        engine.change_control(returning.object_id, "B", reason="Control before phasing")
        foreign = self.add(engine, "Generic Bound Plains", seat="C", ref="away")
        for card in (returning, foreign):
            card.tapped = True
            identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
            phase_out_permanent(engine, identity, actor="B", reason="Before the next untap")
        self.assertEqual("B", returning.phasing_record.return_seat)
        self.assertEqual("C", foreign.phasing_record.return_seat)
        outgoing = self.add(engine, "Breezekeeper", seat="B")
        other = self.add(engine, "Sandbar Crocodile", seat="D")
        alternative = self.add(engine, "Generic Bound Plains", seat="B", ref="alternative")
        outgoing.tapped = other.tapped = alternative.tapped = True
        self.add(engine, "Winter Orb", seat="A")
        adepts = [self.add(engine, "Sunlit Adept", seat="B", ref=ref)
                  for ref in ("first-adept", "second-adept")]
        for adept in adepts:
            adept.active_face = "Sunlit Adept"
        game.state.day_night = "day"
        self.watch(game, "B", "Return", "permanent.phases_in", card=returning.ref)
        self.watch(game, "B", "Upkeep", "step.begin", step="upkeep")
        self.cross_boundary(game)
        self.assertEqual("permanent.timestamp_order", game.state.pending_decision.kind)
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        game = self.replay(game, load=True)
        self.reject(game, "order", "B", cards=[adepts[0].ref, adepts[0].ref])
        result = game.act("pilot:B", {"action_id": "order", "cards": [a.ref for a in reversed(adepts)]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("untap.optional_source", game.state.pending_decision.kind)
        self.assertEqual("untap", game.state.step)
        self.assertEqual("night", game.state.day_night)
        self.assertEqual(["Moonlit Adept"] * 2, [game.state.cards[c.object_id].active_face for c in adepts])
        self.assertTrue(game.state.cards[returning.object_id].tapped)
        self.assertEqual(("D", "B"), (game.state.cards[returning.object_id].owner,
                                     game.state.cards[returning.object_id].controller))
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        self.reject(game, "choose", "B", choices={"refs": [foreign.ref]})
        self.reject(game, "choose", "B", choices={"refs": [outgoing.ref]})
        game = self.replay(game, load=True)
        self.choose(game, [returning.ref], actor="B")
        events = [event for event in game.state.events if event.code == "untap.phasing"]
        self.assertEqual([([returning.ref], [outgoing.ref])],
                         [(event.details["in"], event.details["out"]) for event in events])
        for before, phased, tapped in (
            (returning, False, False), (foreign, True, True), (other, False, True),
            (outgoing, True, True), (alternative, False, True),
        ):
            current = game.state.cards[before.object_id]
            self.assertEqual((before.logical_object_id, phased, tapped),
                             (current.logical_object_id, current.phased_out, current.tapped))
        self.order(game, ["Upkeep", "Return"])
        self.assertEqual(["Upkeep", "Return"], [item.label for item in game.state.stack])
        self.replay(game, load=True)

    def test_private_selection_holds_until_reverse_chronology_apnap_order(self):
        game = self.session(502241182)
        engine = game.engine
        self.add(engine, "Static Orb", seat="D")
        first, second, spare, prohibited = [
            self.add(engine, "Generic Bound Plains", seat="B", ref=ref)
            for ref in ("first", "second", "spare", "prohibited")
        ]
        for card in (first, second, spare, prohibited):
            card.tapped = True
        prohibited.counters["stun"] = 1
        prohibit_next_untap(engine, prohibited.ref, actor="B", reason="One actual untap")
        forest = self.add(engine, "Forest", seat="B")
        body = self.add(engine, "Generic Bound Body", seat="B")
        instant = self.add(engine, "Generic Bound Growth", seat="B", zone="hand", ref="hidden-growth")
        self.watch(game, "B", "Start", "step.begin", step="untap")
        self.watch(game, "B", "First", "permanent.untap", card=first.ref)
        self.watch(game, "B", "Second", "permanent.untap", card=second.ref)
        self.watch(game, "B", "Spare", "permanent.untap", card=spare.ref)
        for seat in "ADCB":
            self.watch(game, seat, "Upkeep " + seat, "step.begin", step="upkeep")
        self.cross_boundary(game)
        self.assertEqual("untap.optional_source", game.state.pending_decision.kind)
        self.assertEqual("untap", game.state.step)
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        for seat in "ACD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(instant.ref, json.dumps(packet))
        self.assertEqual(["choose"], [row["id"] for row in
                         game.packet("pilot:B", full=True)["decision"]["legal_actions"]])
        paused = self.replay(game, load=True)
        epoch = game.state.priority_epoch
        cast = "cast:" + instant.ref
        payment = {"targets": [body.ref], "pay": "auto"}
        self.reject(game, cast, "B", **payment)
        self.reject(game, "pass", "B")
        self.reject(game, "choose", "A", choices={"refs": [second.ref, first.ref]})
        self.reject(game, "choose", "B", choices={"refs": [first.ref, prohibited.ref]})
        self.reject(game, "choose", "B", choices={"refs": [first.ref, second.ref, spare.ref]})
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in (first, second, spare, prohibited)))
        self.choose(game, [second.ref, first.ref], actor="B")
        self.assertEqual(epoch, game.state.priority_epoch)
        self.assertEqual([False, False, True, True],
                         [game.state.cards[c.object_id].tapped for c in (first, second, spare, prohibited)])
        blocked = game.state.cards[prohibited.object_id]
        self.assertEqual(1, blocked.counters["stun"])
        self.assertNotIn("does_not_untap_next", blocked.annotations)
        batches = [event.details["objects"] for event in game.state.events if event.code == "permanent.untap"]
        self.assertEqual([[first.ref, second.ref]], batches)
        # Replaying from the preceding checkpoint must also reproduce the
        # same ordering decision after a different legal enumeration of refs.
        game = self.replay(game, load=True)
        labels = ["Upkeep B", "Second", "First", "Start"]
        self.order(game, labels)
        self.assertEqual(epoch + 1, game.state.priority_epoch)
        self.assertEqual(labels + ["Upkeep C", "Upkeep D", "Upkeep A"],
                         [item.label for item in game.state.stack])
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(cast, [action["id"] for action in actions])
        activation = next(row["id"] for row in actions if row["id"].startswith(f"activate:{forest.ref}:"))
        # Try the same genuine action IDs on the loaded pre-designation decision.
        self.reject(paused, activation, "B")
        self.reject(paused, cast, "B", **payment)
        self.assertFalse(paused.state.cards[forest.object_id].tapped)
        self.assertEqual("hand", paused.state.cards[instant.object_id].zone)
        self.assertEqual("untap", paused.state.step)
        self.choose(paused, [first.ref, second.ref], actor="B")
        self.order(paused, labels)
        self.assertEqual([(item.controller, item.label, item.ref) for item in game.state.stack],
                         [(item.controller, item.label, item.ref) for item in paused.state.stack])
        for seat in "ACD":
            self.assertNotIn(instant.ref, json.dumps(paused.packet("pilot:" + seat, full=True)))
        # A positive control for each exact command rules out mere malformed
        # action rejection. Use separate continuations of the same boundary.
        activated = game.act("pilot:B", {"action_id": activation})
        self.assertTrue(activated.ok, activated.summary)
        self.assertTrue(game.state.cards[forest.object_id].tapped)
        self.assertEqual(1, game.state.players["B"].mana_pool.get("G"))
        announced = paused.act("pilot:B", {"action_id": cast, **payment})
        self.assertTrue(announced.ok, announced.summary)
        self.assertEqual("stack", paused.state.cards[instant.object_id].zone)
        self.replay(game, load=True)
        self.replay(paused, load=True)

    def test_malformed_late_duration_cannot_partially_commit_an_earlier_member(self):
        game = self.session(502241183)
        engine = game.engine
        first = self.add(engine, "Generic Bound Plains", ref="early")
        last = self.add(engine, "Generic Bound Plains", ref="late")
        first.tapped = last.tapped = True
        game.state.phase, game.state.step = "beginning", "untap"
        game.state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        last.annotations["does_not_untap_next"] = "invalid"
        before = authoritative_state_hash(game.state)
        with self.assertRaises(TapStateError):
            commit_untap_step(engine, UntapStepPlan("A", (), ()), (), selected_optional_ids=())
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(first.tapped)
        self.assertTrue(last.tapped)

    def test_permission_snapshot_precedes_all_seats_and_stun_replacements(self):
        game = self.session(502241184)
        engine = game.engine
        game.state.phase, game.state.step = "beginning", "untap"
        game.state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        source, stunned, denied, own, other, untouched = [
            self.add(engine, "Generic Bound Plains", seat=seat, ref=ref)
            for seat, ref in (
                ("A", "source"), ("A", "stunned"), ("A", "denied"), ("A", "own"),
                ("C", "extra"), ("D", "untouched"),
            )
        ]
        for card in (source, stunned, denied, own, other, untouched):
            card.tapped = True
        stunned.counters["stun"] = denied.counters["stun"] = 1
        other.annotations["does_not_untap_next"] = True
        plan = UntapStepPlan("A", (), (other.object_id,))
        reads = []

        def permission(host, card):
            # Stand in for a continuous rule that stops applying when the
            # first permanent untaps. Earlier members cannot affect this read.
            reads.append((card.ref, source.tapped, stunned.counters.get("stun", 0)))
            if card is denied:
                return not source.tapped
            return source.tapped

        with patch("quorune.rules.untap_permissions.untap_is_permitted", side_effect=permission):
            commit_untap_step(engine, plan, (), selected_optional_ids=())
        self.assertEqual([(card.ref, True, 1) for card in (source, stunned, denied, own, other)], reads)
        self.assertFalse(source.tapped)
        self.assertFalse(own.tapped)
        self.assertFalse(other.tapped)
        self.assertTrue(other.annotations["does_not_untap_next"])
        self.assertTrue(untouched.tapped)
        self.assertTrue(stunned.tapped)
        self.assertNotIn("stun", stunned.counters)
        self.assertTrue(denied.tapped)
        self.assertEqual(1, denied.counters["stun"])
        batches = [event.details["objects"] for event in game.state.events if event.code == "permanent.untap"]
        self.assertEqual([[source.ref, own.ref], [other.ref]], batches)

    def test_skipped_upkeep_releases_held_trigger_at_draw_priority(self):
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec

        game = self.session(502241185)
        game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.UPKEEP))
        land = self.add(game.engine, "Generic Bound Plains", seat="B", ref="skip-witness")
        land.tapped = True
        self.watch(game, "B", "Held", "permanent.untap", card=land.ref)
        self.watch(game, "B", "Skipped", "step.begin", step="upkeep")
        before = len(game.state.players["B"].zones["hand"])
        self.cross_boundary(game)
        self.assertEqual(("draw", "B"), (game.state.step, game.state.priority_player))
        self.assertEqual(before + 1, len(game.state.players["B"].zones["hand"]))
        self.assertFalse(game.state.cards[land.object_id].tapped)
        self.assertEqual(["Held"], [item.label for item in game.state.stack])
        self.assertFalse(game.state.scheduled_turn_skips)
        self.replay(game, load=True)

    def test_optional_stun_spends_a_limit_without_a_second_choice_or_trigger(self):
        for take_optional in (False, True):
            with self.subTest(take_optional=take_optional):
                game = self.session(502241186)
                self.add(game.engine, "Imi Statue", seat="D")
                required = self.add(game.engine, "Generic Limit Artifact", seat="B", ref="required")
                optional = self.add(game.engine, "Generic Limit Optional Artifact", seat="B", ref="may")
                free = self.add(game.engine, "Generic Bound Plains", seat="B", ref="outside")
                required.tapped = optional.tapped = free.tapped = True
                optional.counters["stun"] = 2
                for card in (required, optional, free):
                    self.watch(game, "C" if card is free else "B", "Observed " + card.ref,
                               "permanent.untap", card=card.ref)
                self.cross_boundary(game)
                self.assertEqual("untap.optional_source", game.state.pending_decision.kind)
                self.assertIsNone(game.state.priority_player)
                self.assertTrue(game.state.cards[free.object_id].tapped)
                for refs in ([], [free.ref], [required.ref, optional.ref], [optional.ref, optional.ref]):
                    self.reject(game, "choose", "B", choices={"refs": refs})
                game = self.replay(game, load=True)
                self.choose(game, [optional.ref if take_optional else required.ref], actor="B")
                self.assertEqual(("upkeep", "B"), (game.state.step, game.state.priority_player))
                self.assertFalse(game.state.cards[free.object_id].tapped)
                self.assertEqual(take_optional, game.state.cards[required.object_id].tapped)
                current = game.state.cards[optional.object_id]
                self.assertTrue(current.tapped)
                self.assertEqual(1 if take_optional else 2, current.counters["stun"])
                expected = ["Observed outside"] if take_optional else ["Observed required", "Observed outside"]
                self.assertEqual(expected, [item.label for item in game.state.stack])
                self.replay(game, load=True)

    def test_unlimited_optional_resume_holds_one_batch_and_consumes_one_duration(self):
        game = self.session(502241187)
        engine = game.engine
        optional = self.add(engine, "Generic Limit Optional Artifact", seat="B", ref="choice")
        blocked = self.add(engine, "Generic Bound Plains", seat="B", ref="twice")
        ordinary = self.add(engine, "Generic Bound Plains", seat="B", ref="ordinary")
        optional.tapped = blocked.tapped = ordinary.tapped = True
        prohibit_next_untap(engine, blocked.ref, actor="B", reason="Two physical untaps", step_count=2)
        self.watch(game, "B", "Untap start", "step.begin", step="untap")
        self.watch(game, "B", "Chosen", "permanent.untap", card=optional.ref)
        self.watch(game, "B", "Upkeep", "step.begin", step="upkeep")
        self.cross_boundary(game)
        self.assertEqual("untap.optional_source", game.state.pending_decision.kind)
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        self.assertTrue(game.state.cards[ordinary.object_id].tapped)
        self.assertEqual(2, game.state.cards[blocked.object_id].annotations["does_not_untap_next"])
        self.reject(game, "choose", "B", choices={"refs": [ordinary.ref]})
        declined = self.replay(game, load=True)
        for branch, selected, labels in (
            (game, [optional.ref], ["Upkeep", "Chosen", "Untap start"]),
            (declined, [], ["Untap start", "Upkeep"]),
        ):
            with self.subTest(selected=selected):
                self.choose(branch, selected, actor="B")
                self.assertFalse(branch.state.cards[ordinary.object_id].tapped)
                self.assertEqual(not selected, branch.state.cards[optional.object_id].tapped)
                current = branch.state.cards[blocked.object_id]
                self.assertTrue(current.tapped)
                self.assertIs(current.annotations["does_not_untap_next"], True)
                self.order(branch, labels)
                self.assertEqual(labels, [item.label for item in branch.state.stack])
                self.replay(branch, load=True)

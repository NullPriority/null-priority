from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.untap_step_templates import static_turn_step_skip_handler
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.replacement.model import ReplacementEffectError
from quorune.replacement.replay import ReplacementContinuation
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.untap_steps import STATIC_STEP_SKIP_CAPABILITY, StaticTurnStepSkipHandler
from quorune.turn_skip_model import TurnBoundary, TurnSkipScope, TurnSkipSpec
from quorune.turn_skip_replacements import drain_skip_followups, schedule_skip_then_lose_life
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database


class StaticStepSkipCompilerTests(unittest.TestCase):
    def test_closed_step_scope_and_hellbent_descriptors(self):
        handler = StaticTurnStepSkipHandler()
        for text, step, scope, empty in (
            ("Skip your draw step.", "draw", "source_controller", False),
            ("Players skip their untap steps.", "untap", "all_players", False),
            ("Each player skips their untap step.", "untap", "all_players", False),
            ("Players skip their upkeep steps.", "upkeep", "all_players", False),
            ("Hellbent — Skip your upkeep step if you have no cards in hand.", "upkeep", "source_controller", True),
        ):
            with self.subTest(text=text):
                _, descriptor, capability = static_turn_step_skip_handler(text)
                value = handler.validate(descriptor)
                self.assertEqual((step, scope, empty), (value.step, value.scope, value.requires_empty_hand))
                self.assertEqual(STATIC_STEP_SKIP_CAPABILITY, capability)
        for text in (
            "Target player skips their next draw step.",
            "Skip your next untap step.",
            "If you would draw a card, skip that draw instead.",
            "Skip your draw step if you have no cards in hand.",
            "Players skip their cleanup steps.",
        ):
            self.assertIsNone(static_turn_step_skip_handler(text))
        _, descriptor, _ = static_turn_step_skip_handler("Skip your draw step.")
        for changed in ({"schema_version": True}, {"step": "cleanup"}, {"scope": "target_player"},
                        {"requires_empty_hand": 1}, {"requires_empty_hand": True}, {"player": "A"}):
            with self.subTest(changed=changed), self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, **changed})


class StaticStepSkipNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "static-step-skips.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/static-step-skip-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Static step skips", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 32),
        ], ["Generic Bound Commander"])

    def end_step_before(self, session, seat):
        previous = session.state.turn_order[session.state.turn_order.index(seat) - 1]
        self.prepare(session, actor=previous, active=previous)
        state = session.state
        state.last_normal_turn_player = previous
        if state.current_turn is not None:
            state.current_turn = replace(state.current_turn, player=previous)
        state.phase, state.step = "ending", "end_step"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        session.engine.permissions.invalidate_current()
        state.pending_decision = None
        session.engine._grant_priority(previous)
        session.engine.pump()
        self.checkpoint(session)

    def first_main(self, session, seat):
        self.until(session, lambda s: (s.state.active_player, s.state.phase) == (seat, "precombat_main"))

    def began(self, session, step):
        return any(
            event.code == "step.begin" and event.turn_sequence == session.state.turn_sequence
            and event.phase == "beginning" and event.step == step
            for event in session.state.events
        )

    def test_actual_draw_and_global_upkeep_skips_retain_held_triggers_and_other_seats_draw(self):
        for seat in "AB":
            with self.subTest(seat=seat):
                session = self.session(719001)
                session.state.config.semantic_policy = "trusted_only"
                sovereign = self.add(session.engine, "Infernal Sovereign")
                hub = self.add(session.engine, "Eon Hub", seat="B")
                for card in (sovereign, hub):
                    self.assert_closed(session, card)
                wake = self.add(session.engine, "Wake Thrasher")
                land = self.add(session.engine, "Mountain")
                land.tapped = True
                self.assert_closed(session, wake)
                self.end_step_before(session, seat)
                hand = len(session.state.players[seat].zones["hand"])
                self.first_main(session, seat)
                self.assertFalse(self.began(session, "upkeep"))
                self.assertEqual(seat == "B", self.began(session, "draw"))
                self.assertEqual(hand + int(seat == "B"), len(session.state.players[seat].zones["hand"]))
                if seat == "A":
                    self.assertEqual([wake.object_id], [item.source_object_id for item in session.state.stack])
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(2, session.engine._numeric_stat(wake.object_id, "power"))
                self.replay(session, load=True)

    def test_actual_stasis_skips_untap_until_its_upkeep_payment_is_declined(self):
        session = self.session(719002)
        session.state.config.semantic_policy = "trusted_only"
        stasis = self.add(session.engine, "Stasis")
        lands = {seat: self.add(session.engine, "Mountain", seat=seat, ref=f"stasis-{seat}")
                 for seat in "AB"}
        for land in lands.values():
            land.tapped = True
        for object_id in tuple(session.state.players["A"].zones["hand"][5:]):
            session.engine.move_card(object_id, "library", log=False)
        self.assert_closed(session, stasis)
        program = next(item for item in session.engine.semantics.programs_for_oracle(stasis.oracle_id)
                       if item.event == "turn.step.skip")
        self.assertEqual([STATIC_STEP_SKIP_CAPABILITY], list(program.capability_dependencies))
        missing = replace(program, capability_dependencies=[], capability_closure=None)
        binding = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile="commander_review")
        self.assertIn(f"capability:undeclared_runtime_dependency:{STATIC_STEP_SKIP_CAPABILITY}", binding["blockers"])
        self.end_step_before(session, "A")

        self.until(session, lambda s: s.state.pending_decision.kind == "semantic.choice")
        self.assertFalse(self.began(session, "untap"))
        self.assertTrue(self.began(session, "upkeep"))
        self.assertTrue(session.state.cards[lands["A"].object_id].tapped)
        session = self.replay(session, load=True)
        result = session.act("pilot:A", {"action_id": "choose", "pay": False})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[stasis.object_id].zone)
        self.first_main(session, "B")
        self.assertTrue(self.began(session, "untap"))
        self.assertFalse(session.state.cards[lands["B"].object_id].tapped)
        self.replay(session, load=True)

    def test_actual_hellbent_checks_current_hand_before_the_upkeep(self):
        for empty in (True, False):
            with self.subTest(empty=empty):
                session = self.session(719003)
                session.state.config.semantic_policy = "trusted_only"
                source = self.add(session.engine, "Gibbering Descent")
                self.assert_closed(session, source)
                for object_id in tuple(session.state.players["A"].zones["hand"]):
                    session.engine.move_card(object_id, "library", log=False)
                private = None if empty else self.add(session.engine, "Generic Bound Body", zone="hand")
                self.end_step_before(session, "A")
                if empty:
                    self.first_main(session, "A")
                    self.assertFalse(self.began(session, "upkeep"))
                    self.assertEqual(40, session.state.players["A"].life)
                else:
                    self.until(session, lambda s: any(item.source_object_id == source.object_id
                                                      for item in s.state.stack))
                    self.assertTrue(self.began(session, "upkeep"))
                    self.assertIsNotNone(self.resolve(session))
                    self.assertEqual(["pilot:A"], list(session.pending_principals()))
                    self.assertNotIn(private.ref, json.dumps(session.packet("pilot:D", full=True)))
                    command = {"action_id": "choose", "cards": [private.ref]}
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    result = session.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(39, session.state.players["A"].life)
                    self.assertEqual("graveyard", session.state.cards[private.object_id].zone)
                self.replay(session, load=True)

    def test_scheduler_omission_mutant_is_killed(self):
        with patch("quorune.turn_skip_replacements.current_step_is_skipped", return_value=False):
            with self.assertRaises(AssertionError):
                self.test_actual_stasis_skips_untap_until_its_upkeep_payment_is_declined()

    def _trim_hand(self, session, seat):
        # Leave room for successive turn-based draws without a cleanup choice.
        for object_id in tuple(session.state.players[seat].zones["hand"][4:]):
            session.engine.move_card(object_id, "library", log=False)

    def test_skip_created_during_upkeep_waits_for_next_occurrence(self):
        session = self.session(61410231)
        self._trim_hand(session, "A")
        self.end_step_before(session, "A")
        self.until(session, lambda s: s.state.active_player == "A" and s.state.step == "upkeep")
        started = session.state.turn_sequence
        engine = session.engine
        engine.turn_steps.schedule_extra_turn("A")
        grant = engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.UPKEEP))
        self.checkpoint(session)
        self.first_main(session, "A")
        self.assertTrue(self.began(session, "upkeep"))
        self.assertEqual([grant], session.state.scheduled_turn_skips)
        self.until(session, lambda s: s.state.turn_sequence > started and s.state.phase == "precombat_main")
        self.assertEqual("A", session.state.active_player)
        self.assertFalse(self.began(session, "upkeep"))
        self.assertTrue(self.began(session, "draw"))
        self.assertFalse(session.state.scheduled_turn_skips)
        self.first_main(session, "B")
        self.assertTrue(self.began(session, "upkeep"))
        self.replay(session, load=True)

    def test_two_skips_retain_only_next_upkeep_trigger_until_third_turn(self):
        session = self.session(61410232)
        self._trim_hand(session, "A")
        self.end_step_before(session, "A")
        engine = session.engine
        initial = session.state.turn_sequence
        for _ in range(2):
            engine.turn_steps.schedule_extra_turn("A")
        first, second = [
            engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.UPKEEP))
            for _ in range(2)
        ]
        for label, expiry in (("Next actual upkeep", None), ("First turn only", initial + 1)):
            engine.schedule_delayed_trigger(
                controller="A", label=label, event_kind="step.begin",
                condition={"phase": "beginning", "step": "upkeep", "player": "controller"},
                stack_template={"label": label}, expires_turn_sequence=expiry,
            )
        self.checkpoint(session)
        self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
        self.assertEqual(["pilot:A"], list(session.pending_principals()))
        self.assertEqual([first, second], session.state.scheduled_turn_skips)
        result = session.act("pilot:A", {"action_id": "choose", "replacement": second.grant_id})
        self.assertTrue(result.ok, result.summary)
        for offset, remaining in ((1, [first]), (2, [])):
            self.until(session, lambda s: s.state.turn_sequence == initial + offset
                       and s.state.phase == "precombat_main")
            self.assertEqual("A", session.state.active_player)
            self.assertFalse(self.began(session, "upkeep"))
            self.assertEqual(remaining, session.state.scheduled_turn_skips)
            self.assertFalse(session.state.stack)
            self.assertTrue(any(t.active and t.label == "Next actual upkeep" for t in session.state.delayed_triggers))
        self.until(session, lambda s: s.state.turn_sequence == initial + 3 and s.state.step == "upkeep")
        self.assertEqual("A", session.state.active_player)
        self.assertEqual(["Next actual upkeep"], [item.label for item in session.state.stack])
        self.assertFalse(any(t.active for t in session.state.delayed_triggers))
        self.replay(session, load=True)

    def test_skip_followup_crosses_suspended_skipped_upkeep_before_draw(self):
        session = self.session(61410233)
        self.end_step_before(session, "A")
        engine = session.engine
        hand = len(session.state.players["A"].zones["hand"])
        # Schedule out of execution order to distinguish FIFO by occurrence.
        upkeep = schedule_skip_then_lose_life(engine, "A", TurnBoundary.UPKEEP, 3)
        other = engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.UPKEEP))
        schedule_skip_then_lose_life(engine, "A", TurnBoundary.UNTAP, 2)
        self.checkpoint(session)
        self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
        self.assertEqual(40, session.state.players["A"].life)
        self.assertEqual([upkeep, other], session.state.scheduled_turn_skips)
        self.assertFalse(self.began(session, "untap"))
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        before = authoritative_state_hash(session.state)
        command = {"action_id": "choose", "replacement": upkeep.grant_id}
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertFalse(session.act("pilot:A", {**command, "replacement": "stale"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.first_main(session, "A")
        self.assertFalse(self.began(session, "upkeep"))
        self.assertEqual([other], session.state.scheduled_turn_skips)
        self.assertEqual(35, session.state.players["A"].life)
        self.assertEqual(hand + 1, len(session.state.players["A"].zones["hand"]))
        events = [e for e in session.state.events if e.turn_sequence == session.state.turn_sequence]
        draw = next(i for i, e in enumerate(events) if e.code == "step.begin" and e.step == "draw")
        self.assertEqual([("draw", "effect.life", -2), ("draw", "effect.life", -3)], [
            (e.step, e.code, e.details.get("delta")) for e in events[draw + 1:draw + 3]
        ])
        self.replay(session, load=True)

    def test_normal_and_extra_turn_skips_share_consumption_and_keep_rotation(self):
        session = self.session(61410234)
        self.end_step_before(session, "A")
        engine = session.engine
        initial = session.state.turn_sequence
        extra = engine.turn_steps.schedule_extra_turn("C")
        first = schedule_skip_then_lose_life(engine, "C", TurnBoundary.TURN, 4)
        second = engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.TURN))
        self.checkpoint(session)
        self.first_main(session, "B")
        self.assertEqual(initial + 1, session.state.turn_sequence)
        self.assertEqual("B", session.state.last_normal_turn_player)
        self.assertEqual(36, session.state.players["C"].life)
        self.assertEqual(40, session.state.players["B"].life)
        self.assertFalse(session.state.scheduled_turn_skips)
        skipped = [e for e in session.state.events if e.code == "turn.skip.applied"]
        self.assertEqual([("C", True, first.grant_id), ("A", False, second.grant_id)], [
            (e.actor, e.details["extra"], e.details["grant"]) for e in skipped
        ])
        self.assertEqual(extra.turn_id, skipped[0].details["turn"])
        loss, = (e for e in session.state.events if e.code == "effect.life")
        self.assertEqual(("B", "untap", initial + 1), (loss.active_player, loss.step, loss.turn_sequence))
        self.replay(session, load=True)

    def test_skip_next_combat_after_combat_started_expires_this_turn_only(self):
        session = self.session(61410235)
        self._trim_hand(session, "A")
        self.end_step_before(session, "A")
        self.until(session, lambda s: s.state.active_player == "A" and s.state.step == "beginning_combat")
        engine = session.engine
        current = session.state.turn_sequence
        engine.turn_steps.schedule_extra_turn("A")
        engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.COMBAT, TurnSkipScope.THIS_TURN))
        schedule_skip_then_lose_life(engine, "A", TurnBoundary.COMBAT, 1)
        self.checkpoint(session)
        self.until(session, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(current, session.state.turn_sequence)
        self.assertEqual(40, session.state.players["A"].life)
        self.assertEqual(2, len(session.state.scheduled_turn_skips))
        self.until(session, lambda s: s.state.turn_sequence == current + 1 and s.state.phase == "postcombat_main")
        self.assertFalse(session.state.scheduled_turn_skips)
        self.assertFalse(any(e.code == "step.begin" and e.phase == "combat" and e.turn_sequence == current + 1
                             for e in session.state.events))
        self.assertEqual(39, session.state.players["A"].life)
        loss, = (e for e in session.state.events if e.code == "effect.life")
        self.assertEqual(("postcombat_main", "main"), (loss.phase, loss.step))
        self.replay(session, load=True)

    def test_static_choice_does_not_arm_unselected_skip_followup(self):
        session = self.session(61410236)
        hub = self.add(session.engine, "Eon Hub", seat="B")
        self.assert_closed(session, hub)
        self.end_step_before(session, "A")
        grant = schedule_skip_then_lose_life(session.engine, "A", TurnBoundary.UPKEEP, 2)
        self.checkpoint(session)
        self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        static, = [option["id"] for option in options if option["source"] == hub.ref]
        result = session.act("pilot:A", {"action_id": "choose", "replacement": static})
        self.assertTrue(result.ok, result.summary)
        self.first_main(session, "A")
        self.assertFalse(self.began(session, "upkeep"))
        self.assertTrue(self.began(session, "draw"))
        self.assertEqual(40, session.state.players["A"].life)
        self.assertEqual([grant], session.state.scheduled_turn_skips)
        self.replay(session, load=True)

    def test_counted_normal_turn_offers_plain_or_rider_and_preserves_the_other(self):
        for use_rider in (False, True):
            with self.subTest(use_rider=use_rider):
                session = self.session(61410238)
                self.end_step_before(session, "A")
                engine = session.engine
                spec = TurnSkipSpec(TurnBoundary.TURN)
                grant = schedule_skip_then_lose_life(engine, "A", TurnBoundary.TURN, 3)
                merged = engine.turn_steps.schedule_skip("A", spec)
                self.assertEqual(2, merged.spec.count)
                self.checkpoint(session)
                self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
                options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                rider, = [o["id"] for o in options if "then lose 3 life" in o["label"]]
                self.assertEqual({grant.grant_id, rider}, {o["id"] for o in options})
                for seat in "BCD":
                    self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
                session = self.replay(session, load=True)
                raw = session.state.pending_decision.continuation
                for changes in ({"source": "forged"}, {"extra": True}, {"extra": 0}):
                    altered = {**raw, "held_turn_entry": {**raw["held_turn_entry"], **changes}}
                    with self.assertRaises(ReplacementEffectError):
                        ReplacementContinuation.from_dict(altered)
                before = authoritative_state_hash(session.state)
                command = {"action_id": "choose", "replacement": rider if use_rider else grant.grant_id}
                self.assertFalse(session.act("pilot:B", command).ok)
                self.assertFalse(session.act("pilot:A", {**command, "replacement": "stale"}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = session.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.first_main(session, "B")
                self.assertEqual([grant], session.state.scheduled_turn_skips)
                self.assertEqual(37 if use_rider else 40, session.state.players["A"].life)
                self.assertEqual(40, session.state.players["B"].life)
                self.assertEqual(int(not use_rider), sum(
                    row.get("kind") == "turn.skip.then_lose_life" for row in session.state.annotations
                ))
                self.replay(session, load=True)

    def test_extra_then_normal_skip_spends_both_with_one_loss_at_first_actual_step(self):
        session = self.session(61410239)
        self.end_step_before(session, "A")
        engine = session.engine
        engine.turn_steps.schedule_extra_turn("A")
        grant = engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.TURN))
        schedule_skip_then_lose_life(engine, "A", TurnBoundary.TURN, 3)
        schedule_skip_then_lose_life(engine, "B", TurnBoundary.UNTAP, 2)
        self.checkpoint(session)
        self.until(session, lambda s: s.state.pending_decision.kind == "replacement.order")
        session = self.replay(session, load=True)
        result = session.act("pilot:A", {"action_id": "choose", "replacement": grant.grant_id})
        self.assertTrue(result.ok, result.summary)
        self.first_main(session, "B")
        self.assertFalse(self.began(session, "untap"))
        self.assertFalse(session.state.scheduled_turn_skips)
        self.assertEqual([True, False], [
            e.details["extra"] for e in session.state.events if e.code == "turn.skip.applied" and e.actor == "A"
        ])
        events = session.state.events
        start = next(i for i, e in enumerate(events) if e.code == "step.begin"
                     and e.turn_sequence == session.state.turn_sequence)
        self.assertEqual([("A", "upkeep", -3), ("B", "upkeep", -2)], [
            (e.actor, e.step, e.details.get("delta")) for e in events[start + 1:start + 3]
            if e.code == "effect.life"
        ])
        self.assertEqual((37, 38), tuple(session.state.players[seat].life for seat in "AB"))
        self.replay(session, load=True)

    def test_corrupt_or_coalesced_followups_fail_before_consumption(self):
        session = self.session(61410237)
        engine = session.engine
        initial = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            schedule_skip_then_lose_life(engine, "A", TurnBoundary.UPKEEP, True)
        self.assertEqual(initial, authoritative_state_hash(session.state))
        grant = schedule_skip_then_lose_life(engine, "A", TurnBoundary.TURN, 2)
        before = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            schedule_skip_then_lose_life(engine, "A", TurnBoundary.TURN, 3)
        self.assertEqual(before, authoritative_state_hash(session.state))
        row = session.state.annotations[-1]
        for change in ({"schema_version": True}, {"amount": 0}, {"unexpected": 1},
                       {"due_turn": session.state.turn_sequence}, {"grant_id": "missing"}):
            with self.subTest(change=change):
                session.state.annotations[-1] = {**row, **change}
                with self.assertRaises(GameRuleError):
                    drain_skip_followups(engine)
                self.assertEqual([grant], session.state.scheduled_turn_skips)
                self.assertEqual(40, session.state.players["A"].life)
        session.state.annotations[-1] = row
        session.state.annotations.append(dict(row))
        with self.assertRaises(GameRuleError):
            drain_skip_followups(engine)
        self.assertEqual([grant], session.state.scheduled_turn_skips)
        self.assertEqual(40, session.state.players["A"].life)

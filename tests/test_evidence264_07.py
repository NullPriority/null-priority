"""Boundary witnesses for simultaneous returns and life accounting."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from quorune.commander import initial_commander_state
from quorune.conditional_exile_model import ConditionalExileBinding
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.life_gain_permission import ResolvedLifeGainProhibition
from quorune.life_state import (
    LifeChange, LifeStateError, commit_life_changes, commit_life_payments,
    plan_life_changes, prepare_life_payment,
)
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.phasing import phase_out_permanents
from quorune.rules import phase_occurrence_events
from quorune.zone_transitions import ZoneTransitionOwner


def identity(card):
    return ContinuousObjectIdentity(card.object_id, card.logical_object_id)


class DepartureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as Actions

        Actions.setUpClass()
        cls.addClassCleanup(Actions.tearDownClass)
        cls.actions = Actions()

    def test_commander_life_before_opening_draws(self):
        for order in ("DA", "CADB"):
            with self.subTest(order=order):
                decks = {s: deepcopy(self.actions.deck) for s in order}
                state = initial_commander_state(self.actions.db, decks, first_player="A")
                self.assertEqual({s: 40 for s in order},
                                 {s: p.life for s, p in state.players.items()})
                for player in state.players.values():
                    self.assertFalse(player.zones["hand"])

    def pair(self, engine, source_seat, seat):
        source = self.actions.add(engine, "Generic Bound Mentor", seat=source_seat,
                                  ref="source-" + source_seat)
        body = self.actions.add(engine, "Generic Bound Body", seat=seat, ref="held-" + seat)
        return source, body

    def test_separate_exile_releases_use_distinct_entry_times(self):
        engine = self.actions.session(2640701).engine
        owner = ZoneTransitionOwner(engine)
        pairs = [self.pair(engine, *seats) for seats in ("AB", "CD")]
        # Establish an explicit nonowner entry through the actual move coordinator.
        borrowed = pairs[0][1]
        owner.move_card(borrowed.object_id, "hand", reason="prepare borrowed entry")
        owner.move_cards_simultaneously(((borrowed.object_id, "battlefield"),),
                                        destination_controllers={borrowed.object_id: "C"},
                                        reason="enter under another player's control")
        self.assertEqual(("B", "C"), (borrowed.owner, borrowed.controller))
        for source, card in pairs:
            owner.move_card(card.object_id, "exile", reason="hold until departure")
            held = ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
            owner.remember_conditional_exile(ConditionalExileBinding(
                "until-" + source.ref, identity(source), (held,)))
        (first, one), (second, two) = pairs
        retained = identity(two)
        owner.move_card(first.object_id, "hand", reason="first departure")
        self.assertEqual(("battlefield", "B", "exile", retained),
                         (one.zone, one.controller, two.zone, identity(two)))
        self.assertFalse(engine.state.stack)
        entered = identity(one)
        owner.move_card(second.object_id, "hand", reason="second departure")
        self.assertEqual(("battlefield", "D", entered), (two.zone, two.controller, identity(one)))
        self.assertLess(one.zone_timestamp, two.zone_timestamp)
        self.assertFalse(engine.state.stack)

    def test_joint_phase_ins_are_visible_before_trigger_collection_in_either_order(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                engine = self.actions.session(2640702).engine
                order = ("CD", "AB") if reverse else ("AB", "CD")
                pairs = [self.pair(engine, *seats) for seats in order]
                for source, card in pairs:
                    self.assertEqual((card.ref,), phase_out_permanents(
                        engine, (identity(card),), actor=source.controller, reason="hold",
                        departure_hold=identity(source), linked_phase_in_tapped=card.owner == "B"))
                bodies = sorted((card for _, card in pairs), key=lambda c: c.ref)
                before = tuple(map(identity, bodies))
                collect = phase_occurrence_events.collect_phase_in_triggers
                observed = []

                def observe(host, objects):
                    observed.append((tuple(objects), tuple(c.phased_out for c in bodies),
                                     tuple(c.tapped for c in bodies)))
                    return collect(host, objects)

                self.assertTrue(all(c.phased_out for c in bodies))
                with patch.object(phase_occurrence_events, "collect_phase_in_triggers", observe):
                    ZoneTransitionOwner(engine).move_cards_simultaneously(
                        tuple((source.object_id, "hand") for source, _ in pairs),
                        reason="joint departure")
                self.assertEqual([(before, (False, False), (True, False))], observed)
                self.assertEqual(before, tuple(map(identity, bodies)))
                self.assertTrue(all(c.phasing_record is None for c in bodies))
                self.assertFalse(engine.state.stack)

    def test_separate_phase_releases_leave_the_other_instruction_intact(self):
        engine = self.actions.session(2640703).engine
        owner = ZoneTransitionOwner(engine)
        first, one = self.pair(engine, "A", "B")
        second, two = self.pair(engine, "C", "D")
        for source, card in ((first, one), (second, two)):
            phase_out_permanents(engine, (identity(card),), actor=source.controller,
                                 reason="hold", departure_hold=identity(source))
        self.assertTrue(one.phased_out and two.phased_out)
        owner.move_card(first.object_id, "hand", reason="first departure")
        self.assertFalse(one.phased_out)
        self.assertTrue(two.phased_out)
        self.assertEqual(identity(second), two.phasing_record.battlefield_departure_hold)
        owner.move_card(second.object_id, "hand", reason="second departure")
        self.assertFalse(two.phased_out)
        events = [e.details["in"] for e in engine.state.events if e.code == "permanent.phase_in"]
        self.assertEqual([[one.ref], [two.ref]], events)


class LifeTests(unittest.TestCase):
    def test_zero_team_payments_under_prohibition_record_no_loss(self):
        from test_impl241_15 import giant

        for total in (-2, 0, 7):
            with self.subTest(total=total):
                host = giant()
                commit_life_changes(host, plan_life_changes(host, (LifeChange("A", total - 30),)))
                host._semantic_event_sources = lambda **kwargs: ()
                host.state.continuous_effects = [
                    ResolvedLifeGainProhibition("effect", "source", 1, "A", ("A",),
                                                affected_player_relation="controller")]
                history = []
                host._record_turn_history = lambda event, **data: history.append((event, data))
                with self.assertRaises(LifeStateError):
                    prepare_life_payment(host, "B", 1)
                zeros = tuple(prepare_life_payment(host, s, 0) for s in "AB")
                transitions = commit_life_payments(host, zeros)
                self.assertEqual([(total, total)] * 2, [(t.before, t.after) for t in transitions])
                self.assertEqual([], history)
                commit_life_payments(host, (prepare_life_payment(host, "D", 30),))
                self.assertEqual([total, total, 0, 0], [host.state.players[s].life for s in "ABCD"])
                self.assertEqual([("player_lost_life", {"target": "D", "target_kind": "player",
                                                       "amount": 30})], history)

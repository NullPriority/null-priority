"""Hermetic unit tests for already-implemented CR 700.10, 700.11, and 701.x rules (Wave 11)."""

from __future__ import annotations

from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quorune.activation_usage import (
    ActivationUsageError,
    permanent_activated_this_turn,
    record_permanent_activation,
    restore_permanent_activation,
)
from quorune.compiler.public_history_conditions import fixed_public_history_condition
from quorune.connive import CONNIVE_CAPABILITY, CONNIVE_OPERATION, connive_trigger_departure_context
from quorune.exert_model import EXERT_PLAYER_ANNOTATION
from quorune.rules.live_modifier_quantities import _is_transformed_permanent
from quorune.tap_state import (
    TapStateError,
    exert_permanent,
    expire_exert_untap_restrictions,
)


class ActivatedThisTurnTests(unittest.TestCase):
    """CR 700.10 — permanent 'that was activated this turn'."""

    def test_follows_incarnation_across_controller_change_and_rejects_future_turn(self):
        source = NS(zone="battlefield", logical_object_id="p1@1", annotations={})
        self.assertFalse(permanent_activated_this_turn(source, turn_sequence=3))
        previous = record_permanent_activation(source, "p1@1", 3)
        self.assertTrue(permanent_activated_this_turn(source, turn_sequence=3))
        self.assertFalse(permanent_activated_this_turn(source, turn_sequence=4))
        # Controller change or lost ability does not change incarnation identity.
        source.controller = "B"
        self.assertTrue(permanent_activated_this_turn(source, turn_sequence=3))
        # Leaving battlefield produces False (and a new incarnation won't match).
        source.zone = "graveyard"
        self.assertFalse(permanent_activated_this_turn(source, turn_sequence=3))
        source.zone = "battlefield"
        source.logical_object_id = "p1@2"
        self.assertFalse(permanent_activated_this_turn(source, turn_sequence=3))
        source.logical_object_id = "p1@1"
        with self.assertRaises(ActivationUsageError):
            permanent_activated_this_turn(source, turn_sequence=2)
        restore_permanent_activation(source, previous)
        self.assertFalse(permanent_activated_this_turn(source, turn_sequence=3))


class DescendedConditionTests(unittest.TestCase):
    """CR 700.11 — 'descended this turn' and descent-count compilation."""

    def test_descended_and_counted_descended_compile_permanent_card_graveyard_arrivals(self):
        once = fixed_public_history_condition("you descended this turn")
        self.assertIsNotNone(once)
        self.assertEqual("card_arrived_graveyard", once.history_query.event)
        self.assertEqual("controller", once.history_query.relation)
        self.assertEqual(1, once.amount)
        expected_types = ("artifact", "battle", "creature", "enchantment", "land", "planeswalker")
        self.assertEqual(expected_types, once.history_query.types_any)
        four = fixed_public_history_condition("you descended four or more times this turn")
        self.assertIsNotNone(four)
        self.assertEqual(4, four.amount)
        self.assertEqual(expected_types, four.history_query.types_any)


class TransformedPermanentTests(unittest.TestCase):
    """CR 701.27h — 'transformed permanent' checks physical back face on battlefield."""

    def test_transformed_only_when_battlefield_face_up_unmerged_back_face(self):
        record = NS(layout="transform", faces=({"name": "Front"}, {"name": "Back"}))
        host = NS(card_db=NS(by_oracle_id=lambda oid: record))
        card = NS(
            zone="battlefield", phased_out=False, face_down=False,
            permanent_composition=None, is_token=False, oracle_id="o1", active_face="Back",
        )
        self.assertTrue(_is_transformed_permanent(host, card))
        card.active_face = "Front"
        self.assertFalse(_is_transformed_permanent(host, card))
        card.active_face = "Back"
        for field, val in (("zone", "graveyard"), ("phased_out", True), ("face_down", True), ("permanent_composition", object())):
            prev = getattr(card, field)
            setattr(card, field, val)
            self.assertFalse(_is_transformed_permanent(host, card), field)
            setattr(card, field, prev)


class ExertBoundaryTests(unittest.TestCase):
    """CR 701.43b and 701.43c — untapped/double exert and non-battlefield rejection."""

    def test_untapped_and_double_exert_expire_together_and_off_battlefield_rejects(self):
        card = NS(
            object_id="c1", ref="C1", logical_object_id="c1@1",
            zone="battlefield", phased_out=False, tapped=False, controller="A", annotations={},
        )
        events = []
        host = NS(
            active_seats=("A", "B"),
            state=NS(cards={"c1": card}, turn_sequence=1, turn_history=None),
            _log=lambda *args, **kw: events.append(args[1]),
            _dispatch_semantic_event=lambda *args, **kw: None,
        )
        with patch("quorune.turn_history.record_exert_occurrence"):
            # CR 701.43b: untapped permanent can be exerted, and exerted twice.
            exert_permanent(host, card, actor="A", linked_program=None, trigger_batch=None, activation_price=True)
            exert_permanent(host, card, actor="A", linked_program=None, trigger_batch=None, activation_price=True)
            self.assertEqual(["A"], card.annotations[EXERT_PLAYER_ANNOTATION])
            self.assertEqual(["permanent.exerted", "permanent.exerted"], events)
            # Both exerts expire during the same next untap step for A.
            expired = expire_exert_untap_restrictions(host, "A")
            self.assertIn("c1", expired)
            self.assertNotIn(EXERT_PLAYER_ANNOTATION, card.annotations)
            # CR 701.43c: object not on the battlefield (or phased out) cannot be exerted.
            card.zone = "graveyard"
            with self.assertRaises(TapStateError):
                exert_permanent(host, card, actor="A", linked_program=None, trigger_batch=None, activation_price=True)
            card.zone = "battlefield"
            card.phased_out = True
            with self.assertRaises(TapStateError):
                exert_permanent(host, card, actor="A", linked_program=None, trigger_batch=None, activation_price=True)


class ConniveLastKnownInformationTests(unittest.TestCase):
    """CR 701.50b — connive uses LKI when permanent left the battlefield."""

    def test_departure_context_captures_lki_controller_and_identity(self):
        source = NS(object_id="s1", logical_object_id="s1@1", ref="S1", controller="B")
        program = NS(
            capability_dependencies=(CONNIVE_CAPABILITY,),
            effects=({"op": CONNIVE_OPERATION, "card": "$source"},),
        )
        host = NS(state=NS(cards={}))  # departed battlefield
        with patch("quorune.rules.connive_type_facts.departure_facts", return_value={}):
            ctx = connive_trigger_departure_context(host, source, program, characteristics={})
        self.assertEqual(
            {"object_id": "s1", "logical_object_id": "s1@1", "ref": "S1", "controller": "B"},
            ctx["connive_source_lki"],
        )
        # Still on battlefield as same incarnation -> no LKI override needed.
        host_live = NS(state=NS(cards={"s1": NS(zone="battlefield", logical_object_id="s1@1")}))
        self.assertEqual({}, connive_trigger_departure_context(host_live, source, program, characteristics={}))

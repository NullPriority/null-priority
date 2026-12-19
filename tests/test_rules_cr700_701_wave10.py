"""Hermetic unit tests for already-implemented CR 700.17 and 701.x rules (Wave 10)."""

from __future__ import annotations

import random
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from quorune.model import StackItem
from quorune.permanent_designations import (
    HarnessIntent,
    apply_harness_designation,
    current_harnessed,
)
from quorune.rules.detain import (
    DETAIN_CAPABILITY,
    DETAIN_OPERATION,
    detain_node_capabilities,
    detain_target_schema,
    validate_detain_instruction,
)
from quorune.rules.general_actions import committed_trigger_modes, dilemmas_this_turn
from quorune.semantic_choices.cloak_library import CloakChoiceHandler
from quorune.semantic_choices.context import ChoiceObjectView, SemanticChoiceContext
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticSourceContext
from quorune.semantic_runtime.earthbend_handlers import FinishEarthbendHandler
from quorune.zone_transition_journal import finish_self_graveyard_shuffles
from quorune.zone_transitions import ZoneTransitionOwner


def _event(turn: int, actor: str, code: str, *, modes=(), stack: str = "S1"):
    details = {"stack": stack}
    if modes:
        details["modes"] = list(modes)
    return NS(seq=1, turn_sequence=turn, phase="main", step="main", actor=actor, code=code, summary=code, details=details)


class DilemmaCountingTests(unittest.TestCase):
    """CR 700.17 — faces a dilemma counting per player per turn."""

    def test_counts_distinct_modal_choices_per_seat_for_current_turn_only(self):
        state = NS(
            turn_sequence=4,
            players={"A": object(), "B": object()},
            events=[
                _event(3, "A", "stack.cast", modes=("m1",), stack="old"),
                _event(4, "A", "stack.cast", modes=("m1",), stack="s1"),
                _event(4, "A", "stack.cast", modes=("m1",), stack="s1"),  # duplicate receipt
                _event(4, "A", "stack.copy", modes=("m1",), stack="copy1"),  # copy doesn't count
                _event(4, "A", "stack.activate", modes=("m2", "m3"), stack="s2"),  # 2 modes = 1 dilemma
                _event(4, "A", "stack.trigger", modes=(), stack="s3"),  # nonmodal
                _event(4, "B", "stack.trigger", modes=("m1",), stack="s4"),
            ],
        )
        self.assertEqual(2, dilemmas_this_turn(state, "A"))
        self.assertEqual(1, dilemmas_this_turn(state, "B"))
        self.assertEqual({"modes": ["m1", "m2"]}, committed_trigger_modes(StackItem("r", "n", "triggered_ability", "A", "s", modes=["m1", "m2"])))
        self.assertEqual({}, committed_trigger_modes(StackItem("r", "n", "triggered_ability", "A", "s", modes=[])))

    def test_rejects_unknown_seat_future_turn_and_missing_stack_identity(self):
        with self.assertRaises(ValueError):
            dilemmas_this_turn(NS(turn_sequence=1, players={"A": object()}, events=[]), "Z")
        with self.assertRaises(ValueError):
            dilemmas_this_turn(NS(turn_sequence=1, players={"A": object()}, events=[_event(2, "A", "stack.cast", modes=("m1",))]), "A")
        bad = NS(seq=1, turn_sequence=1, phase="main", step="main", actor="A", code="stack.cast", summary="x", details={"modes": ["m1"]})
        with self.assertRaises(ValueError):
            dilemmas_this_turn(NS(turn_sequence=1, players={"A": object()}, events=[bad]), "A")


class ShuffleAndRevealBoundaryTests(unittest.TestCase):
    """CR 701.20d, 701.24f, and 701.24g."""

    def test_simultaneous_multi_shuffle_and_fixed_arrivals(self):
        cards = {
            f"c{i}": NS(object_id=f"c{i}", zone="library", is_card_object=True, owner="A", revealed_to=[], known_to=[])
            for i in range(6)
        }
        player = NS(zones={"library": [f"c{i}" for i in range(6)]}, stats={})
        state = NS(players={"A": player}, cards=cards, rng=random.Random(70124))
        logs = []
        dispatched = []
        host = NS(
            state=state,
            apnap_order=lambda: ["A"],
            _require_seat=lambda seat: seat,
            _log=lambda actor, code, summary, details, **kw: logs.append((code, details["count"])),
        )
        owner = object.__new__(ZoneTransitionOwner)
        owner.host = host
        owner._interrupted_top = lambda seat: None
        owner._finish_library_reorder = lambda previous, shuffled, randomized=True: None
        owner._shuffle_private_pile = lambda pile, key: pile.reverse()
        owner._publish_shuffle = lambda actor, seat, reason, count, sp: (
            logs.append(("library.shuffle", count)),
            dispatched.append((seat, count)),
        )
        # CR 701.24f: one physical permutation, 3 distinct shuffle occurrences.
        # CR 701.24g: c5 remains fixed in its slot while c0..c4 are reordered.
        owner.shuffle_library("A", reason="simultaneous", excluded_object_ids=("c5",), occurrences=3)
        self.assertEqual("c5", player.zones["library"][-1])
        self.assertEqual(["c4", "c3", "c2", "c1", "c0", "c5"], player.zones["library"])
        self.assertEqual(3, player.stats["shuffle_count"])
        self.assertEqual([("library.shuffle", 1), ("library.shuffle", 2), ("library.shuffle", 3)], logs)
        self.assertEqual([("A", 1), ("A", 2), ("A", 3)], dispatched)

    def test_finish_self_graveyard_shuffles_resets_revealed_library_object_and_preserves_fixed_slot(self):
        card_a = NS(object_id="a", zone="library", is_card_object=True, owner="A")
        card_b = NS(object_id="b", zone="library", is_card_object=True, owner="A")
        resets = []
        shuffles = []
        owner = NS(
            host=NS(apnap_order=lambda: ["A"], state=NS(cards={"a": card_a, "b": card_b})),
            state=NS(players={"A": NS(zones={"library": ["a", "b"]})}, cards={"a": card_a, "b": card_b}),
            reset_zone_change=lambda card, zone, revealed_library_reorder=False: resets.append((card.object_id, zone, revealed_library_reorder)),
            shuffle_library=lambda player, reason, excluded_object_ids, occurrences: shuffles.append((player, tuple(excluded_object_ids), occurrences)),
        )
        ob1 = NS(owner="A", object_ids=("a",), members=())
        ob2 = NS(owner="A", object_ids=("b",), members=())
        from unittest.mock import patch
        with patch("quorune.zone_transition_journal._self_shuffle_members", side_effect=lambda host, ob, pc: [host.state.cards[oid] for oid in ob.object_ids]):
            finish_self_graveyard_shuffles(owner, (ob1, ob2), fixed_arrivals=("b",))
        self.assertEqual([("a", "library", True), ("b", "library", True)], resets)
        self.assertEqual([("A", ("b",), 2)], shuffles)


class DetainContractTests(unittest.TestCase):
    """CR 701.35a — detain instruction validation and target schemas."""

    def test_valid_and_invalid_detain_instructions(self):
        for creatures_only in (False, True):
            for up_to_two in (False, True):
                schema = detain_target_schema(creatures_only=creatures_only, up_to_two=up_to_two)
                effect = {"op": DETAIN_OPERATION, "schema_version": 1, "cards": "$targets"}
                validate_detain_instruction(effect)
                self.assertEqual(
                    (DETAIN_CAPABILITY, "target.revalidate_resolution"),
                    detain_node_capabilities(effects=(effect,), target_schema=schema, mechanic_ids=()),
                )
        ceiling = {"op": DETAIN_OPERATION, "schema_version": 1, "maximum_mana_value": 3}
        validate_detain_instruction(ceiling)
        self.assertEqual((DETAIN_CAPABILITY,), detain_node_capabilities(effects=(ceiling,), target_schema=None, mechanic_ids=()))
        for bad in (
            {"op": DETAIN_OPERATION, "schema_version": 2, "cards": "$targets"},
            {"op": DETAIN_OPERATION, "schema_version": 1, "cards": "$target.0"},
            {"op": DETAIN_OPERATION, "schema_version": 1, "cards": ["a", "a"]},
        ):
            with self.assertRaises(ValueError):
                validate_detain_instruction(bad, resolved=True)


class CloakOrderTests(unittest.TestCase):
    """CR 701.58e — cloaking multiple cards from a single library preserves selection order."""

    def test_multi_card_cloak_prepares_ordered_private_choice(self):
        handler = CloakChoiceHandler()
        rows = {
            f"c{i}": ChoiceObjectView(f"c{i}", f"o{i}", f"Card {i}", "A", "A", "library", logical_object_id=f"c{i}@1")
            for i in range(5)
        }
        query = Mock()
        query.library_refs.return_value = tuple(rows)
        query.object.side_effect = lambda ref, *, zones: rows.get(ref)
        ctx = SemanticChoiceContext("A", "S1", "A", "Cloak", None, None, "cloak", 1, query)
        prep = handler.prepare({"op": "cloak_library_cards", "schema_version": 1, "form": "top_five_choose_two", "player": "A"}, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual("selection_order", prep.request.choice.schema_extras["order"])
        self.assertEqual(2, prep.request.choice.minimum)
        self.assertEqual(2, prep.request.choice.maximum)
        from quorune.semantic_choices.cloak_library import _chosen, _remaining_objects
        looked = tuple((f"c{i}", f"c{i}@1") for i in range(5))
        self.assertEqual(("c2", "c0"), _chosen(["c2", "c0"], looked))
        with self.assertRaises(SemanticChoiceError):
            _chosen(["c0", "c0"], looked)
        with self.assertRaises(SemanticChoiceError):
            _chosen(["c0"], looked)
        self.assertEqual(("c1", "c3", "c4"), _remaining_objects(query, "A", looked, ("c2", "c0")))


class HarnessDesignationTests(unittest.TestCase):
    """CR 701.64a-b — harness designation marker semantics."""

    def test_harness_applies_once_and_respects_zone_phase_and_face_down(self):
        card = NS(object_id="h1", ref="H1", logical_object_id="h1@1", zone="battlefield", phased_out=False, face_down=False, harnessed=False)
        logs = []
        host = NS(state=NS(cards={"h1": card}), _log=lambda actor, code, summary, details, **kw: logs.append((actor, code, details)))
        intent = HarnessIntent("A", "h1", "H1", "h1@1", "Harness resolved")
        self.assertFalse(current_harnessed(card))
        self.assertTrue(apply_harness_designation(host, intent))
        self.assertTrue(current_harnessed(card))
        self.assertEqual(1, len(logs))
        self.assertEqual("permanent.harnessed", logs[0][1])
        # Already harnessed -> no-op.
        self.assertFalse(apply_harness_designation(host, intent))
        self.assertEqual(1, len(logs))
        # Face-down / phased-out / non-battlefield are not currently harnessed.
        card.face_down = True
        self.assertFalse(current_harnessed(card))
        card.face_down = False
        card.phased_out = True
        self.assertFalse(current_harnessed(card))
        self.assertFalse(apply_harness_designation(host, HarnessIntent("A", "h1", "H1", "h1@1", "again")))
        card.phased_out = False
        card.zone = "graveyard"
        self.assertFalse(current_harnessed(card))


class EarthbendTriggerContinuationTests(unittest.TestCase):
    """CR 701.66b — earthbend continuation binds resolving stack object and battlefield incarnation."""

    def test_finish_earthbend_requires_matching_stack_and_battlefield_incarnation(self):
        handler = FinishEarthbendHandler()
        land = {"object_id": "l1", "logical_object_id": "l1@1", "reference": "L1", "zone": "battlefield", "zone_change_counter": 1}
        source = SemanticSourceContext(stack_ref="S1", object_id="s1", logical_object_id="s1@1")
        query = Mock()
        query.require_active_seat.return_value = "A"
        ctx = NS(source=source, actor="A", query=query)
        plan = handler.lower({"op": handler.operation, "land": land, "stack_ref": "S1"}, ctx)
        self.assertEqual(1, len(plan.intents))
        self.assertEqual("l1", plan.intents[0].land.object_id)
        from quorune.semantic_runtime.context import SemanticNodeError
        with self.assertRaises(SemanticNodeError):
            handler.lower({"op": handler.operation, "land": land, "stack_ref": "WRONG"}, ctx)
        with self.assertRaises(SemanticNodeError):
            handler.lower({"op": handler.operation, "land": {**land, "zone": "graveyard"}, "stack_ref": "S1"}, ctx)
